# mario-contra-smb

Weapons system patched onto the **original** *Super Mario Bros. (World)* cartridge
ROM, built and proven entirely inside GitHub Actions.

The cartridge is never committed. Every run pulls it from Google Drive, verifies
its md5, builds, gates, emulates and publishes the evidence.

## What the patch changes

The original 32 KiB PRG has **16 free bytes**, which is nothing (see
`FINDINGS.md` at the repo root of the analysis). So the mod does not squeeze into
the old bank and it does not delete original content. Instead:

| | |
|---|---|
| PRG | 32 KiB -> 48 KiB (mapper 0 / NROM limit for this geometry) |
| original bank | kept at `$8000-$FFFF`, byte-identical except **16 bytes** |
| new code | own 16 KiB bank at `$C000-$FFFF`, reached through 3-byte stubs |
| CHR | untouched, byte-identical to the cartridge |
| header | rewritten from the image, asserted by `check_rom.py` |

The 16 changed bytes in the original bank are three same-length hooks plus three
3-byte stubs placed in the cartridge's verified free runs:

| address | what |
|---|---|
| `$AEFF` | `jsr ProcFireball_Bubble` -> `jsr MC_TickStub` (3 bytes for 3) |
| `$B631` | `and PreviousA_B_Buttons / bne` -> `jsr MC_OnFireStub / nop` (4 for 4) |
| `$B6AE` | `lda FireballXSpdData,y` -> `jsr MC_SpeedStub` (3 for 3) |
| `$9BF6` | `MC_TickStub` -> `jsr MC_TickBank` (1 byte run) |
| `$D6D6` | `MC_OnFireStub` -> `jsr MC_OnFireBank` (3 byte run) |
| `$F2CA` | `MC_SpeedStub` -> `jsr MC_SpeedBank` (3 byte run) |

Because every replacement is the same length, **no original address moves**. The
vectors still read `NMI $8082 / RESET $8000 / IRQ $FFF0`.

## What the mod does

* Three weapons: **Pump Shotgun**, **AK-47**, **Metal Slug Dual SMGs**.
* `SELECT` cycles them on the rising edge (latch based, so holding it is one
  switch, and the rest of the pad is untouched).
* Per-weapon ammo counters; a shot is only charged when the engine really spawns
  a projectile, so the counters can never drift from the game's own shot counter.
* Per-weapon cooldown (22 / 6 / 4 frames), recoil window (8 / 3 / 2 frames) and a
  bounded 1-2 px kickback applied to the sprites the engine already assigned to
  Mario, so the sprite budget cannot change.
* Projectiles ride the game's **own fireball code**: the engine decides when a
  slot is free, spawns it, applies gravity, collision and damage. The mod only
  decides *whether* to allow the shot and *how fast* it leaves. Mario's subpixel
  movement, gravity, tile collision and jump arcs are never touched.

State lives in zero page `$47-$50`, which `tools/checks/check_ram.py` proves is
referenced by no instruction and owned by no label in the disassembly.

## Gates that fail the build

| gate | what it proves |
|---|---|
| `check_ram.py` | the mod's 10 RAM bytes are free |
| `build_mod.py --mode original` | the unpatched build equals the cartridge (PRG+CHR) |
| `check_rom.py` | header computed from the image, mapper, vectors, and that the original bank changed only inside the declared hooks |
| `check_chr.py` | CHR identical to the cartridge, 512 tiles, 2bpp intact |
| determinism | two builds produce one sha256 |
| `scripts/check_fps_gate.py` | avg fps, 1% low and worst frame from measured frame times |
| `check_oam.py` | never more than 8 sprites on a scanline |
| `check_hud_pixels.py` | HUD drawn, full 256x240 frames, palette not flat |

## Evidence

Every run publishes `proof-bundle`: one PNG per rendered frame, an MP4 built from
those frames with the audio synthesised from the real APU register trace, the WAV,
`frame_times.json` plus the FPS table, the OAM audit and `proof_report.json`
(weapon switches, shots per weapon, recoil frames, ammo remaining, world/area).
