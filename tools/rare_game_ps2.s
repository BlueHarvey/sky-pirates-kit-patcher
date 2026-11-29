/* The kit's GS upload still owns the panel and its DMA buffer. */
.set noreorder
.set mips3
.text

.macro jump address, opcode=0x08000000
    .word (\opcode | (\address >> 2))
.endm

.macro hi reg, value
    lui \reg, ((\value + 0x8000) >> 16)
.endm

.macro load reg, value
    hi \reg, \value
    lw \reg, ((\value & 0x7fff) - (\value & 0x8000))(\reg)
.endm

.global rare_gate
rare_gate:
    bnez $v0, show_panel
    nop
    load $v0, CURRENT_MAP
    addiu $v1, $zero, 540
    beq $v0, $v1, show_panel
    addiu $v1, $zero, 154
    beq $v0, $v1, show_panel
    nop
    jump SKIP_PANEL
    nop
show_panel:
    jump SHOW_PANEL
    lui $v0, PANEL_DATA_HI

.global panel_x
panel_x:
    load $t0, CHEST_TRACKING
    beqz $t0, panel_x_done
    daddiu $v0, $v0, -318
    daddiu $v0, $v0, -54
panel_x_done:
    jr $ra
    nop

.global panel_width
panel_width:
    load $v0, CHEST_TRACKING
    beqz $v0, panel_width_done
    addiu $v0, $zero, 294
    addiu $v0, $zero, 348
panel_width_done:
    jr $ra
    nop

.global panel_position
panel_position:
    load $t0, CHEST_TRACKING
    beqz $t0, panel_position_done
    nop
    load $t0, PANEL_ROW_COUNT
    srl $v0, $t0, 1
    addu $v0, $v0, $t0
    andi $t0, $t0, 1
    addu $v0, $v0, $t0
    addiu $t0, $zero, 348
    multu $v0, $t0
    mflo $s1
    addiu $s1, $s1, 3
panel_position_done:
    jump PANEL_POSITION
    nop

.global rare_rows
rare_rows:
    load $v0, CHEST_TRACKING
    addiu $sp, $sp, -128
    sd $s0, 32($sp)
    sd $s1, 40($sp)
    sd $s2, 48($sp)
    sd $s3, 56($sp)
    sd $s4, 64($sp)
    sd $s5, 72($sp)
    sd $s6, 80($sp)
    sd $s7, 88($sp)
    sd $fp, 96($sp)
    sd $gp, 104($sp)
    sd $ra, 112($sp)
    bnez $v0, chest_rows
    nop
    load $a0, CURRENT_MAP
    hi $a1, FIELD_VM
    jal rare_capture
    addiu $a1, $a1, ((FIELD_VM & 0x7fff) - (FIELD_VM & 0x8000))
    sw $v0, 24($sp)
    lui $v1, 0x0400
    and $v1, $v0, $v1
    beqz $v1, draw_rows
    addiu $v0, $zero, -1
    hi $a0, PEEK_RNG
    jal rare_predict
    addiu $a0, $a0, ((PEEK_RNG & 0x7fff) - (PEEK_RNG & 0x8000))
draw_rows:
    sw $v0, 16($sp)
    lw $a3, 24($sp)
    load $a0, PANEL_PIXELS
    load $a1, PANEL_FIRST_ROW
    load $a2, PANEL_ROW_COUNT
    jal rare_draw
    nop
restore_rows:
    ld $s0, 32($sp)
    ld $s1, 40($sp)
    ld $s2, 48($sp)
    ld $s3, 56($sp)
    ld $s4, 64($sp)
    ld $s5, 72($sp)
    ld $s6, 80($sp)
    ld $s7, 88($sp)
    ld $fp, 96($sp)
    ld $gp, 104($sp)
    ld $ra, 112($sp)
    jr $ra
    addiu $sp, $sp, 128
chest_rows:
    jump CHEST_ROWS, 0x0c000000
    nop
    load $a0, PANEL_PIXELS
    load $a1, PANEL_FIRST_ROW
    load $a2, PANEL_ROW_COUNT
    load $a3, LOOT_SEED
    jal chest_draw_drop
    nop
    b restore_rows
    nop
