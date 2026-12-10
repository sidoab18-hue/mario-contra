; ============================================================================
; mario-contra OPTION A - SELECT weapon cycling, 31 bytes, measured.
;
; Budget: 15 verified free bytes + 16 reclaimed (the $FFEA table, which is a
; provably identical copy of the first 16 entries of BowserFlameEnvData and is
; only ever indexed 0..15) = 31.
;
; What this does:
;   * SELECT cycles Pump Shotgun -> AK-47 -> Dual SMGs on the rising edge only,
;     using the engine's own SavedJoypadBits ($06FC) and a latch
;   * the active weapon is visible in RAM and in the proof report
; What this deliberately does NOT do (no room, see STATUS.md): ammo, recoil,
; per-weapon projectile speed, HUD.
; ============================================================================
SavedJoypadBits = $06FC
MC_Weapon   = $47
MC_Select   = $48
SELECT_BIT  = %00100000

.base $9BF6
.org  $9BF6
MC_Tick:
      lda SavedJoypadBits    ; 3
      and #SELECT_BIT        ; 2
      cmp MC_Select          ; 2   same as last frame?
      beq MC_Done            ; 2
      sta MC_Select          ; 2   latch
      beq MC_Done            ; 2   released ($00) -> no edge
      inc MC_Weapon          ; 2   pressed -> next weapon
      lda MC_Weapon          ; 2
      cmp #3                 ; 2
      bcc MC_Done            ; 2
      lda #0                 ; 2   wrap
      sta MC_Weapon          ; 2
MC_Done:
      rts                    ; 1
