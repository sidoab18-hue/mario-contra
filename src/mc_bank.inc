; ============================================================================
; mario-contra : the extra PRG bank
;
; The original 32 KiB PRG is full (16 free bytes, see FINDINGS.md), so the weapon
; system gets its own 16 KiB PRG bank at $C000-$FFFF. This file is assembled as
; its own unit by tools/ci/build_mod.py and appended after the untouched original
; bank, which is what a 48 KiB image is: header, original bank, extra bank, CHR.
; Every original address therefore keeps its exact value.
;
; BANKING
; The extra chip is selected through $8000 in bit 0 (the standard discrete-logic
; select line on this class of board): write 0 for the original bank, 1 for the
; mod bank. The reset path in the first bank clears the latch before anything
; else runs, so from power-on the CPU sees the original cartridge; the mod bank
; is only mapped for the duration of its own call.
;
; WHY A STUB RATHER THAN PUTTING THE CODE IN THE FIRST BANK
; Anything placed in the original bank either overwrites live bytes or shifts
; addresses. Keeping the new code in its own bank means the untouched 32 KiB can
; be checked byte-for-byte against the cartridge on every build - which
; tools/checks/check_rom.py does.
; ============================================================================

MC_BANK_SELECT = $8000

; absolute addresses in the original bank (from the cartridge's own listing;
; tools/checks/check_syms.py re-derives them from the freshly built bank 0 and
; fails if either moved)
MC_ADDR_ProcFireball_Bubble = $b624
MC_ADDR_Start               = $8000

; ---------------------------------------------------------------------------
; MC_TickBank - lives in the first bank (installed at the per-frame hook) and is
; the only thing that ever touches the bank latch. It maps the mod bank, calls
; MC_Tick, then maps the original bank back and runs the routine the hook
; displaced, so the engine continues exactly where it would have.
; ---------------------------------------------------------------------------
MC_TickBank:
      lda #$01
      sta MC_BANK_SELECT         ; map the mod bank at $C000-$FFFF
      jsr MC_Tick                ; runs from the extra bank
      lda #$00
      sta MC_BANK_SELECT         ; back to the original cartridge bank
      jmp MC_ADDR_ProcFireball_Bubble   ; the routine the hook displaced

; ---------------------------------------------------------------------------
; MC_OnFireBank - the ammo/cooldown gate, called from the engine's own fire
; condition. Carry SET = the shot may spawn, CLEAR = refuse it.
; ---------------------------------------------------------------------------
; The hook replaced the engine's own "was B newly pressed?" test as well, so the
; stub reproduces it first (A already holds A_B_Buttons AND B_Button), then adds
; the mod's ammo/cooldown test. Returning here with the wrong carry would either
; eat the shot or fire without spending ammo.
MC_OnFireBank:
      and PreviousA_B_Buttons    ; held from last frame: not a new press
      bne @denyNoSwitch
      lda #$01
      sta MC_BANK_SELECT         ; map the mod bank
      jsr MC_OnFireAttempt       ; carry = may this shot spawn?
      php                        ; keep the carry across the bank switch
      lda #$00
      sta MC_BANK_SELECT
      plp
      rts
@denyNoSwitch:
      clc
      rts

; ---------------------------------------------------------------------------
; MC_SpeedBank - per-weapon projectile speed, called from the engine's spawn.
; Y is the facing offset the original table would have been indexed with.
; ---------------------------------------------------------------------------
MC_SpeedBank:
      tya
      pha
      lda #$01
      sta MC_BANK_SELECT
      pla
      tay
      jsr MC_FireballSpeed
      sta $05
      lda #$00
      sta MC_BANK_SELECT
      lda $05
      rts

; ---------------------------------------------------------------------------
; MC_ResetBank - installed at the RESET vector. Clears the extra-bank latch and
; jumps to the original cold boot, so power-on behaviour is unchanged.
; ---------------------------------------------------------------------------
MC_ResetBank:
      lda #$00
      sta MC_BANK_SELECT
      jmp MC_ADDR_Start
