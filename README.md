# mario-contra — NES 6502 core (3-weapon system)

Original NES ROM source (asm6f, mapper 0 / NROM-128) implementing an
SMB-style 16x16 Mario with a three-weapon loadout, ammo HUD, recoil and
APU sound effects. Everything is **unpacked, modular and packaging-ready**:
every asset, table and tool below is a separate file that any OS/toolchain
can consume.

| item | value |
|---|---|
| PRG | NROM-256, exactly **32768 bytes**: bank 0 `$8000-$BFFF` reserved, bank 1 `$C000-$FFFF` the game (vectors at `$FFFA`) |
| CHR | **8192 bytes** = 2 × 4096 B tables, 8x8 **2bpp** tiles |
| ROM file | 16 + 32768 + 8192 = **40976 bytes** (`build/mario-contra.nes`), the same geometry as the reference ROM |
| assemble | `asm6f -f -l main.asm build/mario-contra.nes build/labels.txt` |

## Repository layout (each unit is independent)

```
assets/tiles/bg.txt          background pixel art (text, 2bpp source of truth)
assets/tiles/spr.txt         sprite art: mario, guns, bullets, digits, HUD
assets/tiles/spr_extra.txt   mirrored variants + dummy art
assets/levels/stage1.map     32x30 nametable map (one char per 8x8 tile)
tools/chr/chrbuild.py        text art -> CHR 2bpp + asm ids + atlas PNG
tools/level/levelbuild.py    map -> nametable + attributes + asm include
tools/emu/memmap_lua.py      memmap.inc -> Lua table for the emulator harness
tools/emu/run_proof.lua      deterministic emulator session (frames/audit/APU)
tools/emu/apu_wav.py         real APU register trace -> WAV
tools/checks/*.py            ROM contract, CHR, data and audit gates
src/*.asm                    engine modules (weapons, player, ppu, hud, audio…)
src/gen/*.inc                generated constants (do not edit)
.github/workflows/           build.yml, proof.yml, release.yml, reference-pull
```

## Weapons (data driven, `src/weapon_table.inc`)

| weapon | rhythm | pellets | damage | range (frames) | feel |
|---|---|---|---|---|---|
| Pump Shotgun | 26 f | 5 | 3 | 40 | wide fan, heavy, cooldown + recoil |
| AK-47 | 20 f | 1 | 2 | 90 | straight, long, steady |
| Dual SMG | 8 f | 1 | 1 | 70 | very fast small rounds |

`SELECT` cycles PUMP → AK → SMG → PUMP with a latch (one switch per press),
reset trigger on switch, HUD refresh and an APU blip.

## Build & verify (all inside GitHub Actions)

```
build.yml     assets → asm6f → ROM contract (size/mapper/vectors) → address stability gate
proof.yml     emulator session → PNG frames → MP4/GIF + APU WAV + audit report
release.yml   tags v* → publishes the ROM + proof bundle as a GitHub Release
```

The reference ROM (`Super Mario Bros. (World).nes`) is pulled **inside the
workflow only** by `tools/ci/pull_reference.py` using repository secrets
(`GDRIVE_ACCESS_TOKEN` / `GDRIVE_API_KEY`); no token or file is committed.
