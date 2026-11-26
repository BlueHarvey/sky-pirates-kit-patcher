/* R5900 music extension for the verified Kit v24 boot programs. */
.set noreorder
.set mips3
.text

.macro call address
    .word (0x0c000000 | (\address >> 2))
.endm

.macro tail address
    .word (0x08000000 | (\address >> 2))
.endm

.macro address reg, value
    lui \reg, ((\value + 0x8000) >> 16)
    addiu \reg, \reg, (\value & 0x7fff) - (\value & 0x8000)
.endm

.equ scope, 0
.equ choice, 4
.equ pending_room, 8
.equ pending_track, 12
.equ pending_ticks, 16
.equ state, MUSIC_BASE + 0x600
.equ revert_label, MUSIC_BASE + 0x620

music_select:
    b select_track
    nop
music_frame:
    b update_music
    nop
music_default:
    b choose_area_music
    nop
music_row:
    b render_music_row
    nop
music_play_start:
    b guard_script_music
    addiu $t3, $zero, 0
music_play_fade:
    b guard_script_music
    addiu $t3, $zero, 1
music_play_resume:
    b guard_script_music
    addiu $t3, $zero, 2
music_play_replace:
    b guard_script_music
    addiu $t3, $zero, 3

select_track:
    addiu $sp, $sp, -32
    sd $ra, 24($sp)
    sd $s0, 16($sp)
    sd $s1, 8($sp)
    sd $s2, 0($sp)
    move $s1, $a0
    call CURRENT_MAP
    nop
    move $s2, $v0
    bal scope_for_room
    move $a0, $v0
    beqz $v0, select_done
    address $s0, state
    addiu $v1, $zero, 255
    beq $s1, $v1, select_original
    nop
    sw $v0, scope($s0)
    bnez $s1, save_choice
    nop
    addiu $s1, $zero, -1
save_choice:
    b begin_selection
    sw $s1, choice($s0)
select_original:
    sw $zero, scope($s0)
    call NATIVE_DEFAULT
    move $a0, $zero
    move $s1, $v0
begin_selection:
    sw $s2, pending_room($s0)
    sw $zero, pending_ticks($s0)
    address $v1, KIT_PENDING
    sw $zero, 0($v1)
    call CURRENT_BGM
    nop
    beq $v0, $s1, select_done
    nop
    bltz $v0, clear_preloads
    move $a0, $v0
    call STOP_BGM
    nop
clear_preloads:
    call CLEAR_PRELOADS
    nop
    bltz $s1, select_done
    nop
    sw $s1, pending_track($s0)
    addiu $v0, $zero, 900
    sw $v0, pending_ticks($s0)
    address $v1, KIT_PENDING
    sw $s1, 0($v1)
    call REQUEST_BGM
    move $a0, $s1
select_done:
    ld $ra, 24($sp)
    ld $s0, 16($sp)
    ld $s1, 8($sp)
    ld $s2, 0($sp)
    jr $ra
    addiu $sp, $sp, 32

update_music:
    address $v1, state
    lw $v0, scope($v1)
    lw $a0, pending_ticks($v1)
    or $v0, $v0, $a0
    bnez $v0, music_active
    nop
    jr $ra
    nop
music_active:
    addiu $sp, $sp, -32
    sd $ra, 24($sp)
    sd $s0, 16($sp)
    sd $s1, 8($sp)
    sd $s2, 0($sp)
    move $s0, $v1
    call CURRENT_MAP
    nop
    move $s1, $v0
    address $v1, INCOMING_MAP
    lw $v0, 0($v1)
    blez $v0, check_field_ready
    nop
    bne $v0, $s1, check_field_ready
    lw $v0, scope($s0)
    beqz $v0, check_field_ready
    nop
    bal scope_for_room
    move $a0, $s1
    beqz $v0, check_field_ready
    lw $v1, scope($s0)
    bne $v0, $v1, left_music_area
    nop
check_field_ready:
    call FIELD_READY
    nop
    beqz $v0, frame_done
    nop
    lw $v0, scope($s0)
    beqz $v0, check_pending
    nop
    bal scope_for_room
    move $a0, $s1
    beqz $v0, check_pending
    lw $v1, scope($s0)
    bne $v0, $v1, left_music_area
    nop
    lw $s2, choice($s0)
    call CURRENT_BGM
    nop
    beq $v0, $s2, check_pending
    nop
    bltz $v0, schedule_recovery
    move $a0, $v0
    call STOP_BGM
    nop
schedule_recovery:
    bltz $s2, frame_done
    lw $v0, pending_room($s0)
    bne $v0, $s1, recover_playback
    lw $v1, pending_ticks($s0)
    bnez $v1, check_pending
    nop
recover_playback:
    sw $s1, pending_room($s0)
    sw $s2, pending_track($s0)
    addiu $v0, $zero, 900
    sw $v0, pending_ticks($s0)
    address $v1, KIT_PENDING
    sw $s2, 0($v1)
    call REQUEST_BGM
    move $a0, $s2
    b check_pending
    nop
left_music_area:
    b cancel_pending
    sw $zero, scope($s0)
check_pending:
    lw $v0, pending_ticks($s0)
    beqz $v0, frame_done
    lw $v1, pending_room($s0)
    bne $s1, $v1, cancel_pending
    addiu $v0, $v0, -1
    beqz $v0, cancel_pending
    sw $v0, pending_ticks($s0)
    lw $s1, pending_track($s0)
    call CURRENT_BGM
    nop
    beq $v0, $s1, cancel_pending
    nop
    call BGM_STATUS
    move $a0, $s1
    addiu $v1, $zero, 5
    bne $v0, $v1, frame_done
    nop
    call CURRENT_BGM
    nop
    bltz $v0, play_loaded
    move $a0, $v0
    call STOP_BGM
    nop
play_loaded:
    call PLAY_BGM
    move $a0, $s1
cancel_pending:
    sw $zero, pending_ticks($s0)
    address $v1, KIT_PENDING
    sw $zero, 0($v1)
frame_done:
    ld $ra, 24($sp)
    ld $s0, 16($sp)
    ld $s1, 8($sp)
    ld $s2, 0($sp)
    jr $ra
    addiu $sp, $sp, 32

choose_area_music:
    address $v1, state
    lw $v0, scope($v1)
    beqz $v0, original_default
    nop
    addiu $sp, $sp, -16
    sd $ra, 8($sp)
    sw $a0, 0($sp)
    bal scope_during_transition
    nop
    lw $a0, 0($sp)
    ld $ra, 8($sp)
    addiu $sp, $sp, 16
    beqz $v0, original_default
    address $v1, state
    lw $a1, scope($v1)
    bne $v0, $a1, original_default
    nop
    jr $ra
    lw $v0, choice($v1)
original_default:
    tail NATIVE_DEFAULT
    nop

scope_for_room:
    blez $a0, scope_return
    move $v0, $zero
    lui $v0, 1
    addu $v0, $v0, $a0
    address $v1, MAP_RECORDS
    lw $v1, 0($v1)
    beqz $v1, scope_return
    nop
    lw $t0, 8($v1)
    lw $t1, 4($v1)
    subu $t0, $t0, $t1
    srl $t0, $t0, 3
    sltu $t0, $a0, $t0
    beqz $t0, scope_return
    nop
    addu $v1, $v1, $t1
    sll $t0, $a0, 3
    addu $t0, $t0, $v1
    lw $t1, 0($t0)
    lhu $t2, 4($t0)
scope_record:
    lhu $a0, 6($t0)
    sltiu $a1, $a0, 2
    beqz $a1, scope_named
    nop
    /* Nameless variants repeat the three identifiers of the previous room. */
    beq $t0, $v1, scope_return
    nop
    addiu $t0, $t0, -8
    lw $a0, 0($t0)
    bne $a0, $t1, scope_return
    nop
    lhu $a0, 4($t0)
    beq $a0, $t2, scope_record
    nop
scope_return:
    jr $ra
    nop
scope_named:
    jr $ra
    move $v0, $a0

scope_during_transition:
    address $a0, INCOMING_MAP
    lw $a0, 0($a0)
    bgtz $a0, scope_for_room
    nop
    addiu $sp, $sp, -16
    sd $ra, 8($sp)
    call CURRENT_MAP
    nop
    move $a0, $v0
    ld $ra, 8($sp)
    b scope_for_room
    addiu $sp, $sp, 16

guard_script_music:
    address $v1, state
    lw $v0, scope($v1)
    beqz $v0, run_native_music
    nop
    addiu $sp, $sp, -48
    sd $ra, 40($sp)
    sd $a0, 0($sp)
    sd $a1, 8($sp)
    sd $a2, 16($sp)
    sd $a3, 24($sp)
    bal scope_during_transition
    sd $t3, 32($sp)
    call CURRENT_BGM
    move $t4, $v0
    move $t1, $v0
    move $v0, $t4
    ld $a0, 0($sp)
    ld $a1, 8($sp)
    ld $a2, 16($sp)
    ld $a3, 24($sp)
    ld $t3, 32($sp)
    ld $ra, 40($sp)
    addiu $sp, $sp, 48
    beqz $v0, run_native_music
    address $v1, state
    lw $t0, scope($v1)
    bne $v0, $t0, run_native_music
    lw $t0, choice($v1)
    bltz $a0, script_stop
    nop
    bne $a0, $t0, skip_native_music
    nop
script_stop:
    bne $t1, $t0, run_native_music
    nop
skip_native_music:
    jr $ra
    move $v0, $zero
run_native_music:
    beqz $t3, native_play_start
    addiu $t0, $zero, 1
    beq $t3, $t0, native_play_fade
    addiu $t0, $zero, 2
    beq $t3, $t0, native_play_resume
    nop
    addiu $sp, $sp, -32
    tail (PLAY_REPLACE+8)
    sd $s0, 0($sp)
native_play_start:
    addiu $sp, $sp, -16
    tail (PLAY_START+8)
    sd $s0, 0($sp)
native_play_fade:
    addiu $sp, $sp, -32
    tail (PLAY_FADE+8)
    sd $s0, 0($sp)
native_play_resume:
    addiu $sp, $sp, -16
    tail (PLAY_RESUME+8)
    sd $s0, 0($sp)

render_music_row:
    beqz $s2, render_stop
    addiu $v1, $zero, 1
    bne $s2, $v1, render_track
    nop
    address $a0, revert_label
    move $a2, $s3
    tail RENDER_LABEL
    move $a1, $zero
render_stop:
    tail RENDER_STOP
    nop
render_track:
    tail RENDER_TRACK
    lui $v0, ((TRACK_TABLE + 0x8000) >> 16)

.org 0x600
    .space 20
.org 0x620
    .asciz "REVERT TO ORIGINAL"

.org 0x640
    b guard_teardown
    addiu $t3, $zero, 0
    b guard_fade
    addiu $t3, $zero, 1
    b guard_release
    addiu $t3, $zero, 2
    b guard_teardown
    addiu $t3, $zero, 3
    b guard_field_music
    nop
    b guard_teardown
    addiu $t3, $zero, 4

/* Return the playing selection, or -1 if the native music can proceed. */
playing_area_choice:
    address $v1, state
    lw $v0, scope($v1)
    beqz $v0, no_playing_choice
    lw $v0, choice($v1)
    bltz $v0, no_playing_choice
    nop
    addiu $sp, $sp, -16
    sd $ra, 8($sp)
    call CURRENT_BGM
    nop
    address $v1, state
    lw $t0, choice($v1)
    bne $v0, $t0, playing_choice_done
    nop
    bal scope_during_transition
    nop
    address $v1, state
    lw $t0, scope($v1)
    bne $v0, $t0, playing_choice_done
    nop
    b playing_choice_return
    lw $v0, choice($v1)
playing_choice_done:
    addiu $v0, $zero, -1
playing_choice_return:
    ld $ra, 8($sp)
    jr $ra
    addiu $sp, $sp, 16
no_playing_choice:
    jr $ra
    addiu $v0, $zero, -1

/* Skip the room loader's fade, stop, wait, release and replay phases. */
guard_field_music:
    addiu $sp, $sp, -16
    sd $ra, 8($sp)
    bal playing_area_choice
    nop
    ld $ra, 8($sp)
    addiu $sp, $sp, 16
    bltz $v0, native_field_music
    nop
    tail FIELD_MUSIC_DONE
    nop
native_field_music:
    address $ra, (FIELD_MUSIC + 8)
    tail (CURRENT_BGM + 0x60)
    addiu $a0, $zero, -1

guard_fade:
    bnez $a2, native_fade
    nop
    b guard_teardown
    nop
guard_release:
    beqz $a0, native_release
    nop
guard_teardown:
    addiu $sp, $sp, -48
    sd $ra, 40($sp)
    sd $a0, 0($sp)
    sd $a1, 8($sp)
    sd $a2, 16($sp)
    sd $a3, 24($sp)
    bal playing_area_choice
    sd $t3, 32($sp)
    ld $a0, 0($sp)
    ld $a1, 8($sp)
    ld $a2, 16($sp)
    ld $a3, 24($sp)
    ld $t3, 32($sp)
    ld $ra, 40($sp)
    addiu $sp, $sp, 48
    bltz $v0, native_teardown
    addiu $t0, $zero, 2
    beq $t3, $t0, check_release_slot
    nop
    bltz $a0, skip_native_music
    nop
    beq $a0, $v0, skip_native_music
    nop
    b native_teardown
    nop
check_release_slot:
    lbu $t0, 1($a0)
    beq $t0, $v0, skip_native_music
    nop
native_teardown:
    beqz $t3, native_stop
    addiu $t0, $zero, 1
    beq $t3, $t0, native_fade
    addiu $t0, $zero, 2
    beq $t3, $t0, native_release
    addiu $t0, $zero, 3
    beq $t3, $t0, native_schedule_stop
    nop
    tail NATIVE_WAIT_FOR_STOP
    nop
native_stop:
    addiu $sp, $sp, -32
    tail (STOP_BGM + 8)
    sd $s0, 0($sp)
native_fade:
    addiu $sp, $sp, -32
    tail (FADE_BGM + 8)
    sd $s0, 0($sp)
native_release:
    addiu $sp, $sp, -32
    tail (RELEASE_SLOT + 8)
    sd $s1, 8($sp)
native_schedule_stop:
    addiu $sp, $sp, -32
    tail (SCHEDULE_STOP + 8)
    sd $s0, 0($sp)

.org 0xa00
    /* The generator appends the revert sentinel and the existing tracks. */
