; ============================================================
; mario-contra - reset handler
;   The iNES header is emitted once, in main.asm, right before .org $C000.
;   NROM-256 (mapper 0): 32 KiB PRG, one 16 KiB window mirrored at
;   $8000-$BFFF and $C000-$FFFF. Our code+data live at $C000-$FFFF, so every
;   PRG reference is correct in both windows.
; ============================================================
        .inesprg 2
        .ineschr 1
        .inesmir 0
        .inesmap 0


reset:
        sei
        cld
        ldx #$FF
        txs
        lda #0
        sta PPUCTRL
        sta PPUMASK
        ldx #0
@w1:    bit PPUSTATUS
        bpl @w1
@w2:    bit PPUSTATUS
        bpl @w2

        ; ---- clear all RAM ----
        lda #0
        tax
@zp:    sta $00,x
        sta $0100,x
        sta $0300,x
        sta $0400,x
        sta $0500,x
        sta $0600,x
        sta $0700,x
        inx
        bne @zp
        ldx #0
        lda #$F8
@oam:   sta OAM_SHADOW,x
        inx
        bne @oam

        jsr game_init
        jmp main_loop
