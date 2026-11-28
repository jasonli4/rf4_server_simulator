# The builder reads these RVAs to install the two relative branches.
.long map_entry, boat_entry

# RUIPaperMapWidget's tooltip has already converted the mouse to continuous
# scene-relative X/Z in xmm7/xmm8, accounting for the image rect and zoom.
# This hook is inside the existing aligned frame. RBX, RDI and RSI, plus all
# nonvolatile XMM registers, have to retain their original values.
map_entry:
    sub rsp, 0x60
    lea rcx, [rip + mouse_up]
    call 0x3519f0
    test rax, rax
    jz map_continue
    mov ecx, 1
    call rax
    test al, al
    jz map_continue

    mov dword ptr [rip + result], 1
    mov rcx, [rsi + 0xa8]
    cmp dword ptr [rcx + 0x48], map_scale
    jne map_continue
    cmp dword ptr [rcx + 0x30], map_offset
    jne map_continue
    cmp dword ptr [rcx + 0x34], map_offset
    jne map_continue
    cmp qword ptr [rip + boat], 0
    je map_continue
    call qword ptr [rip + ticks]
    sub rax, [rip + seen]
    cmp rax, 750
    ja map_continue

    # Exclude the page margin and clicks outside the map rectangle.
    mov eax, map_scale
    movd xmm2, eax
    xorps xmm3, xmm3
    mov eax, map_span
    movd xmm4, eax
    movaps xmm0, xmm7
    movaps xmm1, xmm8
    mulss xmm0, xmm2
    mulss xmm1, xmm2
    ucomiss xmm0, xmm3
    jb map_continue
    ucomiss xmm1, xmm3
    jb map_continue
    ucomiss xmm0, xmm4
    jae map_continue
    ucomiss xmm1, xmm4
    jae map_continue

    lea rcx, [rsp + 0x40]
    xor edx, edx
    call 0x78f500
    movss xmm0, [rax]
    movss xmm1, [rax + 8]
    movss [rip + origin_x], xmm0
    movss [rip + origin_z], xmm1
    addss xmm0, xmm7
    addss xmm1, xmm8
    movss [rip + target_x], xmm0
    mov dword ptr [rip + target_y], water_y
    movss [rip + target_z], xmm1

    mov dword ptr [rip + result], 2
    call clear_water
    test al, al
    jz map_continue
    mov dword ptr [rip + result], 3
    call show_menu
    cmp eax, 1
    jne map_continue

    # Retain the boat identity from before the native menu opened. The request
    # is consumed by the next valid FixedUpdate, not by the UI thread's menu.
    call qword ptr [rip + ticks]
    mov [rip + request_time], rax
    mov rax, [rip + boat]
    mov [rip + request_boat], rax
    mov dword ptr [rip + result], 4

map_continue:
    add rsp, 0x60
    mov rcx, [rip + tooltip_class]
    jmp 0xe9bf05

# Raycast down through the shore and obstacles to below sea level. The Norway
# ocean is at Y=0. Exclude only the Unity Water and IgnoreRaycast layers.
clear_water:
    sub rsp, 0x58
    lea rcx, [rip + default_scene]
    call 0x3519f0
    test rax, rax
    jz ray_unavailable
    lea rcx, [rsp + 0x28]
    call rax
    lea rcx, [rip + raycast]
    call 0x3519f0
    test rax, rax
    jz ray_unavailable
    mov ecx, [rip + target_x]
    mov [rsp + 0x30], ecx
    mov dword ptr [rsp + 0x34], ray_top
    mov ecx, [rip + target_z]
    mov [rsp + 0x38], ecx
    mov dword ptr [rsp + 0x3c], 0
    mov dword ptr [rsp + 0x40], down
    mov dword ptr [rsp + 0x44], 0
    lea rcx, [rsp + 0x28]
    lea rdx, [rsp + 0x30]
    mov r8d, ray_length
    movd xmm2, r8d
    mov r9d, -21
    mov dword ptr [rsp + 0x20], 1
    call rax
    test al, al
    sete al
    jmp ray_done
ray_unavailable:
    xor eax, eax
ray_done:
    add rsp, 0x58
    ret

# Use the game's foreground HWND as the owner of a standard Unicode popup.
# TPM_RETURNCMD lets the user dismiss it without enqueuing a movement.
show_menu:
    sub rsp, 0x78
    mov dword ptr [rip + menu_stage], 1
    mov dword ptr [rip + menu_error], 0
    lea rcx, [rip + user_library]
    call qword ptr [rip + module_handle]
    test rax, rax
    jz menu_unavailable
    mov [rsp + 0x38], rax
    mov dword ptr [rip + menu_stage], 2
    lea rdx, [rip + get_foreground_name]
    call menu_proc
    test rax, rax
    jz menu_unavailable
    call rax
    test rax, rax
    jz menu_unavailable
    mov [rsp + 0x40], rax
    mov rcx, rax
    lea rdx, [rsp + 0x48]
    call qword ptr [rip + window_process]
    test eax, eax
    jz menu_unavailable
    call qword ptr [rip + process_id]
    cmp eax, [rsp + 0x48]
    jne menu_unavailable
    mov dword ptr [rip + menu_stage], 3

    lea rdx, [rip + get_cursor_name]
    call menu_proc
    test rax, rax
    jz menu_unavailable
    lea rcx, [rsp + 0x50]
    call rax
    test eax, eax
    jz menu_unavailable
    mov dword ptr [rip + menu_stage], 4

    # Prefer the release's frosted popup. If its window cannot be created,
    # use the original menu and preserve the same selection result.
    mov rax, [rip + glass_proc]
    test rax, rax
    jnz show_glass
    lea rcx, [rip + glass_library]
    xor edx, edx
    mov r8d, 0x200
    call qword ptr [rip + load_glass]
    test rax, rax
    jz stock_popup
    mov rcx, rax
    lea rdx, [rip + glass_proc_name]
    call qword ptr [rip + proc_address]
    test rax, rax
    jz stock_popup
    mov [rip + glass_proc], rax
show_glass:
    mov rcx, [rsp + 0x40]
    mov edx, [rsp + 0x50]
    mov r8d, [rsp + 0x54]
    lea r9, [rip + menu_label]
    mov dword ptr [rip + menu_stage], 9
    call rax
    test eax, eax
    js stock_popup
    mov dword ptr [rip + menu_stage], 10
    jmp menu_done

stock_popup:
    lea rdx, [rip + destroy_menu_name]
    call menu_proc
    test rax, rax
    jz menu_unavailable
    mov [rsp + 0x60], rax
    lea rdx, [rip + create_menu_name]
    call menu_proc
    test rax, rax
    jz menu_unavailable
    call rax
    test rax, rax
    jz menu_unavailable
    mov [rsp + 0x58], rax
    mov dword ptr [rsp + 0x68], 0
    mov dword ptr [rip + menu_stage], 5
    lea rdx, [rip + append_menu_name]
    call menu_proc
    test rax, rax
    jz menu_close
    mov rcx, [rsp + 0x58]
    xor edx, edx
    mov r8d, 1
    lea r9, [rip + menu_label]
    call rax
    test eax, eax
    jz menu_close
    mov dword ptr [rip + menu_stage], 6
    lea rdx, [rip + release_capture_name]
    call menu_proc
    test rax, rax
    jz menu_close
    call rax
    lea rdx, [rip + track_menu_name]
    call menu_proc
    test rax, rax
    jz menu_close
    mov [rsp + 0x70], rax
    xor ecx, ecx
    call qword ptr [rip + set_error]
    mov dword ptr [rip + menu_stage], 7
    mov rcx, [rsp + 0x58]
    mov edx, 0x182
    mov r8d, [rsp + 0x50]
    mov r9d, [rsp + 0x54]
    mov r10, [rsp + 0x40]
    mov qword ptr [rsp + 0x20], 0
    mov [rsp + 0x28], r10
    mov qword ptr [rsp + 0x30], 0
    call qword ptr [rsp + 0x70]
    mov [rsp + 0x68], eax
    call qword ptr [rip + last_error]
    mov [rip + menu_error], eax
    mov dword ptr [rip + menu_stage], 8
menu_close:
    mov rcx, [rsp + 0x58]
    call qword ptr [rsp + 0x60]
    mov eax, [rsp + 0x68]
    jmp menu_done
menu_unavailable:
    xor eax, eax
menu_done:
    add rsp, 0x78
    ret

menu_proc:
    mov rcx, [rsp + 0x40]
    jmp qword ptr [rip + proc_address]

# The call site has placed the BoatController2 instance in RBX. Refresh the
# local occupant's boat heartbeat even with the engine off. Only the requested
# boat can consume a pending destination, and the stock method always runs.
boat_entry:
    sub rsp, 0x78
    cmp dword ptr [rbx + 0xa8], 2
    jne boat_continue
    cmp dword ptr [rbx + 0xa0], boat_force
    jne boat_continue
    cmp dword ptr [rbx + 0x1e0], trolling_force
    jne boat_continue
    cmp qword ptr [rbx + 0x1f0], 0
    je boat_unoccupied
    mov rax, [rbx + 0x150]
    test rax, rax
    jz boat_unoccupied
    cmp qword ptr [rax + 0x10], 0
    je boat_unoccupied
    mov [rip + boat], rbx
    call qword ptr [rip + ticks]
    mov [rip + seen], rax
    cmp [rip + request_boat], rbx
    jne boat_continue
    mov qword ptr [rip + request_boat], 0
    sub rax, [rip + request_time]
    cmp rax, 1250
    ja boat_continue

    mov dword ptr [rip + result], 5
    call clear_water
    test al, al
    jz boat_continue
    lea rcx, [rip + set_pos]
    call 0x3519f0
    test rax, rax
    jz boat_continue
    mov [rsp + 0x40], rax
    lea rcx, [rip + set_vel]
    call 0x3519f0
    test rax, rax
    jz boat_continue
    mov [rsp + 0x48], rax
    lea rcx, [rip + set_angular]
    call 0x3519f0
    test rax, rax
    jz boat_continue
    mov [rsp + 0x50], rax
    lea rcx, [rip + get_pos]
    call 0x3519f0
    test rax, rax
    jz boat_continue
    mov rcx, [rbx + 0x150]
    lea rdx, [rip + from_x]
    call rax

    mov rcx, [rbx + 0x150]
    lea rdx, [rip + target_x]
    call qword ptr [rsp + 0x40]
    xor eax, eax
    mov qword ptr [rsp + 0x30], rax
    mov dword ptr [rsp + 0x38], eax
    mov rcx, [rbx + 0x150]
    lea rdx, [rsp + 0x30]
    call qword ptr [rsp + 0x48]
    mov rcx, [rbx + 0x150]
    lea rdx, [rsp + 0x30]
    call qword ptr [rsp + 0x50]
    inc dword ptr [rip + arrivals]
    mov dword ptr [rip + result], 6
    jmp boat_continue

boat_unoccupied:
    cmp [rip + boat], rbx
    jne boat_continue
    mov qword ptr [rip + boat], 0
    mov qword ptr [rip + request_boat], 0
boat_continue:
    add rsp, 0x78
    mov rcx, rbx
    xor edx, edx
    xor r8d, r8d
    jmp 0x133c460

user_library: .byte 117,0,115,0,101,0,114,0,51,0,50,0,46,0,100,0,108,0,108,0,0,0
get_foreground_name: .asciz "GetForegroundWindow"
get_cursor_name: .asciz "GetCursorPos"
create_menu_name: .asciz "CreatePopupMenu"
append_menu_name: .asciz "AppendMenuW"
release_capture_name: .asciz "ReleaseCapture"
track_menu_name: .asciz "TrackPopupMenu"
destroy_menu_name: .asciz "DestroyMenu"
glass_proc_name: .asciz "TrackGlassPopup"
