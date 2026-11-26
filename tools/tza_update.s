// Windows x64 Kit v24 extension. The generator places this at RVA 0x8f000.
.intel_syntax noprefix
.text
start:
.set kit_warp, start + 0xbfe0 - 0x8f000
.set kit_link, start + 0xb300 - 0x8f000
.set warp_continue, start + 0xc0f1 - 0x8f000
.set saved_entrance, start + 0x48bb4 - 0x8f000
.set saved_pose, start + 0x48be0 - 0x8f000
.set pending_map, start + 0x48d48 - 0x8f000
.set kit_menu_init, start + 0x33a1 - 0x8f000
.set kit_next_row, start + 0x2845 - 0x8f000
.set kit_queue, start + 0x33d9 - 0x8f000
.set kit_dispatch, start + 0x3b90 - 0x8f000
.set kit_frame, start + 0xd1e0 - 0x8f000
.set render_rows, start + 0x49444 - 0x8f000
.set action, start + 0x48868 - 0x8f000
.set action_arg, start + 0x4886c - 0x8f000
.set music_pending_map, start + 0x8ac30 - 0x8f000
.set music_track, start + 0x8ac34 - 0x8f000
.set music_ticks, start + 0x8ac38 - 0x8f000
.set music_scope, start + 0x8ac3c - 0x8f000
.set music_choice, start + 0x8ac40 - 0x8f000
.set music_hooks_tried, start + 0x8ac44 - 0x8f000

.equ current_map, 0x21654c4
.equ incoming_map, 0x1eed064
.equ current_bgm, 0x215ef44
.equ request_music, 0x361630
.equ music_status, 0x360c20
.equ release_music, 0x360e50
.equ stop_music, 0x2dede0
.equ play_music, 0x2dece0
.equ native_bgm, 0x26de00
.equ room_area, 0x264f90
.equ map_records, 0x2099d88
.equ revert, 255
.equ row_size, 24

.macro link_entrance address, instruction
    mov ecx, \address
    mov edx, \instruction
    mov r8d, 0x377ab0
    lea r9, [rip + entrance_pose]
    call kit_link
.endm

load_state:
    sub rsp, 0x38
    mov dword ptr [rsp + 0x20], ecx
    // The kit verifies this Steam build before this action can run.
    // Its own link helper validates each original branch destination and
    // leaves an already-installed hook in place.
    link_entrance 0x3534c3, 0xe8
    link_entrance 0x353990, 0xe8
    link_entrance 0x356e59, 0xe8
    link_entrance 0x377aa8, 0xe9
    mov ecx, dword ptr [rsp + 0x20]
    call kit_warp
load_warp_return:
    add rsp, 0x38
    ret

.org 0x100
entrance_pose:
    // Only the saved entrance of the destination of a pending Load State
    // receives the saved pose. All other entrance lookups are native.
    mov eax, dword ptr [rip + pending_map]
    test eax, eax
    je native_entrance
    cmp eax, dword ptr [current_map]
    jne native_entrance
    cmp ecx, dword ptr [rip + saved_entrance]
    jne native_entrance
    movups xmm0, xmmword ptr [rip + saved_pose]
    movups xmmword ptr [rdx], xmm0
    movss xmm0, dword ptr [rdx + 0xc]
    ret
native_entrance:
    mov eax, 0x377ab0
    jmp rax

.org 0x180
teleporter_request:
    // Warp To and Rematch retain their normal special entrance handling.
    // During Load State the field should not run the teleporter arrival.
    lea rax, [rip + load_warp_return]
    cmp qword ptr [rsp + 0x38], rax
    jne normal_teleporter
    mov byte ptr [0x2164dec], 0
    jmp warp_continue
normal_teleporter:
    mov byte ptr [0x2164dec], 2
    mov byte ptr [0x2164ded], sil
    jmp warp_continue

.org 0x200
music_count:
    movzx eax, byte ptr [rip + tracks]
    ret

.org 0x220
music_enter:
    inc ebx
    movsxd rax, ebx
    lea rcx, [rax + rax*2]
    mov qword ptr [r14 + rcx*4 + 0x471c0], 20
    jmp kit_menu_init

.org 0x250
music_row:
    jmp music_status_row

.org 0x290
music_confirm:
    imul rax, r8, row_size
    lea rdx, [rip + tracks + row_size]
    movzx edx, byte ptr [rdx + rax]
    mov ecx, 13 // The existing Kit MUSIC action number.
    xor r8d, r8d
    jmp kit_queue

.org 0x2c0
music_action:
    cmp dword ptr [rip + action], 13
    jne kit_dispatch
    sub rsp, 0x38
    cmp dword ptr [incoming_map], 0
    jge action_unavailable
    mov eax, dword ptr [current_map]
    test eax, eax
    jle action_unavailable
    mov ecx, eax
    call scope_for_room
    test eax, eax
    je action_unavailable
    mov edx, dword ptr [rip + action_arg]
    cmp edx, revert
    je action_revert
    mov dword ptr [rip + music_scope], eax
    or eax, -1
    test edx, edx
    cmovne eax, edx
    mov dword ptr [rip + music_choice], eax
    mov dword ptr [rsp + 0x20], eax
    call install_music_hooks
    jmp action_queue
action_revert:
    mov dword ptr [rip + music_scope], 0
    xor ecx, ecx
    mov eax, native_bgm
    call rax
    mov dword ptr [rsp + 0x20], eax
action_queue:
    mov eax, dword ptr [current_map]
    cmp eax, dword ptr [rip + music_pending_map]
    jne music_begin
    cmp dword ptr [rip + music_ticks], 0
    je music_begin
    mov ecx, dword ptr [rip + music_track]
    cmp ecx, dword ptr [current_bgm]
    je music_begin
    mov eax, release_music
    call rax
music_begin:
    mov eax, dword ptr [current_map]
    mov dword ptr [rip + music_pending_map], eax
    mov dword ptr [rip + music_ticks], 0
    mov ecx, dword ptr [current_bgm]
    cmp ecx, dword ptr [rsp + 0x20]
    je action_ok
    call stop_current
    mov ecx, dword ptr [rsp + 0x20]
    mov dword ptr [rip + music_track], ecx
    test ecx, ecx
    js action_ok
    mov eax, request_music
    call rax
    mov dword ptr [rip + music_ticks], 600
action_ok:
    mov eax, 1
    jmp action_return
action_unavailable:
    mov eax, 2
action_return:
    add rsp, 0x38
    ret

.org 0x400
music_frame:
    sub rsp, 0x28
    cmp dword ptr [rip + music_scope], 0
    je check_pending
    mov ecx, dword ptr [current_map]
    call scope_for_room
    test eax, eax
    je check_pending
    cmp eax, dword ptr [rip + music_scope]
    je check_pending
    mov dword ptr [rip + music_scope], 0
check_pending:
    cmp dword ptr [rip + music_ticks], 0
    je frame_continue
    mov eax, dword ptr [current_map]
    cmp eax, dword ptr [rip + music_pending_map]
    jne cancel_pending
    cmp dword ptr [incoming_map], 0
    jge cancel_pending
    dec dword ptr [rip + music_ticks]
    mov ecx, dword ptr [rip + music_track]
    cmp ecx, dword ptr [current_bgm]
    je cancel_pending
    mov eax, music_status
    call rax
    test eax, eax
    jns check_loaded
    // All native music slots may be busy. Retry only if no slot exists.
    mov ecx, dword ptr [rip + music_track]
    mov eax, request_music
    call rax
    jmp frame_continue
check_loaded:
    cmp eax, 5
    jne frame_continue
    mov ecx, dword ptr [current_bgm]
    call stop_current
    mov ecx, dword ptr [rip + music_track]
    mov eax, play_music
    call rax
cancel_pending:
    mov dword ptr [rip + music_ticks], 0
frame_continue:
    add rsp, 0x28
    jmp kit_frame

// Drop the current song from the game's preload table before stopping it.
// The second call also handles songs started without a preload table entry.
stop_current:
    test ecx, ecx
    js stop_return
    sub rsp, 0x38
    mov dword ptr [rsp + 0x20], ecx
    mov eax, release_music
    call rax
    mov ecx, dword ptr [rsp + 0x20]
    cmp ecx, dword ptr [current_bgm]
    jne stop_done
    mov eax, stop_music
    call rax
stop_done:
    add rsp, 0x38
stop_return:
    ret

.org 0x540
music_status_row:
    movsxd r8, eax
    shl r8, 5
    add r8, r10
    imul rcx, r13, row_size
    lea rdx, [rip + tracks + 1]
    add rdx, rcx
    inc eax
    mov dword ptr [rip + render_rows], eax
    mov qword ptr [r8], rdx
    mov qword ptr [r8 + 8], rbx
    mov word ptr [r8 + 0x10], 0
    mov dword ptr [r8 + 0x14], esi
    mov dword ptr [r8 + 0x18], -1
    mov dword ptr [r8 + 0x1c], ebx
    movzx ecx, byte ptr [rdx + row_size - 1]
    test ecx, ecx
    je music_row_done
    cmp ecx, revert
    je music_row_done
    cmp ecx, dword ptr [rip + music_track]
    jne check_playing
    cmp dword ptr [rip + music_ticks], 0
    je check_playing
    lea rcx, [rip + loading_label]
    jmp music_row_status
check_playing:
    cmp ecx, dword ptr [current_bgm]
    jne music_row_done
    lea rcx, [rip + playing_label]
music_row_status:
    mov qword ptr [r8 + 8], rcx
music_row_done:
    mov r9, qword ptr [rsp + 0x90]
    jmp kit_next_row

loading_label: .asciz "LOADING"
playing_label: .asciz "PLAYING"

.org 0x680
scope_for_room:
    // The map-record table groups rooms by the same location ID used for
    // their area names. Group 1 is shared by unrelated ungrouped rooms.
    xor eax, eax
    test ecx, ecx
    jle scope_return
    lea eax, [rcx + 0x10000]
    mov rdx, qword ptr [map_records]
    test rdx, rdx
    je scope_return
    mov r8d, dword ptr [rdx + 8]
    sub r8d, dword ptr [rdx + 4]
    shr r8d, 3
    cmp ecx, r8d
    jae scope_return
    sub rsp, 0x28
    mov dword ptr [rsp + 0x20], eax
    mov eax, room_area
    call rax
    cmp eax, 1
    cmovbe eax, dword ptr [rsp + 0x20]
    add rsp, 0x28
scope_return:
    ret

.macro link_bgm address
    mov ecx, \address
    mov edx, 0xe8
    mov r8d, native_bgm
    lea r9, [rip + choose_area_bgm]
    call kit_link
.endm

install_music_hooks:
    cmp byte ptr [rip + music_hooks_tried], 0
    jne hooks_return
    sub rsp, 0x28
    link_bgm 0x345413
    link_bgm 0x345784
    link_bgm 0x35cc46
    mov byte ptr [rip + music_hooks_tried], 1
    add rsp, 0x28
hooks_return:
    ret

choose_area_bgm:
    cmp dword ptr [rip + music_scope], 0
    je native_area_bgm
    sub rsp, 0x38
    mov dword ptr [rsp + 0x20], ecx
    mov ecx, dword ptr [current_map]
    call scope_for_room
    mov ecx, dword ptr [rsp + 0x20]
    add rsp, 0x38
    test eax, eax
    je native_area_bgm
    cmp eax, dword ptr [rip + music_scope]
    jne leave_music_scope
    mov eax, dword ptr [rip + music_choice]
    ret
leave_music_scope:
    mov dword ptr [rip + music_scope], 0
native_area_bgm:
    mov eax, native_bgm
    jmp rax

.org 0x800
tracks: // The generator appends the count and fixed-width track labels.
