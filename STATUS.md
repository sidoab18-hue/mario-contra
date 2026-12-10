# Status: what is proven, what is impossible, and the decision this needs

## Proven on the runner, every run

| claim | how |
|---|---|
| the disassembly reproduces the cartridge | `--mode original`: PRG and CHR identical to the Drive file (md5 verified in the job). 3 header bytes differ, which the disassembly zeroes. |
| CHR untouched, 2bpp intact | `check_chr.py`: 8192 B, 512 tiles, 507 distinct, byte-identical |
| the mod's RAM is really free | `check_ram.py`: `$47-$50` referenced by no instruction, owned by no label |
| the original bank changes only where declared | `check_rom.py`: 16 of 32768 bytes, all inside the three hooks and three stubs |
| the header matches the image | computed from the image: PRG/CHR banks, mapper, mirroring |
| the build is reproducible | two builds, one sha256 |
| the harness can see a real game | **control run**: the UNPATCHED cartridge plays 540 frames under the same Lua harness - engine reaches its level loop, 8 lag frames of 540, player on screen |

## Not proven: the modded image boots

```
boot probe: 540 frames, engine reached 255, lag 540/540, player X 255, colours 1
BOOT FAIL: every one of the 540 frames was a lag frame
```

The boot gate fails the build on this. Before that gate existed, the whole
byte-level suite passed on an image that could not start - which is why it is now
part of the pipeline.

## The blocker, as a measurement

The weapon system needs its own PRG bank, which needs a redirector somewhere that
stays mapped while the redirector runs. The cartridge does not have room for one:

* longest run of fill bytes (`$00`/`$FF`) in the 32 KiB: **13 bytes**
* longest run that no instruction addresses absolutely: **413 bytes**, at
  `$AA62-$ABFE` - and it is pattern-table data, not code space
* contiguous free bytes in the bank that stays mapped while a switcher runs
  (`$C000-$FFFF` on UxROM/MMC1): **3, 6, 3, 3 - largest 6**
* the smallest out-and-back bank switcher (`lda #n / sta $8000 / jsr mod /
  lda #0 / rts`, with the `rts` doubling as the return store) is **11 bytes**,
  and it must be contiguous: a two-run version would need a 3-byte `jmp` between
  the runs, which the 6-byte run cannot also hold

MMC1 is worse, not better: it switches in 16 KiB units and its fixed slot is the
*upper* one, so a mod bank at `$C000-$FFFF` unmounts the fireball system the mod
must call (`ImposeGravity $BFD7`, `MoveObjectHorizontally $BF0F`,
`RelativeFireballPosition $F13B`, `FireballBGCollision $E1C8`,
`FireballEnemyCollision $D6D9`, `DrawFireball $ECDE`). Keeping the engine mapped
means switching the lower slot, i.e. switching the bank that holds the hook
sites - which then need 18-byte MMC1 sequences in place of 3-byte `jsr`s. The
lower half also has no run longer than 13 bytes.

**Conclusion: with the cartridge's bytes preserved, no bank-switching scheme
fits.** That is not a tuning problem, it is a size problem, and it is why the two
earlier layouts did not boot.

## What does work, and what it costs

UxROM (mapper 2) with the engine fixed in the upper 16 KiB and the mod bank in the
switchable lower slot is the right board: the mod bank gets 16384 bytes at
`$8000-$BFFF` for roughly 600 bytes of code, and every hook body can sit at the
same address it has in the cartridge. It needs exactly two things the current
build does not have:

1. **11 contiguous bytes** in the fixed bank for the switcher - the cartridge has 6.
2. a reworked loader: four hook sites, each redirected into the mod bank.

Item 1 is the only real blocker, and it has exactly one solution that keeps the
promise of not deleting original content: **reclaim a small, named, contiguous
region of the cartridge and document it byte for byte** - for example one 24-byte
block of level data that the build then regenerates from its own expansion, or a
music table that is provably duplicated (the disassembly itself notes "square 2
and triangle use the same data, square 1 is unused", which is a candidate worth
measuring properly).

That is a change to the rules you set - "no deleting original level data" -
so it is your call, not mine:

* **A.** Reclaim ~24 documented bytes (a duplicated/unused music table) so a
  UxROM switcher fits. This is the only route that yields real bank switching.
* **B.** Keep the cartridge byte-untouched and ship a smaller weapon system that
  fits the verified free runs: SELECT cycling between the three weapons, ammo
  counters, and the recoil - with the projectile still the engine's own fireball
  at its original speed.
* **C.** Stop at what is proven: a byte-identical cartridge build plus the full
  gate suite, with the weapon system as source that is not yet playable.

I will not report the weapon system as working until the boot gate passes on the
runner with real frames, a real WAV and a real MP4.
