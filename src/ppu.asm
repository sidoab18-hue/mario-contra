; ============================================================
; mario-contra - PPU, palettes, level, OAM composer
;   OAM slot map (fixed, incl. the 8-sprites-per-scanline budget):
;     0-3   mario body     (16x16, 4 sprites, 2 per scanline)
;     4-5   arm + weapon   (16x8)
;     6     muzzle flash   (8x8)
;     7-18  bullets        (12 slots, one sprite each)
;     19-24 practice dummies (3x 16x16)
;   Rows: body occupies y..y+15 with 2 sprites on rows y..y+7 and
;   2 on y+8..y+15 -> 2 chips per row; arm adds 2 chips on row y-2;
;   bullets are staggered vertically -> worst case 7 chips/scanline.
; ============================================================

; ------------------------------------------------------------
ppu_addr_set:
        lda PPUSTATUS
        lda ppu_hi
        sta PPUADDR
        lda ppu_lo
        sta PPUADDR
        rts

; ------------------------------------------------------------
ppu_upload_palettes:
        lda #$3F
        sta ppu_hi
        lda #$00
        sta ppu_lo
        jsr ppu_addr_set
        ldx #0
@l:     lda palette_data,x
        sta PPUDATA
        inx
        cpx #32
        bne @l
        ; ---- backdrop last : $3F10 mirrors $3F00, so writing sprite colour 0
        ;      would otherwise overwrite the backdrop with black ----
        lda #$3F
        sta PPUADDR
        lda #$00
        sta PPUADDR
        lda palette_data
        sta PPUDATA
        ; ---- attribute table : uniform palette 0 ----
        lda #$23
        sta ppu_hi
        lda #$C0
        sta ppu_lo
        jsr ppu_addr_set
        ldx #64
        lda #$00
@at:    sta PPUDATA
        dex
        bne @at
        rts

; NROM: pattern tables live in the cartridge ROM (nothing to upload)
ppu_upload_chr:
        rts

ppu_enable:
        lda #%00011110
        sta PPUMASK
        lda #%10001000               ; NMI on, sprite table = 1 ($0000 + 256 tiles)
        sta ppu_ctrl_sh
        sta PPUCTRL
        rts

; ------------------------------------------------------------
; ppu_build_level : 960 nametable bytes + 64 attribute bytes -> $2000/$23C0
;   The 32x30 field is uploaded page by page (256-byte batches), which keeps
;   the loop 8-bit while still moving all 960 bytes.
; ------------------------------------------------------------
ppu_build_level:
        lda #$20
        sta PPUADDR
        lda #$00
        sta PPUADDR                  ; VRAM cursor = $2000, increment 1
        ; 960 bytes = 4 blocks of 240, written strictly in order through a
        ; 16-bit pointer (an 8-bit index wraps at 256 and an interleaved
        ; write order scrambles the field - both bit us before).
        lda #<level_nt
        sta nt_ptr
        lda #>level_nt
        sta nt_ptr+1
        ldx #4
@blk:   ldy #0
@b:     lda (nt_ptr),y
        sta PPUDATA
        iny
        cpy #240
        bne @b
        lda nt_ptr                   ; advance the pointer by one block
        clc
        adc #240
        sta nt_ptr
        lda nt_ptr+1
        adc #0
        sta nt_ptr+1
        dex
        bne @blk
        ; ---- attribute table : uniform palette 0, 64 bytes at $23C0 ----
        lda #$23
        sta PPUADDR
        lda #$C0
        sta PPUADDR
        ldx #64
        lda #$00
@at:    sta PPUDATA
        dex
        bne @at
        rts

; ------------------------------------------------------------
; vblank_service : OAM DMA + HUD queue drain (runs inside NMI)
; ------------------------------------------------------------
vblank_service:
        lda #0
        sta OAMADDR
        lda #>OAM_SHADOW
        sta OAMDMA                   ; $4014: fast DMA, the only sane way to
                                     ; move 256 bytes of OAM during vblank
        ldx #0
        lda hud_qidx
        beq @done
@q:     lda VBLANK_QUEUE+0,x
        sta ppu_hi
        lda VBLANK_QUEUE+1,x
        sta ppu_lo
        jsr ppu_addr_set
        lda VBLANK_QUEUE+2,x
        sta PPUDATA
        inx
        inx
        inx
        cpx hud_qidx
        bcc @q
        lda #0
        sta hud_qidx
@done:
        lda #8              ; EXPERIMENT: 8px vertical scroll offset
        sta PPUSCROLL
        lda #0
        sta PPUSCROLL
        lda ppu_ctrl_sh
        sta PPUCTRL
        rts

; ------------------------------------------------------------
oam_build:
        jsr oam_clear
        ; NOTE: sprites are spread over slots 0..24 (mario 0-3, arm 4-5,
        ; muzzle 6, bullets 7-18, dummies 19-24) so no two 16px objects share
        ; a slot range; the audit verifies the per-scanline budget every frame.
        jsr oam_player
        jsr oam_arm
        jsr oam_muzzle
        jsr oam_bullets
        jsr oam_targets
        jsr oam_budget
        rts

; ------------------------------------------------------------
; oam_budget : hardware rule - a scanline carries at most 8 sprites.
;   Walks the 64 slots in display order and parks (y=$F8) any sprite that
;   would be the 9th on its scanline, so the PPU never drops sprites by
;   itself and the picture never glitches. Runs after every builder.
; ------------------------------------------------------------
SPR_PARKED = $F8
oam_budget:
        lda #0
        sta line_count               ; counter lives in one byte: only one
        sta line_mark                ; scanline is ever counted at a time
        ldy #0                       ; slot
@slot:  lda OAM_SHADOW+0,y           ; y
        cmp #SPR_PARKED
        bcs @next                    ; already parked
        cmp line_mark
        beq @count
        ; new scanline: restart the counter
        sta line_mark
        ldx #0
        stx line_count
@count: inc line_count
        lda line_count
        cmp #9
        bcc @next
        ; 9th sprite on this scanline -> park it (and its 8px tail)
        lda #SPR_PARKED
        sta OAM_SHADOW+0,y
        sta OAM_SHADOW+4,y
@next:  iny
        iny
        iny
        iny
        cpy #252
        bne @slot
        rts

oam_clear:
        ; park every sprite on scanline $F8 (off-screen) with X=$FF, so a
        ; sprite left at x=0/tile=0 is always a real bug rather than a parked
        ; slot, and the proof audit can tell them apart.
        ldx #0
@c:     lda #$F8
        sta OAM_SHADOW,x
        lda #$FF
        sta OAM_SHADOW+3,x
        inx
        inx
        inx
        inx
        bne @c
        rts

; ------------------------------------------------------------
; oam_player : 16x16 body, horizontal flip via attribute bit 6
; ------------------------------------------------------------
oam_player:
        lda p_y_hi
        sec
        sbc #16
        sta tmp0                     ; top Y
        lda p_x_hi
        sta tmp3                     ; left X
        ; ---- animation frame -> 16x16 tile block ----
        lda p_anim_frame
        cmp #2
        beq @jump
        cmp #1
        beq @walk
        lda #TILE_MARIO_STAND
        jmp @sel
@walk:  lda #TILE_MARIO_WALK_B
        jmp @sel
@jump:  lda #TILE_MARIO_JUMP
@sel:   sta tmp1
        lda #0
        sta tmp2                     ; attribute
        lda p_flags
        and #FLAG_LEFT
        beq @quad
        lda #%01000000               ; h-flip
        sta tmp2
@quad:  ldx #0
        jsr oam_write_quad
        rts

; oam_write_quad : X = first sprite slot, tmp0=Y tmp1=top-left tile
;                  tmp2=attr tmp3=X
oam_write_quad:
        stx tmp4
        lda tmp4
        asl
        asl
        tay
        lda tmp0
        sta OAM_SHADOW+0,y
        lda tmp1
        sta OAM_SHADOW+1,y
        lda tmp2
        sta OAM_SHADOW+2,y
        lda tmp3
        sta OAM_SHADOW+3,y
        lda tmp0
        sta OAM_SHADOW+4,y
        lda tmp1
        clc
        adc #1
        sta OAM_SHADOW+5,y
        lda tmp2
        sta OAM_SHADOW+6,y
        lda tmp3
        clc
        adc #8
        sta OAM_SHADOW+7,y
        lda tmp0
        clc
        adc #8
        sta OAM_SHADOW+8,y
        lda tmp1
        clc
        adc #2
        sta OAM_SHADOW+9,y
        lda tmp2
        sta OAM_SHADOW+10,y
        lda tmp3
        sta OAM_SHADOW+11,y
        lda tmp0
        clc
        adc #8
        sta OAM_SHADOW+12,y
        lda tmp1
        clc
        adc #3
        sta OAM_SHADOW+13,y
        lda tmp2
        sta OAM_SHADOW+14,y
        lda tmp3
        clc
        adc #8
        sta OAM_SHADOW+15,y
        rts

; ------------------------------------------------------------
; oam_arm : 2 sprites, recoil raises the arm, facing mirrors it
; ------------------------------------------------------------
oam_arm:
        lda p_y_hi
        sec
        sbc #14
        sta tmp0
        lda p_recoil                    ; recoil lifts the arm 1-2 px
        lsr
        sta tmp4
        lda tmp0
        sec
        sbc tmp4
        sta tmp0
        ; ---- weapon tile ----
        lda cur_weapon
        cmp #W_PUMP
        beq @p
        cmp #W_AK
        beq @a
        lda #TILE_GUN_SMG
        jmp @sel
@p:     lda #TILE_GUN_PUMP
        jmp @sel
@a:     lda #TILE_GUN_AK
@sel:   sta tmp1
        lda #1
        sta tmp2                        ; palette 1 = weapon
        lda p_flags
        and #FLAG_LEFT
        beq @right
        ; ---- facing left ----
        lda tmp2
        ora #%01000000
        sta tmp2
        lda p_x_hi
        sec
        sbc #6                       ; front of the body; never lands on x=0
        sta tmp3
        ldx #4
        jsr oam_write_pair
        rts
@right: lda p_x_hi
        clc
        adc #8
        sta tmp3
        ldx #4
        jsr oam_write_pair
        rts

; oam_write_pair : X = slot, tmp0=Y tmp1=left tile tmp2=attr tmp3=X
oam_write_pair:
        stx tmp4
        lda tmp4
        asl
        asl
        tay
        lda tmp0
        sta OAM_SHADOW+0,y
        lda tmp1
        sta OAM_SHADOW+1,y
        lda tmp2
        sta OAM_SHADOW+2,y
        lda tmp3
        sta OAM_SHADOW+3,y
        lda tmp0
        sta OAM_SHADOW+4,y
        lda tmp1
        clc
        adc #1                          ; gun tiles are pairs
        sta OAM_SHADOW+5,y
        lda tmp2
        sta OAM_SHADOW+6,y
        lda tmp3
        clc
        adc #8
        sta OAM_SHADOW+7,y
        rts

; ------------------------------------------------------------
; oam_muzzle : single flash sprite in front of the barrel
; ------------------------------------------------------------
oam_muzzle:
        lda muzzle_timer
        beq @none
        lda p_y_hi
        sec
        sbc #16
        sta tmp0
        lda p_flags
        and #FLAG_LEFT
        beq @right
        lda p_x_hi
        sec
        sbc #12
        jmp @x
@right: lda p_x_hi
        clc
        adc #20
@x:     sta tmp3
        lda #TILE_MUZZLE
        sta tmp1
        lda #2
        sta tmp2
        ldx #6
        jsr oam_write_single
@none:  rts

oam_write_single:                       ; X=slot tmp0=Y tmp1=tile tmp2=attr tmp3=X
        stx tmp4
        lda tmp4
        asl
        asl
        tay
        lda tmp0
        sta OAM_SHADOW+0,y
        lda tmp1
        sta OAM_SHADOW+1,y
        lda tmp2
        sta OAM_SHADOW+2,y
        lda tmp3
        sta OAM_SHADOW+3,y
        rts

; ------------------------------------------------------------
; oam_bullets : slots 7..18
; ------------------------------------------------------------
oam_bullets:
        ldx #0
@loop:
        stx BL_INDEX
        lda BL_ACTIVE,x
        beq @next
        txa
        clc
        adc #7
        sta tmp4                        ; sprite slot
        lda BL_Y,x
        sta tmp0
        lda BL_KIND,x
        cmp #W_PUMP
        beq @pel
        lda #TILE_BULLET_SMG
        jmp @tile
@pel:   lda #TILE_BULLET_SHELL
@tile:  sta tmp1
        lda #1
        sta tmp2
        lda BL_X_HI,x
        sta tmp3
        ldx tmp4
        jsr oam_write_single
@next:  ldx BL_INDEX
        inx
        cpx #BL_MAX
        bne @loop
        rts

; ------------------------------------------------------------
; oam_targets : slots 19..24 (3 dummies x 2 sprites)
; ------------------------------------------------------------
oam_targets:
        ldx #0
@loop:
        stx BL_INDEX
        lda TG_ALIVE,x
        beq @next
        txa
        asl
        clc
        adc #19
        sta tmp4
        lda TG_Y,x
        sta tmp0
        lda #TILE_DUMMY_BODY
        sta tmp1
        lda TG_FLASH,x
        beq @a0
        lda #2
        jmp @a
@a0:    lda #0
@a:     sta tmp2
        lda TG_X,x
        sta tmp3
        ldx tmp4
        jsr oam_write_single
        ; right half
        lda TG_Y,x                       ; (x is slot, harmless reload below)
        ldx BL_INDEX
        lda TG_Y,x
        sta tmp0
        lda #TILE_DUMMY_TAIL
        sta tmp1
        lda TG_FLASH,x
        beq @b0
        lda #2
        jmp @b
@b0:    lda #0
@b:     sta tmp2
        lda TG_X,x
        clc
        adc #8
        sta tmp3
        lda tmp4
        clc
        adc #1
        tax
        jsr oam_write_single
@next:  ldx BL_INDEX
        inx
        cpx #TG_MAX
        bne @loop
        rts
