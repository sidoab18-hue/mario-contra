; ============================================================================
; mario-contra : the extra PRG bank, and the bank switcher
;
; The cartridge's 32 KiB PRG is full: the largest run of fill bytes anywhere in
; it is 13 bytes, and a trampoline needs 5-plus, so there is nowhere in the
; original bank to put a redirector. The weapon system therefore gets its OWN
; 16 KiB bank, and the original 32 KiB stays byte-identical except three
; equal-length hooks and three 3-byte stubs in the verified free runs.
;
; WHY THE MOD BANK IS BANK 0 AND THE CARTRIDGE IS BANK 1
; An emulator maps the LAST 32 KiB of the image at $8000-$FFFF. With three
; 16 KiB banks the power-on mapping is banks 1+2: bank 1 at $8000-$BFFF (where
; the mod bank switcher must live, because the reset vector points into it) and
; bank 2 at $C000-$FFFF (the cartridge's upper half).
;
;   image order    bank   power-on mapping
;   -------------- ------ -----------------
;   bank 0         $00    not mapped at reset
;   bank 1         $01    $8000-$BFFF  <- MC_BankSwitch + the 3 stub bodies
;   bank 2         $02    $C000-$FFFF
;
; The CPU always executes the switcher from $8000-$BFFF, the one window a bank
; switch cannot move under it. From there:
;
;   * cartridge LOWER  ($8000-$BFFF): write 2
;   * cartridge UPPER  ($C000-$FFFF): write 0
;   * mod code + data  ($8000-$FFFF): write 1, but never while running from $C000
;
; so MC_TickBank and MC_OnFireBank both run in the mod bank, at $8000 and above,
; and the upper half of the image is free for the weapon code. Only the two
; entry points live in the switcher window.
;
; WHAT THIS NEEDS FROM THE CARTRIDGE
; The image is no longer mapper 0. A 48 KiB PRG needs a latch, i.e. a real
; discrete-logic board; tools/checks/check_rom.py names the mapper the image
; claims and the README states the requirement, so the build cannot quietly
; ship an image that only works on paper.
; ============================================================================

MC_BANK_REG = $8000          ; write-only bank latch of the 3-bank board

MC_BANK_MOD  = 1             ; mod code + data, at $8000-$FFFF
MC_BANK_LO   = 2             ; cartridge $8000-$BFFF
MC_BANK_HI   = 0             ; cartridge $C000-$FFFF

; addresses in the cartridge, re-derived from the freshly built bank by
; tools/checks/check_syms.py, which fails the build if either moved
MC_ADDR_ProcFireball_Bubble = $b624
MC_ADDR_Start               = $8000

; ---------------------------------------------------------------------------
; MC_TickBank - the per-frame hook target. Runs from $8000 in the MOD bank.
;
; On entry the cartridge bank is mapped. The engine state MC_Tick reads
; (SavedJoypadBits $06FC, the player object, the recoil parameters) lives in RAM,
; so the tick itself runs with the cartridge mapped: no bank switch is needed on
; the common path, and no engine write can land in the wrong bank.
; ---------------------------------------------------------------------------
MC_TickBank:
      jsr MC_Tick                      ; mod code, cartridge fully mapped
      jmp MC_ADDR_ProcFireball_Bubble   ; the routine the hook displaced

; ---------------------------------------------------------------------------
; MC_OnFireBank - the ammo/cooldown gate, called from the engine's fire
; condition. Carry SET = the shot may spawn, CLEAR = refuse it.
;
; It first reproduces the engine test the hook displaced ("was B newly
; pressed?"), because refusing a held-B frame is the engine's decision, not the
; mod's. A is loaded with A_B_Buttons AND B_Button on entry, as the original
; code had it.
; ---------------------------------------------------------------------------
MC_OnFireBank:
      and PreviousA_B_Buttons    ; still held from last frame: not a new press
      bne @held
      jsr MC_OnFireAttempt       ; mod code, cartridge fully mapped
      rts                        ; carry is the engine's, untouched
@held:
      clc
      rts

; ---------------------------------------------------------------------------
; MC_SpeedBank - the spawn-speed hook. Y is the facing index the original table
; would have been indexed with; the routine returns the speed byte in A.
; ---------------------------------------------------------------------------
MC_SpeedBank:
      jsr MC_FireballSpeed
      rts
