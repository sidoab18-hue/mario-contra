# Status: what is proven, and what is not

**Short version: the original cartridge builds byte-identically and every
byte-level gate passes, but the modded image does not boot yet.** The boot gate
added in this pass reports exactly that, and the build fails on it. Nothing here
claims otherwise.

## Proven, on the runner, every run

| claim | how it is proven |
|---|---|
| the disassembly reproduces the cartridge | `--mode original`: PRG and CHR identical to the Drive file (md5 checked). Only 3 header bytes differ, which the disassembly zeroes. |
| CHR is untouched, 2bpp intact | `check_chr.py`: 8192 B, 512 tiles, 507 distinct, byte-identical to the cartridge |
| the mod's RAM is really free | `check_ram.py`: `$47-$50` is referenced by no instruction and owned by no label |
| the original bank only changes where declared | `check_rom.py`: 16 of 32768 bytes differ, all inside the three hooks and three stubs |
| the image header matches its contents | header computed from the image: PRG banks, CHR banks, mapper, mirroring |
| the build is reproducible | two builds, one sha256 |
| the harness can see a real game | **control run**: the UNPATCHED cartridge plays 540 frames under the same Lua harness - engine reaches its level loop, 8 lag frames out of 540, player on screen. So the harness works. |

## Not proven: the modded image boots

The mod build fails the boot gate:

```
boot probe: 540 frames, engine reached 255, lag 540/540, world 256 area 1,
            player X 255, colours 1, mod ticks 0
BOOT FAIL: every one of the 540 frames was a lag frame: the CPU is spinning
```

## Why, measured rather than guessed

Three approaches were tried and each failed for a reason that can be stated
exactly:

1. **Mapper 0, mod bank appended after the cartridge.** Mapper 0 has no bank
   register: an emulator maps the **last** 32 KiB at `$8000-$FFFF`. With 3x16 KiB
   banks the CPU saw banks 1+2, so the cartridge's lower half (and every hook in
   it) was never mapped and the reset vector read the mod bank's `$FF` padding.
   A Py65 CPU test shows the reset vector resolving to `$8000`, i.e. the mod bank.

2. **Mapper 0, mod bank first, cartridge as banks 1+2.** This fixed the power-on
   mapping but there is still no latch, so the mod code could never actually be
   selected: the hooks call stubs that must switch something, and mapper 0 has
   nothing to switch.

3. **MMC1 with the mod bank in the upper slot** (branch `mmc1`). MMC1 really has a
   latch, but it switches in 16 KiB units and its fixed slot is the *upper* one.
   Putting the mod bank at `$C000-$FFFF` makes the entire upper half of the
   cartridge unreachable, and the fireball system the mod hooks into lives there:
   `FireballObjCore` calls `ImposeGravity $BFD7`, `MoveObjectHorizontally $BF0F`,
   `RelativeFireballPosition $F13B`, `GetFireballOffscreenBits $F187`,
   `GetFireballBoundBox $E22D`, `FireballBGCollision $E1C8`,
   `FireballEnemyCollision $D6D9`, `DrawFireball $ECDE` - every one of them above
   `$C000`. Copying them is not a copy of four routines, it is a copy of the
   engine.

## Why the cartridge cannot simply be extended in place

Measured on the shipped image:

* longest run of fill bytes (`$00`/`$FF`) anywhere in the 32 KiB PRG: **13 bytes**
* longest run that nothing in the ROM addresses with an absolute operand:
  **413 bytes**, at `$AA62-$ABFE`, and it is pattern-table data, not space
* an MMC1 redirector needs 8 bytes and rounds up to a **16 KiB** slot - covering
  it would also unmount `$8500`, `$9300`, `$9900`, `$9B00`, `$9D00`, `$9F00`,
  i.e. six live routines including the per-frame engine

So the cartridge is full in the way that matters: there is no redirector-sized
hole anywhere, and the one big unaddressed region is data.

## Options, in order of cost

1. **Remain resident in `$8000-$BFFF`.** MMC1 PRG mode 3 keeps `$C000-$FFFF`
   fixed (the whole engine) and switches only the lower slot. The mod bank holds
   the three hook bodies at the same addresses the cartridge has them
   (`$9BF6`, `$AEFF`, `$B63x`), so it is selected *in place*. Every hook entry has
   to be at least the handful of bytes MMC1's serial register write needs, so the
   free runs that are 1 and 2 bytes long have to be re-chosen; `$F2CA` (6 bytes)
   and `$D6D6` (3 bytes) are the only comfortably sized ones today. This is the
   standard solution and the most likely to work; it needs the loader reworked so
   that each hook site carries its own in-place switch.
2. **Keep the mod in the original bank** and accept a smaller weapon system that
   fits the 16 verified free bytes - realistically the SELECT cycling and the
   ammo counters only, with no per-weapon projectile speed.
3. **Stop treating the cartridge as immutable** for a small, named set of data
   tables (for example expanding one sound-effect table by 24 bytes) and document
   exactly which bytes were traded for space.

Option 1 is the one to take. It is real work - the bank loader, three in-place
switch sequences, and a re-chosen stub placement - and it should not be reported
as done until the boot gate above passes on the runner.
