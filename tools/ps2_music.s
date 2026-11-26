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
.equ state, MUSIC_BASE + 0x400
.equ revert_label, MUSIC_BASE + 0x420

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
    move $s0, $v1
    call CURRENT_MAP
    nop
    move $s1, $v0
    lw $v0, scope($s0)
    beqz $v0, check_pending
    nop
    bal scope_for_room
    move $a0, $s1
    beqz $v0, check_pending
    lw $v1, scope($s0)
    beq $v0, $v1, check_pending
    nop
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
    call CURRENT_MAP
    nop
    bal scope_for_room
    move $a0, $v0
    lw $a0, 0($sp)
    ld $ra, 8($sp)
    addiu $sp, $sp, 16
    beqz $v0, original_default
    address $v1, state
    lw $a1, scope($v1)
    bne $v0, $a1, left_area
    nop
    jr $ra
    lw $v0, choice($v1)
left_area:
    sw $zero, scope($v1)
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
    addiu $sp, $sp, -16
    sd $ra, 8($sp)
    sw $v0, 0($sp)
    call ROOM_AREA
    nop
    sltiu $v1, $v0, 2
    beqz $v1, scope_done
    nop
    lw $v0, 0($sp)
scope_done:
    ld $ra, 8($sp)
    addiu $sp, $sp, 16
scope_return:
    jr $ra
    nop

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

.org 0x400
    .space 20
.org 0x420
    .asciz "REVERT TO ORIGINAL"
.org 0x440
    /* The generator appends the revert sentinel and the existing tracks. */
