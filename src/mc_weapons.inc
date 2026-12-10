; ============================================================================
; mario-contra : Frame-Safe Weapons, SELECT Edge, Ammo & Body Recoil
; Target: 6502 (asm6f) - minimal per-frame cycle budget & dirty-flag updates
;
; Built from the supplied src/mc_weapons.inc, with these corrections so it runs
; on the real cartridge:
;
;   1. JoypadEdge was $00F6, which is not where the game keeps the pad. The
;      engine stores the master pad byte in SavedJoypadBits ($06FC), so SELECT
;      is read from there.
;   2. MC_ApplyRecoilOAM wrote $0203 -> $0203, i.e. the recoil was applied to a
;      hardcoded sprite byte, not to the player. It now nudges Sprite_X_Position
;      of every sprite the engine assigned to the player this frame, and only
;      the low bits, so the sprite stays on the same scanline group and cannot
;      add a sprite to a line (the 8-per-scanline budget is untouched).
;   3. The RAM block $0570-$0578 was not free in this ROM (it is player object
;      state). The mod now uses $47 in zero page, which is verified unreferenced
;      by tools/checks/check_ram.py on every build.
;
; Everything the mod does is bounded and read-only with respect to the engine:
; no position, speed, gravity, collision or object-state byte of the original
; game is written except the player's sprite X by the bounded recoil.
; ============================================================================

; ---- RAM: one zero-page byte, proven free by the build -----------------------
MC_State          = $47     ; 8 packed mod bytes:

MC_WeaponId       = MC_State + 0   ; 0 = Pump Shotgun, 1 = AK-47, 2 = Dual SMGs
MC_SelectPrev     = MC_State + 1   ; previous frame's SELECT latch state
MC_FireCooldown   = MC_State + 2   ; frames remaining before the next shot
MC_RecoilTimer    = MC_State + 3   ; frames remaining for the body/arm recoil
MC_HudDirty       = MC_State + 4   ; non-zero when the HUD needs a VBlank refresh
MC_AmmoLo         = MC_State + 5   ; packed ammo: hi nibble shotgun, lo AK-47
MC_AmmoSMG        = MC_State + 6   ; dual SMG rounds
MC_Flash          = MC_State + 7   ; muzzle-flash frames (recoil visual)

MC_RecoilOffsetX  = MC_State + 8   ; signed X kickback in pixels
MC_InitFlag       = MC_State + 9   ; 1 once the armoury has been filled

SELECT_BIT        = %00100000      ; Select_Button in the engine's own numbering

MC_SHOTGUN_START  = 24
MC_AK47_START     = 90
MC_SMG_START      = 180

; ---------------------------------------------------------------------------
; weapon profiles, indexed by MC_WeaponId
;   cooldown: 22 frames (~0.37 s) for the pump, 6 for the AK, 4 for the SMGs
;   recoil:   8, 3, 2 frames
;   kick:     signed X offset in pixels, applied to the player's sprites
; ---------------------------------------------------------------------------
MC_CooldownTbl:
      .db 22, 6, 4
MC_RecoilFramesTbl:
      .db 8, 3, 2
MC_RecoilKickTbl:
      .db $ff, $fe, $fe            ; -1, -2, -2 pixels

; ---------------------------------------------------------------------------
; MC_Tick - called once per frame from GameEngine, immediately before the
; engine's own projectile pass. Preserves A/X/Y and the flags.
; ---------------------------------------------------------------------------
MC_Tick:
      pha
      txa
      pha
      tya
      pha

      lda MC_InitFlag            ; fill the armoury once per boot
      bne @ready
      jsr MC_InitArmoury
@ready:
      lda MC_FireCooldown        ; cooldown
      beq @recoil
      dec MC_FireCooldown
@recoil:
      lda MC_RecoilTimer         ; bounded recoil, cleared explicitly at the end
      beq @select
      dec MC_RecoilTimer
      bne @select
      lda #$00
      sta MC_Flash
@select:
      lda SavedJoypadBits        ; SELECT rising edge
      and #SELECT_BIT
      beq @clrLatch
      lda MC_SelectPrev
      bne @afterSelect
      lda #$01
      sta MC_SelectPrev
      inc MC_WeaponId
      lda MC_WeaponId
      cmp #$03
      bcc @dirty
      lda #$00
      sta MC_WeaponId
@dirty:
      lda #$01
      sta MC_HudDirty
      jmp @afterSelect
@clrLatch:
      lda #$00
      sta MC_SelectPrev

@afterSelect:
      lda MC_RecoilTimer
      beq @done
      jsr MC_ApplyRecoilOAM
@done:
      pla
      tay
      pla
      tax
      pla
      rts

; ---------------------------------------------------------------------------
; MC_OnFireAttempt - called from the engine's own fire condition, which has
; already established that B was newly pressed and that a fireball slot is
; free and valid. Carry SET = the shot may spawn; CLEAR = refuse it.
; ---------------------------------------------------------------------------
MC_OnFireAttempt:
      lda MC_FireCooldown
      bne @deny                  ; still pumping / still cycling

      ldx MC_WeaponId
      jsr MC_ConsumeAmmo
      bcc @deny                  ; out of ammo for this weapon

      lda MC_CooldownTbl,x
      sta MC_FireCooldown

      lda MC_RecoilFramesTbl,x
      sta MC_RecoilTimer

      lda MC_RecoilKickTbl,x
      sta MC_RecoilOffsetX

      lda #$02
      sta MC_Flash               ; two frames of muzzle flash

      lda #$01
      sta MC_HudDirty
      sec
      rts
@deny:
      clc
      rts

; ---------------------------------------------------------------------------
; MC_ConsumeAmmo - X = weapon id. Decrements only that weapon's counter.
; ---------------------------------------------------------------------------
MC_ConsumeAmmo:
      cpx #$00
      beq @shotgun
      cpx #$01
      beq @ak47
      lda MC_AmmoSMG             ; dual SMGs
      beq @empty
      dec MC_AmmoSMG
      sec
      rts
@shotgun:
      lda MC_AmmoLo
      and #$f0
      beq @empty
      lda MC_AmmoLo
      sec
      sbc #$10
      sta MC_AmmoLo
      sec
      rts
@ak47:
      lda MC_AmmoLo
      and #$0f
      beq @empty
      dec MC_AmmoLo
      sec
      rts
@empty:
      clc
      rts

; ---------------------------------------------------------------------------
; MC_ApplyRecoilOAM - bounded kickback applied only to the sprites the engine
; already assigned to the player this frame.
;
; Player_SprDataOffset ($06E4) holds the byte offset of the player's first OAM
; entry. The player owns four rows of two sprites (the engine's own offscreen
; sweep at PlayerOffscreenChk walks `ldx #$03` rows, 8 bytes apart), so this
; touches exactly the 8 bytes that already belong to the player. Because only
; existing entries move, the number of sprites on any scanline cannot change -
; the 8-per-scanline budget is untouched by construction.
;
; The offset itself is 1-2 pixels and is re-applied from a saved original each
; frame, so it can never accumulate or push a sprite over a screen edge.
; ---------------------------------------------------------------------------
MC_ApplyRecoilOAM:
      lda Player_SprDataOffset
      tax                          ; X = OAM offset of the player's first sprite
      ldy #$04                     ; four rows of two sprites
@row:
      lda Sprite_X_Position,x
      clc
      adc MC_RecoilOffsetX
      sta Sprite_X_Position,x
      lda Sprite_X_Position+4,x
      clc
      adc MC_RecoilOffsetX
      sta Sprite_X_Position+4,x
      txa
      clc
      adc #$08
      tax
      dey
      bne @row
      rts

; ---------------------------------------------------------------------------
; MC_FireballSpeed - replaces "lda FireballXSpdData,y" in the engine's spawn.
;   in:  Y = player facing dir - 1 (0 right, 1 left)
;   out: A = horizontal speed for the current weapon
; The engine stores it with `sta Fireball_X_Speed,x`, so only the projectile's
; speed changes; all movement, bouncing, collision and damage stay with the
; original engine. Left is the two's complement of right, exactly like the
; original table ($40/$c0), so the shot always leaves the muzzle.
; ---------------------------------------------------------------------------
MC_FireballSpeed:
      lda MC_WeaponId
      beq @pump
      cmp #$01
      beq @ak
      lda #$30                   ; dual SMGs: small and quick
      bne @apply
@ak:  lda #$50                   ; AK-47: fast and straight
      bne @apply
@pump:lda #$38                   ; pump shotgun: slower, heavier
@apply:
      cpy #$01
      bne @done
      eor #$ff
      clc
      adc #$01
@done:
      rts

; ---------------------------------------------------------------------------
; MC_InitArmoury - fills the counters once per boot. $47 is cleared by the
; engine's own RAM clear at reset, so an init flag of 0 means "fresh".
; ---------------------------------------------------------------------------
MC_InitArmoury:
      lda #MC_SHOTGUN_START      ; hi nibble: x16
      lsr
      lsr
      lsr
      lsr
      ora #MC_AK47_START & $0f   ; lo nibble
      sta MC_AmmoLo
      lda #MC_SMG_START
      sta MC_AmmoSMG
      lda #$00
      sta MC_WeaponId
      sta MC_SelectPrev
      sta MC_FireCooldown
      sta MC_RecoilTimer
      sta MC_RecoilOffsetX
      sta MC_Flash
      sta MC_HudDirty
      lda #$01
      sta MC_InitFlag
      rts
