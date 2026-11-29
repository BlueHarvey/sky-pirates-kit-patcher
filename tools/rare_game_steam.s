/* Game-thread sampling and render-thread consumption for Steam 1.0.4.0. */
.intel_syntax noprefix
.text
.equ current_map, 0x21654c4
.equ incoming_map, 0x1eed064
.equ field_loading, 0x2099db8
.equ field_vm, 0x2098e10
.equ loot_seed, 0x22c256c

.global rare_frame
rare_frame:
    xor eax, eax
    mov edx, -1
    cmp dword ptr [incoming_map], 0
    jge frame_done
    cmp dword ptr [field_loading], 0
    jne frame_done
    mov ecx, dword ptr [current_map]
    mov edx, field_vm
    sub rsp, 0x28
    call rare_capture
    mov edx, -1
    test eax, 0x04000000
    je frame_return
    mov dword ptr [rsp + 0x20], eax
    lea rcx, [rip + peek_rng]
    call rare_predict
    mov edx, eax
    mov eax, dword ptr [rsp + 0x20]
frame_return:
    add rsp, 0x28
frame_done:
    // Publish the state and RNG rows together for the render thread.
    shl rdx, 32
    or rax, rdx
    mov qword ptr [rip + sample], rax
    // Reissue the original Kit frame prologue before returning to its body.
    push rbx
    push r13
    push r14
    jmp normal_frame

.global rare_gate
rare_gate:
    cmp dword ptr [rip + chest_tracking], 0
    jne panel_enabled
    cmp dword ptr [rip + sample], 0
    je panel_disabled
panel_enabled:
    jmp show_panel
panel_disabled:
    jmp skip_panel

.global panel_place
panel_place:
    // Reserve the extra width in this compact panel's screen-size check.
    mov ecx, dword ptr [rip + chest_tracking]
    mov edi, 220
    test ecx, ecx
    je panel_width_ready
    mov edi, 256
panel_width_ready:
    mov dword ptr [rsp + 0x74], ecx
    imul edi, esi
    ret

.global rare_rows
rare_rows:
    // The original compact panel has already prepared its raster. Preserve
    // the texture upload arguments, including the dimensions on the stack.
    mov r10d, dword ptr [rsp + 0x74]
    test r10d, r10d
    mov rax, qword ptr [rip + sample]
    jne save_upload
    test eax, eax
    je rows_done
save_upload:
    sub rsp, 0x58
    mov qword ptr [rsp + 0x28], rcx
    mov qword ptr [rsp + 0x30], rdx
    mov qword ptr [rsp + 0x38], r8
    mov qword ptr [rsp + 0x40], r9
    lea rcx, [rip + panel_pixels]
    xor edx, edx
    mov r8d, 51
    test r10d, r10d
    jne draw_chest
    mov r9d, eax
    shr rax, 32
    mov dword ptr [rsp + 0x20], eax
    call rare_draw
restore_upload:
    mov rcx, qword ptr [rsp + 0x28]
    mov rdx, qword ptr [rsp + 0x30]
    mov r8, qword ptr [rsp + 0x38]
    mov r9, qword ptr [rsp + 0x40]
    add rsp, 0x58
rows_done:
    jmp upload_panel
draw_chest:
    mov dword ptr [rsp + 0xa0], 232
    mov r9d, dword ptr [loot_seed]
    call chest_draw_drop
    jmp restore_upload
