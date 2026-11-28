"""Exercise the emitted client hooks with stubbed Unity and Win32 calls.

Requires the build dependencies and unicorn 2.1.4.
"""

import struct
import unittest

from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64
from unicorn import x86_const as reg

from patch_norway_map import IAT, ICALLS, STATE_OFFSETS, build_code, float_bits


CODE, STATE = 0x4855000, 0x4856000
OBJECTS, STACK = 0x5100000, 0x5108000
BOAT, BODY, WIDGET, ASSET = (OBJECTS + index * 0x1000 for index in range(4))
PLAYER, COLLIDER, FISHER, TRANSFORM = (OBJECTS + index * 0x1000 for index in (5, 6, 7, 9))
INLAND_BOAT = OBJECTS + 0xa000
WIN_NAMES = (
    "GetForegroundWindow", "GetCursorPos", "CreatePopupMenu", "AppendMenuW",
    "TrackPopupMenu", "DestroyMenu", "ReleaseCapture", "TrackGlassPopup",
)


class HookTest(unittest.TestCase):
    def setUp(self):
        self.vm = Uc(UC_ARCH_X86, UC_MODE_64)
        for address, size in ((0x100000, 0x4900000), (OBJECTS, 0x10000)):
            self.vm.mem_map(address, size)
        code = build_code(CODE, STATE)
        self.map_entry, self.boat_entry, self.player_entry, self.inland_boat_entry = struct.unpack_from("<IIII", code)
        self.vm.mem_write(CODE, code)
        self.menu_choice = 1
        self.glass_choice = None
        self.obstruction = False
        self.wet_ground = False
        self.water_height = 7.0
        self.overhead_obstruction = False
        self.ground_height = 24.0
        self.ground_normal_y = 1.0
        self.collider_enabled = True
        self.scene = 99
        self.mouse_up = True
        self.ticks = 6000
        self.popup_count = 0
        self.glass_count = 0
        self.moves = []
        self.stock_updates = 0
        self.stock_player_updates = 0
        self.stock_inland_updates = 0
        self.position = (204.0, -0.15, 807.0)
        self.vm.reg_write(reg.UC_X86_REG_RBX, BOAT)
        self.vm.reg_write(reg.UC_X86_REG_RSI, WIDGET)
        self.vm.reg_write(reg.UC_X86_REG_RDI, PLAYER)
        self.write(WIDGET + 0xA8, "Q", ASSET)
        self.write(ASSET + 0x30, "ff", 78, 78)
        self.write(ASSET + 0x48, "f", 0.38)
        self.write(BOAT + 0xA0, "f", 18000)
        self.write(BOAT + 0xA8, "I", 2)
        self.write(BOAT + 0x150, "Q", BODY)
        self.write(BOAT + 0x1E0, "f", 160)
        self.write(BOAT + 0x1F0, "Q", 1)
        self.write(BODY + 0x10, "Q", 1)
        self.write(PLAYER + 0x68, "QQQ", COLLIDER, FISHER, TRANSFORM)
        self.write(COLLIDER + 0x10, "Q", 1)
        self.write(TRANSFORM + 0x10, "Q", 1)
        self.write(FISHER + 0x78, "B", 1)
        self.write(INLAND_BOAT + 0x28, "Q", BODY)
        self.write(INLAND_BOAT + 0xb0, "Q", FISHER)

        names = [*IAT, *ICALLS, *WIN_NAMES]
        self.stubs = {name: 0x5104000 + 16 * i for i, name in enumerate(names)}
        self.by_address = {addr: name for name, addr in self.stubs.items()}
        self.icall_by_address = {addr: name for name, (addr, _) in ICALLS.items()}
        for name, address in IAT.items():
            self.write(address, "Q", self.stubs[name])
        for address in (*self.by_address, 0x3519F0, 0x78F500, 0x501970):
            self.vm.mem_write(address, b"\xc3")
        self.vm.hook_add(UC_HOOK_CODE, self.intercept)

    def write(self, address, fmt, *values):
        self.vm.mem_write(address, struct.pack("<" + fmt, *values))

    def intercept(self, vm, address, size, user_data):
        name = self.by_address.get(address)
        stock_calls = {0x11FACC0: PLAYER, 0x133C460: BOAT, 0x130CA10: INLAND_BOAT}
        if name is None and address not in (*stock_calls, 0x3519F0, 0x78F500, 0x501970, 0xE9BF05):
            return
        rcx = vm.reg_read(reg.UC_X86_REG_RCX)
        rdx = vm.reg_read(reg.UC_X86_REG_RDX)
        rsp = vm.reg_read(reg.UC_X86_REG_RSP)
        assert address not in self.by_address or rsp % 16 == 8
        response = 1
        if address == 0x3519F0:
            response = self.stubs[self.icall_by_address[rcx]]
        elif address == 0x78F500:
            self.write(rcx, "fff", 0, -200, -1957)
            response = rcx
        elif address == 0x501970:
            response = self.scene
        elif address in (*stock_calls, 0xE9BF05):
            if address != 0xE9BF05:
                self.assertEqual(rcx, stock_calls[address])
                self.assertEqual(rdx, 0)
                self.assertEqual(vm.reg_read(reg.UC_X86_REG_R8), 0)
                if address == 0x133C460:
                    self.stock_updates += 1
                elif address == 0x11FACC0:
                    self.stock_player_updates += 1
                else:
                    self.stock_inland_updates += 1
            vm.emu_stop()
        elif name == "mouse_up":
            self.assertEqual(rcx, 1)
            response = int(self.mouse_up)
        elif name == "ticks":
            response = self.ticks
        elif name == "proc_address":
            value = bytes(vm.mem_read(rdx, 32)).split(b"\0", 1)[0].decode()
            response = self.stubs[value]
        elif name == "load_glass":
            library = bytes(vm.mem_read(rcx, 36)).decode("utf-16-le").rstrip("\0")
            self.assertEqual(library, "rf4-map-glass.dll")
            response = int(self.glass_choice is not None)
        elif name == "TrackGlassPopup":
            self.assertEqual(rdx, 1100)
            self.assertEqual(vm.reg_read(reg.UC_X86_REG_R8), 470)
            label = bytes(vm.mem_read(vm.reg_read(reg.UC_X86_REG_R9), 6)).decode("utf-16-le")
            self.assertEqual(label, "瞬移\0")
            self.glass_count += 1
            response = self.glass_choice & 0xFFFFFFFF
        elif name == "window_process":
            self.write(rdx, "I", 1)
        elif name == "GetCursorPos":
            self.write(rcx, "ii", 1100, 470)
        elif name == "AppendMenuW":
            label = bytes(vm.mem_read(vm.reg_read(reg.UC_X86_REG_R9), 6)).decode("utf-16-le")
            self.assertEqual(label, "瞬移\0")
        elif name == "TrackPopupMenu":
            self.assertEqual(vm.reg_read(reg.UC_X86_REG_R8), 1100)
            self.assertEqual(vm.reg_read(reg.UC_X86_REG_R9), 470)
            self.popup_count += 1
            response = self.menu_choice
        elif name == "default_scene":
            self.write(rcx, "I", 17)
        elif name == "raycast":
            self.assertEqual(struct.unpack("<I", vm.mem_read(rcx, 4))[0], 17)
            direction = struct.unpack("<fff", vm.mem_read(rdx + 12, 12))
            self.assertEqual(struct.unpack("<i", vm.mem_read(rsp + 0x28, 4))[0], 1)
            self.assertIn(direction, ((0, -1, 0), (0, 1, 0)))
            response = int(self.obstruction if direction[1] == -1 else self.overhead_obstruction)
        elif name == "surface_raycast":
            self.assertEqual(struct.unpack("<fff", vm.mem_read(rdx + 12, 12)), (0, -1, 0))
            mask, trigger = struct.unpack("<i4xi", vm.mem_read(rsp + 0x28, 12))
            if mask == 0x2001:
                self.assertEqual(trigger, 1)
                hit = vm.reg_read(reg.UC_X86_REG_R9)
                self.write(hit, "ffffff", 0, self.ground_height, 0, 0, self.ground_normal_y, 0)
                response = int(not self.obstruction)
            else:
                self.assertEqual((mask, trigger), (16, 2))
                self.write(vm.reg_read(reg.UC_X86_REG_R9), "fff", 0, self.water_height, 0)
                response = int(self.wet_ground)
        elif name == "collider_get_enabled":
            self.assertEqual(rcx, COLLIDER)
            response = int(self.collider_enabled)
        elif name == "collider_set_enabled":
            self.assertEqual(rcx, COLLIDER)
            self.collider_enabled = bool(rdx)
        elif name == "actor_set_pos":
            self.assertEqual(rcx, TRANSFORM)
            self.assertFalse(self.collider_enabled)
            self.moves.append((name, struct.unpack("<fff", vm.mem_read(rdx, 12))))
        elif name == "get_pos":
            self.assertEqual(rcx, BODY)
            self.write(rdx, "fff", *self.position)
        elif name in ("set_pos", "set_vel", "set_angular"):
            self.assertEqual(rcx, BODY)
            self.moves.append((name, struct.unpack("<fff", vm.mem_read(rdx, 12))))
        vm.reg_write(reg.UC_X86_REG_RAX, response)

    def frame(self, entry, stack):
        self.vm.reg_write(reg.UC_X86_REG_RSP, stack)
        self.vm.emu_start(entry, 0, count=2000)
        self.assertEqual(self.vm.reg_read(reg.UC_X86_REG_RSP), stack)

    def physics(self):
        self.frame(self.boat_entry, STACK + 8)

    def walking_physics(self):
        self.frame(self.player_entry, STACK + 8)

    def inland_physics(self):
        self.vm.reg_write(reg.UC_X86_REG_RDI, INLAND_BOAT)
        self.frame(self.inland_boat_entry, STACK + 8)

    def right_click(self, x=1400, z=2682):
        self.vm.reg_write(reg.UC_X86_REG_XMM7, float_bits(x))
        self.vm.reg_write(reg.UC_X86_REG_XMM8, float_bits(z))
        self.frame(self.map_entry, STACK)

    def test_moves_the_current_boat_once(self):
        self.physics()
        self.assertEqual(self.moves, [])
        self.right_click()
        self.assertEqual(self.popup_count, 1)
        self.assertEqual(self.moves, [])
        self.physics()
        self.physics()
        self.assertEqual(len(self.moves), 3)
        self.assertEqual(self.moves[0][0], "set_pos")
        self.assertEqual(self.moves[0][1][::2], (1400, 725))
        self.assertEqual(self.moves[1:], [("set_vel", (0, 0, 0)), ("set_angular", (0, 0, 0))])
        self.assertEqual(self.stock_updates, 3)
        arrivals = self.vm.mem_read(STATE + STATE_OFFSETS["arrivals"], 4)
        self.assertEqual(struct.unpack("<I", arrivals)[0], 1)

    def test_ignores_shore_land_and_map_border(self):
        self.right_click()
        self.physics()
        self.obstruction = True
        self.right_click()
        self.obstruction = False
        self.right_click(x=-2)
        self.right_click(x=5200)
        self.write(ASSET + 0x48, "f", 0.63)
        self.right_click()
        self.physics()
        self.assertEqual(self.popup_count, 0)
        self.assertEqual(self.moves, [])

    def test_cancel_and_leaving_the_boat_discard_the_request(self):
        self.physics()
        self.menu_choice = 0
        self.right_click()
        self.physics()
        self.menu_choice = 1
        self.right_click()
        self.write(BOAT + 0x1F0, "Q", 0)
        self.physics()
        self.write(BOAT + 0x1F0, "Q", 1)
        self.physics()
        self.assertEqual(self.popup_count, 2)
        self.assertEqual(self.moves, [])

    def test_glass_menu_handles_choice_cancel_and_unavailable(self):
        self.physics()
        self.glass_choice = 0
        self.right_click()
        self.physics()
        self.assertEqual(self.moves, [])
        self.assertEqual(self.popup_count, 0)
        self.glass_choice = 1
        self.right_click()
        self.physics()
        self.assertEqual(len(self.moves), 3)
        self.assertEqual(self.popup_count, 0)
        self.glass_choice = -1
        self.menu_choice = 0
        self.right_click()
        self.physics()
        self.assertEqual(self.popup_count, 1)
        self.assertEqual(self.glass_count, 3)
        self.assertEqual(len(self.moves), 3)

    def test_moves_the_walking_player_on_inland_and_norway_maps(self):
        self.walking_physics()
        self.right_click()
        self.walking_physics()
        self.write(ASSET + 0x30, "ff", 15, 145)
        self.write(ASSET + 0x48, "f", 3.56)
        self.right_click(x=200, z=350)
        self.walking_physics()
        self.walking_physics()
        self.assertEqual(self.popup_count, 2)
        self.assertEqual(len(self.moves), 2)
        self.assertEqual(self.moves[0][1][::2], (1400, 725))
        self.assertEqual(self.moves[1][1][::2], (200, -1607))
        self.assertAlmostEqual(self.moves[1][1][1], 24.2, places=5)
        self.assertTrue(self.collider_enabled)
        self.assertEqual(self.stock_player_updates, 4)

    def test_unsafe_ground_and_changed_scene_discard_player_move(self):
        self.walking_physics()
        for flag in ("wet_ground", "overhead_obstruction", "obstruction"):
            setattr(self, flag, True)
            self.right_click()
            setattr(self, flag, False)
        self.ground_normal_y = 0.3
        self.right_click()
        self.ground_normal_y = 1
        self.right_click(x=6000)
        self.assertEqual(self.popup_count, 0)
        self.right_click()
        self.scene += 1
        self.walking_physics()
        self.assertEqual(self.popup_count, 1)
        self.assertEqual(self.moves, [])

    def test_inland_boat_requires_water_and_hull_clearance(self):
        self.write(ASSET + 0x30, "ff", 15, 145)
        self.write(ASSET + 0x48, "f", 3.56)
        self.inland_physics()
        self.right_click(x=200, z=350)
        self.wet_ground = True
        self.obstruction = True
        self.right_click(x=200, z=350)
        self.assertEqual(self.popup_count, 0)
        self.obstruction = False
        self.right_click(x=200, z=350)
        self.inland_physics()
        self.inland_physics()
        self.assertEqual(self.popup_count, 1)
        self.assertEqual(self.stock_inland_updates, 3)
        self.assertEqual([kind for kind, _ in self.moves], ["set_pos", "set_vel", "set_angular"])
        self.assertEqual(self.moves[0][1][::2], (200, -1607))
        self.assertAlmostEqual(self.moves[0][1][1], 7.35, places=5)


if __name__ == "__main__":
    unittest.main()
