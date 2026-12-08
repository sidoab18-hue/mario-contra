; ============================================================
; mario-contra - player: SMB-style physics + arms/firing reaction
;   run accel / skid / variable jump / gravity / terminal velocity
;   body is ALWAYS 16x16 (never resized, single hitbox)
;   collision: 2 probe points (left/right foot) against solid tiles
; ============================================================
ACCEL    = 1                  ; px/frame^2 (8.8 fixed, low byte)
MAX_RUN  = 2                  ; px/frame
JUMP_VEL = $FA                ; -6.0 px/frame -> apex ~32 px (4 tiles), ~11 frames up
GRAVITY  = $0090              ; +0.5625 px/frame^2
MAX_FALL = 4
X_MIN    = 8
X_MAX    = 232

player_init:
        lda #60
        sta p_x_hi
        lda #0
        sta p_x_lo
        lda #176
        sta p_y_hi
        lda #0
        sta p_y_lo
        sta p_vx_lo
        sta p_vx_hi
        sta p_vy_lo
        sta p_vy_hi
        sta p_anim
        sta p_anim_frame
        sta p_kick
        lda #FLAG_GROUND
        sta p_flags
        lda #3
        sta p_health
        rts

player_tick:
        jsr player_input
        jsr player_physics
        jsr player_anim
        rts

player_input:
        lda pad_cur
        and #BTN_LEFT
        beq @nl
        jsr accel_left
        jmp @h
@nl:    lda pad_cur
        and #BTN_RIGHT
        beq @nd
        jsr accel_right
        jmp @h
@nd:    jsr apply_friction
@h:     lda pad_new
        and #BTN_A
        beq @nj
        lda p_flags
        and #FLAG_GROUND
        beq @nj
        lda #JUMP_VEL
        sta p_vy_hi
        lda #0
        sta p_vy_lo
        lda p_flags
        and #$FF-FLAG_GROUND
        sta p_flags
        jsr sfx_jump
@nj:    lda pad_cur
        and #BTN_A
        bne @done
        lda p_vy_hi
        cmp #$FC
        bpl @done
        lda #$FC
        sta p_vy_hi
@done:  rts

accel_right:
        lda p_vx_lo
        clc
        adc #ACCEL
        sta p_vx_lo
        lda p_vx_hi
        adc #0
        sta p_vx_hi
        cmp #MAX_RUN
        bcc @ok
        bne @clamp
        lda p_vx_lo
        beq @ok
@clamp: lda #MAX_RUN
        sta p_vx_hi
        lda #0
        sta p_vx_lo
@ok:    lda p_flags
        and #$FF-FLAG_LEFT
        sta p_flags
        rts

accel_left:
        lda p_vx_lo
        sec
        sbc #ACCEL
        sta p_vx_lo
        lda p_vx_hi
        sbc #0
        sta p_vx_hi
        cmp #$FF-MAX_RUN+1
        bcs @ok
        lda #$FF-MAX_RUN+1
        sta p_vx_hi
        lda #0
        sta p_vx_lo
@ok:    lda p_flags
        ora #FLAG_LEFT
        sta p_flags
        rts

apply_friction:
        lda p_vx_hi
        bmi @neg
        bne @pos
        lda p_vx_lo
        beq @done
        cmp #ACCEL
        bcc @zero
        sec
        sbc #ACCEL
        sta p_vx_lo
        rts
@pos:   lda p_vx_lo
        sec
        sbc #ACCEL
        sta p_vx_lo
        bcs @done
        dec p_vx_hi
        lda p_vx_hi
        bpl @done
        jmp @zero
@neg:   lda p_vx_lo
        clc
        adc #ACCEL
        sta p_vx_lo
        bcc @done
        inc p_vx_hi
        bne @done
@zero:  lda #0
        sta p_vx_hi
        sta p_vx_lo
@done:  rts

player_physics:
        ; ---- horizontal ----
        lda p_x_lo
        clc
        adc p_vx_lo
        sta p_x_lo
        lda p_x_hi
        adc p_vx_hi
        sta p_x_hi
        cmp #X_MIN
        bcs @lr
        lda #X_MIN
        sta p_x_hi
        jsr stop_h
@lr:    lda p_x_hi
        cmp #X_MAX
        bcc @rr
        lda #X_MAX
        sta p_x_hi
        jsr stop_h
@rr:
        ; ---- gravity ----
        lda p_vy_lo
        clc
        adc #<GRAVITY
        sta p_vy_lo
        lda p_vy_hi
        adc #>GRAVITY
        sta p_vy_hi
        ; $FE (-2) is "faster than MAX_FALL" only as an UNSIGNED compare, so a
        ; jump used to be clamped to +4 on the very frame it started and Mario
        ; never left the floor. Rising (negative) velocity must skip the clamp.
        bmi @g
        cmp #MAX_FALL
        bcc @g
        lda #MAX_FALL
        sta p_vy_hi
@g:
        ; ---- vertical ----
        lda p_y_lo
        clc
        adc p_vy_lo
        sta p_y_lo
        lda p_y_hi
        adc p_vy_hi
        sta p_y_hi
        ; ---- feet probe: left foot and right foot ----
        lda p_x_hi
        sta tmp1                     ; left probe column
        clc
        adc #15
        sta tmp2                     ; right probe column
        lda p_y_hi
        clc
        adc #16                      ; feet line
        sta tmp0
        jsr solid_at_point           ; A = 1 if solid under left foot
        sta tmp3
        lda tmp0
        sta wrk_lo
        lda tmp2
        sta tmp1
        lda tmp0
        sta wrk_lo
        jsr solid_at_point
        ora tmp3
        beq @airborne
        ; ---- land: snap the FEET line to the top of the solid tile row ----
        ; p_y is the top of the 16 px body, so the body must sit 16 px above
        ; the floor line. (Anding p_y itself pushed Mario one tile down every
        ; frame, which is why he used to sink through the floor.)
        lda tmp0                     ; feet line (p_y + 16, as probed above)
        and #%11111000               ; top of the tile row under the feet
        sec
        sbc #16
        sta p_y_hi
        lda #0
        sta p_y_lo
        sta p_vy_hi
        sta p_vy_lo
        lda p_flags
        ora #FLAG_GROUND
        sta p_flags
        rts
@airborne:
        lda p_flags
        and #$FF-FLAG_GROUND
        sta p_flags
        rts

stop_h: lda #0
        sta p_vx_hi
        sta p_vx_lo
        rts

; ------------------------------------------------------------
; solid_at_point : tmp0 = pixel Y, tmp1 = pixel X -> A = 1/0
; ------------------------------------------------------------
solid_at_point:
        lda tmp0
        lsr
        lsr
        lsr
        sta wrk_hi                   ; tile row
        lda tmp1
        lsr
        lsr
        lsr
        sta wrk_lo                   ; tile column
        lda wrk_hi
        cmp #LEVEL_ROWS
        bcs @sky
        cmp #5                       ; rows 0..4 = HUD, walkable-free zone
        bcc @sky
        ; address = level_nt + page*256 + (row & 7)*32 + column, where
        ; page = row >> 3. A single 8-bit accumulate of row*32 wrapped for
        ; rows >= 8, which is exactly why the floor used to be invisible to
        ; the collision test (an 8-bit bug, not a gameplay bug).
        lda wrk_hi
        and #%00000111               ; row & 7
        asl
        asl
        asl
        asl
        asl                          ; (row & 7) * 32, always <= 224
        sta nt_ptr
        lda wrk_hi
        lsr
        lsr
        lsr                          ; page = row >> 3
        clc
        adc #>level_nt
        sta nt_ptr+1
        ldy wrk_lo                   ; tile column
        lda (nt_ptr),y
        jmp is_solid
@sky:   lda #0
        rts

is_solid:
        cmp #TILE_GROUND_TOP
        beq @yes
        cmp #TILE_GROUND_FILL
        beq @yes
        cmp #TILE_BRICK
        beq @yes
        cmp #TILE_BLOCK_FACE
        beq @yes
        lda #0
        rts
@yes:   lda #1
        rts

player_anim:
        lda p_flags
        and #FLAG_GROUND
        beq @air
        lda p_vx_hi
        bne @mv
        lda p_vx_lo
        beq @still
@mv:    inc p_anim
        lda p_anim
        and #%00001000
        beq @fa
        lda #1
        sta p_anim_frame
        rts
@fa:    lda #0
        sta p_anim_frame
        rts
@still: lda #0
        sta p_anim
        sta p_anim_frame
        rts
@air:   lda #2
        sta p_anim_frame
        rts
