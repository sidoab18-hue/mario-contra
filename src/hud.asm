; ============================================================
; mario-contra - HUD: weapon icon, weapon name, ammo counter
;   The HUD lives in tile rows 0..3 (upper sky band) so it never
;   overlaps sprites or the play field. Writes go through a small
;   vblank queue (max 20 entries per frame) -> zero tearing.
; ============================================================
HUD_ROW1_LO = $40            ; nametable row 2 low byte: the band renders one
                             ; row higher than it is written, so writing row 2 puts
                             ; the glyphs on pixel rows 8-14, clear of the top edge

; ------------------------------------------------------------
hud_draw_full:
        jsr hud_restart
        jsr hud_separator
        rts

; ------------------------------------------------------------
; hud_restart : request a full weapon-line redraw
;   The column cursor MUST be rewound here. hud_weapon_line only resets the
;   queue cursor, so after the first pass hud_col stayed at 26 and every later
;   refresh hit "@finished" on its first frame: the HUD then showed the boot
;   weapon (SHOT 040) forever, whatever the player selected.
; ------------------------------------------------------------
hud_restart:
        lda #0
        sta hud_col
        sta hud_qidx
        lda #1
        sta hud_dirty
        rts

; ------------------------------------------------------------
; hud_separator : tile row 4 = solid ground tiles (visual divider)
; ------------------------------------------------------------
hud_separator:
        lda #$20
        sta ppu_hi
        lda #$80
        sta ppu_lo
        jsr ppu_addr_set
        ldx #32
        lda #TILE_GROUND_TOP
@l:     sta PPUDATA
        dex
        bne @l
        rts

; ------------------------------------------------------------
; hud_tick : continue / start a weapon-line refresh when dirty
; ------------------------------------------------------------
hud_tick:
        lda hud_dirty
        bne @go
        rts
@go:    jsr hud_weapon_line
        rts

; ------------------------------------------------------------
; hud_weapon_line : fills the vblank queue for columns hud_col..26
;   of tile row 1, then flags the next frame if not finished.
;   column layout (row 1):
;     1         = weapon icon (2 tiles: 1,2)
;     4..7      = weapon name   (4 tiles, see hud_name_tile)
;     24,25,26  = ammo (3 digits)
;   Everything is a background tile: the HUD can never overlap a sprite.
; ------------------------------------------------------------
hud_weapon_line:
        lda #0
        sta hud_qidx
@emit:
        lda hud_col
        cmp #26
        bcs @finished
        ; ---- choose the tile for this column ----
        cmp #1
        bne @c2
        jsr hud_icon_tile0
        jmp @push
@c2:    cmp #2
        bne @c24
        jsr hud_icon_tile1
        jmp @push
@c24:   cmp #22
        bne @c25
        jsr hud_digit_hundreds
        jmp @push
@c25:   cmp #23
        bne @c26
        jsr hud_digit_tens
        jmp @push
@c26:   cmp #24
        bne @blank
        jsr hud_digit_ones
        jmp @push
@blank: jsr hud_name_tile
        bne @push
        ; the weapon name sits at columns 4..7, so a name tile of SKY would be
        ; blanked right after being written; everything else in the row is sky
        lda #TILE_SKY
@push:  jsr hud_queue_tile
        ; ---- queue full? finish next frame ----
        lda hud_qidx
        cmp #QUEUE_BYTES-2
        bcc @emit
        lda #1
        sta hud_dirty
        rts
@finished:
        lda #0
        sta hud_dirty
        rts

; ------------------------------------------------------------
; hud_name_tile : columns 4..7 spell the weapon (SHOT / AK47 / SMG)
;   returns A = tile, or A = 0 when the column is not part of the name
; ------------------------------------------------------------
hud_name_tile:
        lda hud_col
        sec
        sbc #4
        bmi @none                    ; columns 0..3
        cmp #4
        bcs @none                    ; columns 8+
        tax
        lda cur_weapon
        beq @shot
        cmp #1
        beq @ak
        lda hud_smg,x
        rts
@shot:  lda hud_shot,x
        rts
@ak:    lda hud_ak,x
        rts
@none:  lda #0
        rts

hud_shot: .db TILE_F_S, TILE_F_H, TILE_F_O, TILE_F_T
hud_ak:   .db TILE_F_A, TILE_F_K, TILE_BG_4, TILE_BG_7   ; BG-bank digits 4 and 7
hud_smg:  .db TILE_F_S, TILE_F_M, TILE_F_G, TILE_SKY

; ---- tile pickers ----
hud_icon_tile0:
        lda cur_weapon
        asl
        tay
        lda weapon_icon,y
        rts
hud_icon_tile1:
        lda cur_weapon
        asl
        tay
        lda weapon_icon+1,y
        rts
hud_digit_hundreds:
        jsr hud_ammo_digits
        lda tmp1
        clc
        adc #TILE_BG_0
        rts
hud_digit_tens:
        jsr hud_ammo_digits
        lda tmp2
        clc
        adc #TILE_BG_0
        rts
hud_digit_ones:
        jsr hud_ammo_digits
        lda tmp3
        clc
        adc #TILE_BG_0
        rts

hud_ammo_digits:
        jsr ammo_ptr
        lda $00,x
        jmp digits3

; ------------------------------------------------------------
; hud_queue_tile : A = tile -> queue entry [hi, lo, tile]
;   entry address = $2000 + 32 (row 1) + hud_col
; ------------------------------------------------------------
hud_queue_tile:
        sta tmp4
        ldx hud_qidx
        lda #$20
        sta VBLANK_QUEUE+0,x
        lda #HUD_ROW1_LO
        clc
        adc hud_col
        sta VBLANK_QUEUE+1,x
        lda tmp4
        sta VBLANK_QUEUE+2,x
        inx
        inx
        inx
        stx hud_qidx
        inc hud_col
        rts

; ------------------------------------------------------------
; digits3 : A = 0..255 -> tmp1 hundreds, tmp2 tens, tmp3 ones
; ------------------------------------------------------------
digits3:
        sta tmp0
        ldx #0
@h:     cmp #100
        bcc @t
        sec
        sbc #100
        inx
        jmp @h
@t:     stx tmp1
        ldx #0
@e:     cmp #10
        bcc @d
        sec
        sbc #10
        inx
        jmp @e
@d:     sta tmp3
        stx tmp2
        rts
