"""Build the local paper-map teleport client from RF4 4.0.25034.

Build dependencies: pefile and keystone-engine==0.9.2.
Only the output DLL changes. Existing section positions and overlay bytes stay intact.
"""

import argparse
import hashlib
from pathlib import Path
import struct

from keystone import Ks, KS_ARCH_X86, KS_MODE_64
import pefile


STOCK_SHA256 = "8a6d9e6c1375d03cbd215881bb2f1e92be3b4a8a34a990eb7c9f4a7379344971"
MAP_HOOK = 0xE9BEFE
MAP_BYTES = bytes.fromhex("48 8b 0d b3 26 22 03")
BOAT_HOOK = 0x1342B3F
BOAT_BYTES = bytes.fromhex("e8 1c 99 ff ff")
PLAYER_HOOK = 0x11FBB9B
PLAYER_BYTES = bytes.fromhex("e8 20 f1 ff ff")
INLAND_BOAT_HOOK = 0x1311ACB
INLAND_BOAT_BYTES = bytes.fromhex("e8 40 af ff ff")
STOCK_SPEED_EPILOGUE = 0x13437F7
ICALLS = {
    "mouse_up": (0x356B1B0, "UnityEngine.Input::GetMouseButtonUp(System.Int32)"),
    "default_scene": (0x356F420, "UnityEngine.Physics::get_defaultPhysicsScene_Injected(UnityEngine.PhysicsScene&)"),
    "raycast": (0x3571DC0, "UnityEngine.PhysicsScene::Internal_RaycastTest_Injected(UnityEngine.PhysicsScene&,UnityEngine.Ray&,System.Single,System.Int32,UnityEngine.QueryTriggerInteraction)"),
    "set_pos": (0x3570200, "UnityEngine.Rigidbody::set_position_Injected(UnityEngine.Vector3&)"),
    "set_vel": (0x3570430, "UnityEngine.Rigidbody::set_velocity_Injected(UnityEngine.Vector3&)"),
    "set_angular": (0x35704D0, "UnityEngine.Rigidbody::set_angularVelocity_Injected(UnityEngine.Vector3&)"),
    "get_pos": (0x3570390, "UnityEngine.Rigidbody::get_position_Injected(UnityEngine.Vector3&)"),
    "surface_raycast": (0x3571D00, "UnityEngine.PhysicsScene::Internal_Raycast_Injected(UnityEngine.PhysicsScene&,UnityEngine.Ray&,System.Single,UnityEngine.RaycastHit&,System.Int32,UnityEngine.QueryTriggerInteraction)"),
    "actor_set_pos": (0x3562EA0, "UnityEngine.Transform::set_position_Injected(UnityEngine.Vector3&)"),
    "collider_get_enabled": (0x3570950, "UnityEngine.Collider::get_enabled()"),
    "collider_set_enabled": (0x35707D8, "UnityEngine.Collider::set_enabled(System.Boolean)"),
}
IAT = {
    "module_handle": 0x34460B0, "proc_address": 0x34460A0, "ticks": 0x3446590,
    "process_id": 0x3446178, "window_process": 0x3446790,
    "last_error": 0x3446450, "set_error": 0x3446390,
    "load_glass": 0x3446478,
}
STATE_OFFSETS = {
    "boat": 0, "seen": 8, "request_boat": 16, "request_time": 24,
    "target_x": 32, "target_y": 36, "target_z": 40, "result": 44,
    "arrivals": 48, "origin_x": 52, "origin_z": 56,
    "from_x": 60, "from_y": 64, "from_z": 68,
    "menu_stage": 72, "menu_error": 76,
    "glass_proc": 80,
    "player": 88, "player_seen": 96, "request_player": 104,
    "request_scene": 112, "target_is_sea": 120, "boat_kind": 124,
}
STATE_SIZE = 128


def align(value, alignment):
    return (value + alignment - 1) // alignment * alignment


def float_bits(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]


def build_code(code_rva, state_rva):
    symbols = {
        **IAT,
        **{name: rva for name, (rva, _) in ICALLS.items()},
        **{name: state_rva + offset for name, offset in STATE_OFFSETS.items()},
        "boat_force": float_bits(18000), "trolling_force": float_bits(160),
        "map_scale": float_bits(0.38), "map_offset": float_bits(78),
        "map_span": float_bits(1970 - 78),
        "water_y": float_bits(0.35), "ray_top": float_bits(512),
        "ray_length": float_bits(513.2), "down": float_bits(-1),
        "map_width": float_bits(2048), "land_ray_length": float_bits(1024),
        "walkable_normal": float_bits(0.70710678), "foot_clearance": float_bits(0.2),
        "headroom": float_bits(1.9), "up": float_bits(1),
        "boat_clearance": float_bits(1.5),
        "tooltip_class": 0x40BE5B8,
    }
    source = Path(__file__).with_name("norway_map_hooks.asm").read_text(encoding="utf-8")
    constants = "\n".join(f"{name} = {value:#x}" for name, value in symbols.items())
    menu_label = "瞬移".encode("utf-16-le") + b"\0\0"
    label_data = ", ".join(str(byte) for byte in menu_label)
    glass_library = "rf4-map-glass.dll".encode("utf-16-le") + b"\0\0"
    library_data = ", ".join(str(byte) for byte in glass_library)
    return bytes(Ks(KS_ARCH_X86, KS_MODE_64).asm(
        f"{source}\nmenu_label: .byte {label_data}\nglass_library: .byte {library_data}\n{constants}",
        addr=code_rva, as_bytes=True,
    )[0])


def append_section(result, pe, header_offset, name, rva, content, flags):
    alignment = pe.OPTIONAL_HEADER.FileAlignment
    raw_offset = align(len(result), alignment)
    raw_size = align(len(content), alignment)
    result.extend(bytes(raw_offset - len(result)))
    result.extend(content)
    result.extend(bytes(raw_size - len(content)))
    struct.pack_into("<8sIIIIIIHHI", result, header_offset,
                     name, len(content), rva, raw_size, raw_offset, 0, 0, 0, 0, flags)
    return raw_size


def branch(result, pe, rva, original, target, opcode):
    offset = pe.get_offset_from_rva(rva)
    if result[offset:offset + len(original)] != original:
        raise ValueError(f"Unexpected instructions at {rva:#x}")
    encoded = bytes([opcode]) + struct.pack("<i", target - rva - 5)
    result[offset:offset + len(original)] = encoded + b"\x90" * (len(original) - 5)


def patch_assembly(data):
    if hashlib.sha256(data).hexdigest() != STOCK_SHA256:
        raise ValueError("GameAssembly.dll must be the original RF4 4.0.25034 build")
    pe = pefile.PE(data=data, fast_load=True)
    for rva, name in ICALLS.values():
        signature = name.encode("ascii") + b"\0"
        if pe.get_data(rva, len(signature)) != signature:
            raise ValueError(f"Changed Unity interface {name}")

    header = pe.sections[-1].get_file_offset() + 40
    if header + 80 > pe.OPTIONAL_HEADER.SizeOfHeaders or any(data[header:header + 80]):
        raise ValueError("No room for the client patch section headers")
    section_alignment = pe.OPTIONAL_HEADER.SectionAlignment
    code_rva = pe.OPTIONAL_HEADER.SizeOfImage
    state_rva = code_rva + section_alignment
    code = build_code(code_rva, state_rva)
    if len(code) > section_alignment:
        raise ValueError("Client patch exceeds its executable page")
    map_entry, boat_entry, player_entry, inland_boat_entry = struct.unpack_from("<IIII", code)

    result = bytearray(data)
    code_raw = append_section(result, pe, header, b".rf4map", code_rva, code, 0x60000020)
    state_raw = append_section(result, pe, header + 40, b".rf4data", state_rva, bytes(STATE_SIZE), 0xC0000040)
    struct.pack_into("<H", result, pe.FILE_HEADER.get_field_absolute_offset("NumberOfSections"),
                     pe.FILE_HEADER.NumberOfSections + 2)
    for key, value in (
        ("SizeOfImage", state_rva + section_alignment),
        ("SizeOfCode", pe.OPTIONAL_HEADER.SizeOfCode + code_raw),
        ("SizeOfInitializedData", pe.OPTIONAL_HEADER.SizeOfInitializedData + state_raw),
    ):
        struct.pack_into("<I", result, pe.OPTIONAL_HEADER.get_field_absolute_offset(key), value)
    branch(result, pe, MAP_HOOK, MAP_BYTES, map_entry, 0xE9)
    branch(result, pe, BOAT_HOOK, BOAT_BYTES, boat_entry, 0xE8)
    branch(result, pe, PLAYER_HOOK, PLAYER_BYTES, player_entry, 0xE8)
    branch(result, pe, INLAND_BOAT_HOOK, INLAND_BOAT_BYTES, inland_boat_entry, 0xE8)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    patched = patch_assembly(args.original.read_bytes())
    with args.output.open("xb") as output:
        output.write(patched)
    print(f"{hashlib.sha256(patched).hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
