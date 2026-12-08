; ============================================================
; mario-contra - practice dummies + bullet/target collision
;   3 x 16x16 dummies placed on the ground line; they flash and
;   are pushed back when hit, so weapon damage differences are
;   visible in the recorded proof video.
; ============================================================

; ------------------------------------------------------------
TG_HP_START = 9
targets_init:
        lda #176
        sta TG_X+0
        lda #204
        sta TG_X+1
        lda #232
        sta TG_X+2
        ldx #0
@loop:
        ; dummy top row = Mario's chest line (p_y 176 + 4) so the bullets and the
        ; dummies share a scanline band without ever stacking two objects
        lda #180
        sta TG_Y,x
        lda #TG_HP_START
        sta TG_HP,x
        lda #0
        sta TG_FLASH,x
        lda #1
        sta TG_ALIVE,x
        inx
        cpx #TG_MAX
        bne @loop
        rts

; ------------------------------------------------------------
; targets_tick : decay flash, collision test against every slot
; ------------------------------------------------------------
targets_tick:
        ldx #0
@flash:
        lda TG_FLASH,x
        beq @next
        dec TG_FLASH,x
@next:  inx
        cpx #TG_MAX
        bne @flash
        ; ---- bullet vs dummy ----
        ldx #0
@bl:
        stx BL_INDEX
        lda BL_ACTIVE,x
        beq @bl_next
        jsr bullet_hit_test
@bl_next:
        ldx BL_INDEX
        inx
        cpx #BL_MAX
        bne @bl
        rts

; ------------------------------------------------------------
; bullet_hit_test : X = bullet slot, tests all live dummies
;   hit -> TG_HP -= damage; flash; kill the bullet; sfx
; ------------------------------------------------------------
bullet_hit_test:
        stx BL_INDEX
        ldy #0
@tg:
        sty TG_INDEX
        lda TG_ALIVE,y
        beq @tg_next
        ; ---- horizontal distance ----
        lda BL_X_HI,x
        sec
        sbc TG_X,y
        bcs @hpos
        eor #$FF
        clc
        adc #1
@hpos:  cmp #20                      ; 16 px body + bullet width
        bcs @tg_next
        ; ---- vertical distance ----
        lda BL_Y,x
        sec
        sbc TG_Y,y
        bcs @vpos
        eor #$FF
        clc
        adc #1
@vpos:  cmp #24                      ; 16 px body + bullet height
        bcs @tg_next
        ; ---- hit confirmed ----
        ldy BL_INDEX
        lda BL_KIND,y
        tay
        lda weapon_table+W_DAMAGE,y
        ldy TG_INDEX
        sta tmp0
        lda TG_HP,y
        sec
        sbc tmp0
        bcs @hp_ok
        lda #0
@hp_ok: sta TG_HP,y
        lda #10
        sta TG_FLASH,y
        inc hits_total
        ldx BL_INDEX
        lda #0
        sta BL_ACTIVE,x
        jsr sfx_hit
        ldx BL_INDEX
        rts
@tg_next:
        iny
        cpy #TG_MAX
        bne @tg
        ldx BL_INDEX
        rts
