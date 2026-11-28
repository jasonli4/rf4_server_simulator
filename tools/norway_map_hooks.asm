# The builder reads these RVAs to install the relative branches.
.long map_entry, boat_entry, player_entry, inland_boat_entry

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
    mov qword ptr [rip + request_player], 0
    mov qword ptr [rip + request_boat], 0
    mov dword ptr [rip + target_is_sea], 0
    mov qword ptr [rsp + 0x50], 0
    mov rcx, [rsi + 0xa8]
    cmp dword ptr [rcx + 0x48], map_scale
    jne map_inland
    cmp dword ptr [rcx + 0x30], map_offset
    jne map_inland
    cmp dword ptr [rcx + 0x34], map_offset
    jne map_inland
    mov dword ptr [rip + target_is_sea], 1
    cmp dword ptr [rip + boat_kind], 1
    jne map_land
    cmp qword ptr [rip + boat], 0
    je map_land
    call qword ptr [rip + ticks]
    sub rax, [rip + seen]
    cmp rax, 750
    ja map_land
    mov rax, [rip + boat]
    mov [rsp + 0x50], rax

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
    jmp map_world

map_inland:
    cmp dword ptr [rip + boat_kind], 2
    jne map_land
    cmp qword ptr [rip + boat], 0
    je map_land
    call qword ptr [rip + ticks]
    sub rax, [rip + seen]
    cmp rax, 750
    ja map_land
    mov rax, [rip + boat]
    mov [rsp + 0x50], rax
    jmp map_bounds

map_land:
    cmp qword ptr [rip + player], 0
    je map_continue
    call qword ptr [rip + ticks]
    sub rax, [rip + player_seen]
    cmp rax, 250
    ja map_continue
map_bounds:
    mov rcx, [rsi + 0xa8]
    movss xmm2, [rcx + 0x48]
    xorps xmm3, xmm3
    ucomiss xmm2, xmm3
    jbe map_continue
    mov eax, map_width
    movd xmm4, eax
    movaps xmm0, xmm7
    movaps xmm1, xmm8
    mulss xmm0, xmm2
    mulss xmm1, xmm2
    addss xmm0, [rcx + 0x30]
    addss xmm1, [rcx + 0x34]
    ucomiss xmm0, xmm3
    jb map_continue
    ucomiss xmm1, xmm3
    jb map_continue
    ucomiss xmm0, xmm4
    jae map_continue
    ucomiss xmm1, xmm4
    jae map_continue
map_world:
    xor ecx, ecx
    call 0x501970
    test rax, rax
    jz map_continue
    mov [rsp + 0x58], rax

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
    cmp qword ptr [rsp + 0x50], 0
    je map_check_land
    call boat_destination
    jmp map_destination
map_check_land:
    call walkable_ground
map_destination:
    test al, al
    jz map_continue
    mov rax, [rip + player]
    mov [rsp + 0x38], rax
    mov dword ptr [rip + result], 3
    call show_menu
    cmp eax, 1
    jne map_continue

    # Keep the actor and scene selected before the popup. FixedUpdate applies
    # the move when the same actor is still active in the scene.
    call qword ptr [rip + ticks]
    mov [rip + request_time], rax
    mov rax, [rsp + 0x58]
    mov [rip + request_scene], rax
    mov rax, [rsp + 0x50]
    test rax, rax
    jz map_queue_player
    mov [rip + request_boat], rax
    jmp map_queued
map_queue_player:
    mov rax, [rsp + 0x38]
    mov [rip + request_player], rax
map_queued:
    mov dword ptr [rip + result], 4

map_continue:
    add rsp, 0x60
    mov rcx, [rip + tooltip_class]
    jmp 0xe9bf05

# Norway uses its fixed sea level. Inland boats require a water trigger and
# enough clear depth under the hull. Land and obstacle tests exclude Water.
boat_destination:
    cmp dword ptr [rip + target_is_sea], 1
    je clear_water
    sub rsp, 0xa8
    lea rcx, [rip + default_scene]
    call 0x3519f0
    test rax, rax
    jz no_water_surface
    lea rcx, [rsp + 0x38]
    call rax
    lea rcx, [rip + surface_raycast]
    call 0x3519f0
    test rax, rax
    jz no_water_surface
    mov ecx, [rip + target_x]
    mov [rsp + 0x40], ecx
    mov dword ptr [rsp + 0x44], ray_top
    mov ecx, [rip + target_z]
    mov [rsp + 0x48], ecx
    mov dword ptr [rsp + 0x4c], 0
    mov dword ptr [rsp + 0x50], down
    mov dword ptr [rsp + 0x54], 0
    lea rcx, [rsp + 0x38]
    lea rdx, [rsp + 0x40]
    mov r8d, land_ray_length
    movd xmm2, r8d
    lea r9, [rsp + 0x60]
    mov dword ptr [rsp + 0x20], 16
    mov dword ptr [rsp + 0x28], 2
    call rax
    test al, al
    jz no_water_surface
    mov eax, water_y
    movd xmm0, eax
    addss xmm0, [rsp + 0x64]
    movss [rip + target_y], xmm0
    add rsp, 0xa8
    jmp clear_water
no_water_surface:
    xor eax, eax
    add rsp, 0xa8
    ret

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
    cmp dword ptr [rip + target_is_sea], 1
    je check_obstacle
    movss xmm2, [rsp + 0x34]
    subss xmm2, [rip + target_y]
    mov r8d, boat_clearance
    movd xmm0, r8d
    addss xmm2, xmm0
    xorps xmm0, xmm0
    ucomiss xmm2, xmm0
    jbe ray_unavailable
check_obstacle:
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

# Ground and dock geometry must have a walkable normal. Water triggers above
# the hit and solid geometry within head height make the spot unusable.
walkable_ground:
    sub rsp, 0xa8
    lea rcx, [rip + default_scene]
    call 0x3519f0
    test rax, rax
    jz ground_denied
    lea rcx, [rsp + 0x38]
    call rax
    lea rcx, [rip + surface_raycast]
    call 0x3519f0
    test rax, rax
    jz ground_denied
    mov [rsp + 0x90], rax
    mov eax, [rip + target_x]
    mov [rsp + 0x40], eax
    mov dword ptr [rsp + 0x44], ray_top
    mov eax, [rip + target_z]
    mov [rsp + 0x48], eax
    mov dword ptr [rsp + 0x4c], 0
    mov dword ptr [rsp + 0x50], down
    mov dword ptr [rsp + 0x54], 0
    lea rcx, [rsp + 0x38]
    lea rdx, [rsp + 0x40]
    mov eax, land_ray_length
    movd xmm2, eax
    lea r9, [rsp + 0x60]
    mov dword ptr [rsp + 0x20], 0x2001 # Terrain and Default
    mov dword ptr [rsp + 0x28], 1
    call qword ptr [rsp + 0x90]
    test al, al
    jz ground_denied
    mov eax, walkable_normal
    movd xmm0, eax
    ucomiss xmm0, [rsp + 0x70]
    jp ground_denied
    ja ground_denied
    movss xmm0, [rsp + 0x64]
    cmp dword ptr [rip + target_is_sea], 0
    je ground_store
    mov eax, water_y
    movd xmm1, eax
    ucomiss xmm0, xmm1
    jbe ground_denied
ground_store:
    mov eax, foot_clearance
    movd xmm1, eax
    addss xmm0, xmm1
    movss [rip + target_y], xmm0
    movss xmm2, [rsp + 0x44]
    subss xmm2, xmm0
    xorps xmm1, xmm1
    ucomiss xmm2, xmm1
    jbe ground_denied
    lea rcx, [rsp + 0x38]
    lea rdx, [rsp + 0x40]
    lea r9, [rsp + 0x60]
    mov dword ptr [rsp + 0x20], 16 # Water
    mov dword ptr [rsp + 0x28], 2  # Include triggers
    call qword ptr [rsp + 0x90]
    test al, al
    jnz ground_denied

    lea rcx, [rip + raycast]
    call 0x3519f0
    test rax, rax
    jz ground_denied
    mov ecx, [rip + target_y]
    mov [rsp + 0x44], ecx
    mov dword ptr [rsp + 0x50], up
    lea rcx, [rsp + 0x38]
    lea rdx, [rsp + 0x40]
    mov r8d, headroom
    movd xmm2, r8d
    mov r9d, 0x00312001 # Default, Terrain, InteractiveObjects, fences and vegetation
    mov dword ptr [rsp + 0x20], 1
    call rax
    test al, al
    sete al
    jmp ground_done
ground_denied:
    xor eax, eax
ground_done:
    add rsp, 0xa8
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
    sub rsp, 0x28
    cmp dword ptr [rbx + 0xa8], 2
    jne boat_continue
    cmp dword ptr [rbx + 0xa0], boat_force
    jne boat_continue
    cmp dword ptr [rbx + 0x1e0], trolling_force
    jne boat_continue
    cmp qword ptr [rbx + 0x1f0], 0
    je boat_unoccupied
    mov rdx, [rbx + 0x150]
    mov rcx, rbx
    mov r8d, 1
    call boat_step
    jmp boat_continue
boat_unoccupied:
    mov rcx, rbx
    call clear_boat
boat_continue:
    add rsp, 0x28
    mov rcx, rbx
    xor edx, edx
    xor r8d, r8d
    jmp 0x133c460

# Inland BoatController's active Fisher and Rigidbody fields.
inland_boat_entry:
    sub rsp, 0x28
    mov rcx, rdi
    cmp qword ptr [rdi + 0xb0], 0
    je inland_boat_unoccupied
    mov rdx, [rdi + 0x28]
    mov r8d, 2
    call boat_step
    jmp inland_boat_continue
inland_boat_unoccupied:
    call clear_boat
inland_boat_continue:
    add rsp, 0x28
    mov rcx, rdi
    xor edx, edx
    xor r8d, r8d
    jmp 0x130ca10

clear_boat:
    cmp [rip + boat], rcx
    jne clear_boat_done
    mov qword ptr [rip + boat], 0
    mov qword ptr [rip + request_boat], 0
clear_boat_done:
    ret

boat_step:
    test rdx, rdx
    jz clear_boat
    cmp qword ptr [rdx + 0x10], 0
    je clear_boat
    sub rsp, 0x78
    mov [rsp + 0x60], rdx
    mov [rsp + 0x68], rcx
    mov [rip + boat], rcx
    mov [rip + boat_kind], r8d
    call qword ptr [rip + ticks]
    mov [rip + seen], rax
    mov rcx, [rsp + 0x68]
    cmp [rip + request_boat], rcx
    jne boat_step_done
    mov qword ptr [rip + request_boat], 0
    sub rax, [rip + request_time]
    cmp rax, 1250
    ja boat_step_done
    xor ecx, ecx
    call 0x501970
    test rax, rax
    jz boat_step_done
    cmp rax, [rip + request_scene]
    jne boat_step_done
    mov dword ptr [rip + result], 5
    call boat_destination
    test al, al
    jz boat_step_done
    lea rcx, [rip + set_pos]
    call 0x3519f0
    test rax, rax
    jz boat_step_done
    mov [rsp + 0x40], rax
    lea rcx, [rip + set_vel]
    call 0x3519f0
    test rax, rax
    jz boat_step_done
    mov [rsp + 0x48], rax
    lea rcx, [rip + set_angular]
    call 0x3519f0
    test rax, rax
    jz boat_step_done
    mov [rsp + 0x50], rax
    lea rcx, [rip + get_pos]
    call 0x3519f0
    test rax, rax
    jz boat_step_done
    mov rcx, [rsp + 0x60]
    lea rdx, [rip + from_x]
    call rax

    mov rcx, [rsp + 0x60]
    lea rdx, [rip + target_x]
    call qword ptr [rsp + 0x40]
    xor eax, eax
    mov qword ptr [rsp + 0x30], rax
    mov dword ptr [rsp + 0x38], eax
    mov rcx, [rsp + 0x60]
    lea rdx, [rsp + 0x30]
    call qword ptr [rsp + 0x48]
    mov rcx, [rsp + 0x60]
    lea rdx, [rsp + 0x30]
    call qword ptr [rsp + 0x50]
    inc dword ptr [rip + arrivals]
    mov dword ptr [rip + result], 6
boat_step_done:
    add rsp, 0x78
    ret

# FisherFPSNew.FixedUpdate owns the land CharacterController. Its regular
# movement service runs after the hook, preserving input and collision logic.
player_entry:
    sub rsp, 0x68
    mov rax, [rdi + 0x70] # Fisher
    test rax, rax
    jz player_inactive
    cmp byte ptr [rax + 0x78], 0 # Same movement gate as the stock FixedUpdate.
    je player_inactive
    mov rax, [rdi + 0x78] # root Transform
    test rax, rax
    jz player_inactive
    cmp qword ptr [rax + 0x10], 0
    je player_inactive
    mov rcx, [rdi + 0x68] # CharacterController
    test rcx, rcx
    jz player_inactive
    cmp qword ptr [rcx + 0x10], 0
    je player_inactive
    lea rcx, [rip + collider_get_enabled]
    call 0x3519f0
    test rax, rax
    jz player_inactive
    mov rcx, [rdi + 0x68]
    call rax
    test al, al
    jz player_inactive
    mov [rip + player], rdi
    call qword ptr [rip + ticks]
    mov [rip + player_seen], rax
    cmp [rip + request_player], rdi
    jne player_continue
    mov qword ptr [rip + request_player], 0
    sub rax, [rip + request_time]
    cmp rax, 1250
    ja player_continue
    xor ecx, ecx
    call 0x501970
    test rax, rax
    jz player_continue
    cmp rax, [rip + request_scene]
    jne player_continue
    mov dword ptr [rip + result], 5
    call walkable_ground
    test al, al
    jz player_continue
    lea rcx, [rip + collider_set_enabled]
    call 0x3519f0
    test rax, rax
    jz player_continue
    mov [rsp + 0x30], rax
    lea rcx, [rip + actor_set_pos]
    call 0x3519f0
    test rax, rax
    jz player_continue
    mov [rsp + 0x38], rax

    mov rcx, [rdi + 0x68]
    xor edx, edx
    call qword ptr [rsp + 0x30]
    mov rcx, [rdi + 0x78]
    lea rdx, [rip + target_x]
    call qword ptr [rsp + 0x38]
    mov dword ptr [rdi + 0x88], 0 # vertical velocity
    mov rcx, [rdi + 0x68]
    mov edx, 1
    call qword ptr [rsp + 0x30]
    inc dword ptr [rip + arrivals]
    mov dword ptr [rip + result], 6
    jmp player_continue
player_inactive:
    cmp [rip + player], rdi
    jne player_continue
    mov qword ptr [rip + player], 0
    mov qword ptr [rip + request_player], 0
player_continue:
    add rsp, 0x68
    mov rcx, rdi
    xor edx, edx
    xor r8d, r8d
    jmp 0x11facc0

user_library: .byte 117,0,115,0,101,0,114,0,51,0,50,0,46,0,100,0,108,0,108,0,0,0
get_foreground_name: .asciz "GetForegroundWindow"
get_cursor_name: .asciz "GetCursorPos"
create_menu_name: .asciz "CreatePopupMenu"
append_menu_name: .asciz "AppendMenuW"
release_capture_name: .asciz "ReleaseCapture"
track_menu_name: .asciz "TrackPopupMenu"
destroy_menu_name: .asciz "DestroyMenu"
glass_proc_name: .asciz "TrackGlassPopup"
