; ============================================================
; mario-contra - weapon engine (data driven, 3 weapons)
;   0 PUMP SHOTGUN : 5-pellet fan, short range, slow, high damage
;   1 AK-47        : fast straight round, long range
;   2 DUAL SMG     : very rapid small rounds (Metal Slug feel)
; See src/weapon_table.inc for the tuning table.
; ============================================================
W_COOLDOWN = 0
W_TTL      = 1
W_SPEED    = 2
W_PELLETS  = 3
W_DAMAGE   = 4
W_SPREAD   = 5
W_KICK     = 6
W_SPRITE   = 7
W_SLOTS    = 4                  ; bullet slots reserved per weapon

W_PUMP = 0
W_AK   = 1
W_SMG  = 2
W_COUNT= 3
W_SIZE = 8

; ------------------------------------------------------------
; weapon_init
; ------------------------------------------------------------
weapon_init:
        lda #W_PUMP
        sta cur_weapon
        lda #0
        sta wpn_timer
        sta muzzle_timer
        sta p_recoil
        sta p_kick
        sta select_latch
        jsr weapon_set_ammo          ; fills every magazine + marks the HUD dirty
        rts

; ------------------------------------------------------------
; weapon_set_ammo : reload every weapon to its starting magazine
; ------------------------------------------------------------
weapon_set_ammo:
        ldx #0
@fill:  lda ammo_start,x
        sta wpn_ammo_pump,x
        inx
        cpx #W_COUNT
        bne @fill
        jsr hud_restart
        rts

; ------------------------------------------------------------
; weapon_select : SELECT edge -> next weapon (1 press = 1 switch)
; ------------------------------------------------------------
weapon_select:
        lda pad_new
        and #BTN_SELECT
        beq @released
        lda select_latch
        bne @done                    ; same press already handled
        lda #1
        sta select_latch
        inc cur_weapon
        lda cur_weapon
        cmp #W_COUNT
        bcc @cycled
        lda #0
        sta cur_weapon
@cycled:
        lda #0
        sta wpn_timer                ; switching never queues a shot
        sta p_anim_frame
        sta muzzle_timer
        jsr hud_restart
        jsr sfx_switch
@done:  rts
@released:
        lda select_latch
        beq @done
        lda pad_cur
        and #BTN_SELECT
        bne @done
        lda #0
        sta select_latch             ; released -> next press is a new switch
        rts

; ------------------------------------------------------------
; weapon_tick : cooldown, muzzle, trigger
; ------------------------------------------------------------
weapon_tick:
        lda wpn_timer
        beq @t0
        dec wpn_timer
@t0:    lda muzzle_timer
        beq @t1
        dec muzzle_timer
@t1:    lda p_recoil
        beq @t2
        dec p_recoil
@t2:    lda p_shoot_cd
        beq @t3
        dec p_shoot_cd
@t3:    lda wpn_timer
        bne @done
        lda pad_cur
        and #BTN_B
        beq @done
        jsr ammo_ptr
        lda $00,x
        beq @dry
        dec $00,x
        jsr hud_restart             ; ammo digits are part of the weapon line
        jsr fire_weapon
        rts
@dry:   inc dry_clicks
        jsr sfx_dry
        lda #20
        sta wpn_timer
@done:  rts

; ------------------------------------------------------------
; ammo_ptr -> X = zp address of active weapon's ammo byte
; ------------------------------------------------------------
ammo_ptr:
        lda cur_weapon
        cmp #W_PUMP
        beq @p
        cmp #W_AK
        beq @a
        ldx #wpn_ammo_smg
        rts
@p:     ldx #wpn_ammo_pump
        rts
@a:     ldx #wpn_ammo_ak
        rts

; ------------------------------------------------------------
; fire_weapon
; ------------------------------------------------------------
fire_weapon:
        lda cur_weapon
        sta tmp3
        asl a
        asl a
        asl a                        ; cur_weapon * 8
        sta tmp2                     ; row offset
        ldy tmp2
        lda weapon_table+W_COOLDOWN,y
        sta wpn_timer
        lda weapon_table+W_PELLETS,y
        sta tmp0                     ; pellets to spawn
        lda #0
        sta tmp1                     ; pellet index
@spawn:
        jsr bullet_spawn
        inc tmp1
        dec tmp0
        bne @spawn
        ; ---- recoil: reaction only, physics untouched ----
        ldy tmp2
        lda weapon_table+W_KICK,y
        sta p_recoil
        sta p_kick
        lda #5
        sta muzzle_timer
        inc shots_total
        lda tmp3
        cmp #W_PUMP
        beq @s_pump
        cmp #W_AK
        beq @s_ak
        jmp sfx_smg
@s_pump:
        jmp sfx_pump
@s_ak:  jmp sfx_ak

; ------------------------------------------------------------
; bullet_spawn  (tmp0 pellets left, tmp1 pellet idx, tmp2 row offset)
; ------------------------------------------------------------
bullet_spawn:
        ldx #0
@find:
        lda BL_ACTIVE,x
        beq @slot
        inx
        cpx #BL_MAX
        bne @find
        rts                          ; full: drop the pellet, never crash
@slot:
        stx tmp2
        ldx tmp2
        ; ---- X : 12 px in front of the body, 8.8 fixed ----
        lda p_x_lo
        sta BL_X_LO,x
        lda p_x_hi
        clc
        adc #12
        sta BL_X_HI,x
        lda p_flags
        and #FLAG_LEFT
        beq @facing_ok
        lda BL_X_LO,x
        sec
        sbc #0
        sta BL_X_LO,x
        lda BL_X_HI,x
        sbc #28
        sta BL_X_HI,x
@facing_ok:
        ; ---- Y : 18 px above the feet, pellet fan applied ----
        lda p_y_hi
        clc
        adc #2
        sta BL_Y,x
        ldy tmp1                     ; pellet index
        beq @spread_done
        ldy cur_weapon
        lda weapon_table+W_SPREAD,y  ; 2 px per pellet (pump only)
        beq @spread_done
        sta tmp3
@spread_loop:
        lda BL_Y,x
        clc
        adc #2
        sta BL_Y,x
        dec tmp3
        bne @spread_loop
@spread_done:
        ; ---- speed / direction : the row index is the WEAPON, not the slot ----
        ldy cur_weapon
        lda weapon_table+W_SPEED,y
        sta BL_VX,x
        lda #0
        sta BL_DIR,x
        lda p_flags
        and #FLAG_LEFT
        beq @dir_ok
        lda #1
        sta BL_DIR,x
@dir_ok:
        ldy cur_weapon
        lda weapon_table+W_TTL,y
        sta BL_TTL,x
        lda cur_weapon
        sta BL_KIND,x
        lda #1
        sta BL_ACTIVE,x
        rts

; ------------------------------------------------------------
; bullet_clear_all
; ------------------------------------------------------------
bullet_clear_all:
        ldx #0
        lda #0
@c:     sta BL_ACTIVE,x
        inx
        cpx #BL_MAX
        bne @c
        rts

; ------------------------------------------------------------
; bullets_tick : move, expire, kill off-screen
; ------------------------------------------------------------
bullets_tick:
        ldx #0
@loop:
        stx BL_INDEX
        lda BL_ACTIVE,x
        beq @next
        ldy BL_DIR,x
        lda BL_VX,x
        cpy #0
        beq @pos
        eor #$FF
        clc
        adc #1
@pos:   clc
        adc BL_X_LO,x
        sta BL_X_LO,x
        lda BL_X_HI,x
        adc #0
        sta BL_X_HI,x
        bcs @kill
        cmp #6
        bcc @kill
        dec BL_TTL,x
        bne @next
@kill:  lda #0
        sta BL_ACTIVE,x
@next:
        ldx BL_INDEX
        inx
        cpx #BL_MAX
        bne @loop
        rts
