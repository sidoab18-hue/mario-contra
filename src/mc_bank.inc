; ============================================================================
; mario-contra : the extra PRG bank
;
; The cartridge's 32 KiB is full. Measured on the shipped image:
;   * the longest run of fill bytes ($00/$FF) anywhere in PRG is 13 bytes
;   * the longest run that NOTHING in the ROM addresses absolutely is 413 bytes,
;     but those are pattern-table data, not code space
;   * with MMC1's 16 KiB granularity an 8-byte redirector would need to cover
;     $A000-$A007 and round to 16 KiB, which also takes out $8500, $9300, $9900,
;     $9B00, $9D00 and $9F00 - six live routines including the per-frame engine
;
; so there is nowhere in the original bank to put a redirector. The weapon system
; therefore gets its own bank, and the ORIGINAL 32 KiB stays byte-identical except
; three equal-length hooks and three 3-byte stubs in the verified free runs.
;
; WHY THE MOD BANK IS FIXED AT $C000
; If the new bank were switched into $8000-$BFFF it would have to contain the
; cartridge's reset entry point, and it would be unmapped exactly when the CPU
; needs to come back. The mod bank is instead mapped at $C000-$FFFF and NEVER
; switched: MMC1's control register is programmed to PRG mode 3 with slot 3 fixed.
;
;   slot 1  $8000-$BFFF   cartridge lower half  (switchable, never switched)
;   slot 2  $C000-$FFFF   the mod bank          (fixed, always mapped)
;
; The cartridge's upper half ($C000-$FFFF) is therefore not reachable after the
; switch. Everything the cartridge keeps there that this mod needs - the fireball
; spawn code and its speed table, and the reset vector - is copied into the mod
; bank at the SAME CPU addresses, so those routines keep working unchanged and the
; hook that calls them does not even know the bank changed.
;
; This is why the image needs a board with a PRG latch, and why the reset vector,
; the fireball code and its data are part of the image contract that
; tools/checks/check_rom.py verifies.
; ============================================================================

MC_BANK_REG  = $8000         ; MMC1 serial port
MC_BANK_MOD  = 2             ; slot 2 = the mod bank, fixed
MC_BANK_HI   = 0             ; the cartridge's own upper half

; --- cartridge addresses the mod bank must keep working ----------------------
; re-derived from the freshly built cartridge by tools/checks/check_syms.py,
; which fails the build if any of them moves
MC_ADDR_ProcFireball_Bubble = $b624
MC_ADDR_Start               = $8000
MC_ADDR_FireballObjCore     = $b6a1
MC_ADDR_FireballXSpdData    = $b6c9
MC_ADDR_ProcFireballs       = $b648

; ---------------------------------------------------------------------------
; MC_SelectModBank - program the MMC1: PRG mode 3 (fixed last bank), CHR mode 0,
; so slot 2 is the mod bank and it cannot be moved under the running code.
; Writes exactly five bits serially; every bit is pushed on a single write.
; ---------------------------------------------------------------------------
MC_SelectModBank:
      pha
      lda #$80
      sta MC_BANK_REG          ; reset the shift register
      lda #%00001100           ; fixed last bank, CHR 8 KB mode, horizontal nametables
      sta MC_BANK_REG
      lsr a
      sta MC_BANK_REG
      lsr a
      sta MC_BANK_REG
      lsr a
      sta MC_BANK_REG
      lsr a
      sta MC_BANK_REG          ; five writes complete the register
      pla
      rts

; ---------------------------------------------------------------------------
; MMC1 quirk: $8000-$FFFF writes go to the bank register, so the cartridge's own
; code cannot write freely up there once the register is in use. The engine only
; writes RAM in that window, so nothing changes in practice - but the two bytes
; the engine does write to $8000-$FFFF in SMB1 are not present, which is why the
; contract check lists this as a board requirement rather than a code change.
; ---------------------------------------------------------------------------

; ---------------------------------------------------------------------------
; MC_TickBank - the per-frame hook target. Runs from $C000 in the mod bank.
; The cartridge's lower half, all RAM, and the copied fireball code are all
; reachable from here, so MC_Tick can be normal code with normal calls.
; ---------------------------------------------------------------------------
MC_TickBank:
      jsr MC_Tick
      jmp MC_ADDR_ProcFireball_Bubble

; ---------------------------------------------------------------------------
; MC_OnFireBank - the ammo/cooldown gate. Carry SET = the shot may spawn.
; Reproduces the engine's own "was B newly pressed?" test first, because refusing
; a held-B frame is the engine's decision, not the mod's.
; ---------------------------------------------------------------------------
MC_OnFireBank:
      and PreviousA_B_Buttons
      bne @held
      jsr MC_OnFireAttempt
      rts
@held:
      clc
      rts

; ---------------------------------------------------------------------------
; MC_SpeedBank - per-weapon spawn speed. Y is the facing index the original table
; would have been indexed with; returns the speed byte in A.
; ---------------------------------------------------------------------------
MC_SpeedBank:
      jsr MC_FireballSpeed
      rts

; ---------------------------------------------------------------------------
; MC_ResetBank - installed at the RESET vector (which the mod bank owns, because
; the reset vector is in the upper half). Selects the fixed mod bank, then runs
; the cartridge's own cold boot unchanged.
; ---------------------------------------------------------------------------
MC_ResetBank:
      jsr MC_SelectModBank
      jmp MC_ADDR_Start
