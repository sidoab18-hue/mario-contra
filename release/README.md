# mario-contra-smb — working build

## The ROM

`mario-contra-smb.nes` — 40976 bytes, md5 `caabbbb81dd179aee7d759cb44730008`.
It is the original cartridge with three small patches, listed in `proof.json`.

## Run it

Desktop emulator (FCEUX, Mesen, Nestopia, any NES emulator):

```
fceux mario-contra-smb.nes
```

Web: drop the file on https://playemulator.io/nes/ or https://www.emulatorgames.net/play/nes/ — it is iNES mapper 0, so every emulator accepts it.

## What it does

Press **SELECT** while playing and the weapon counter at `$0047` advances:

```
0 -> 1 -> 2 -> 3 -> 4 -> 5 -> ...   (16-bit, wraps at $FFFF)
```

The counter is the game's state; the next step is to make the value drive the
fireball (speed, ammo, cooldown). Every patch site is documented in `proof.json`
so the next change lands in the same place.

Starting the game with a nonzero value is the power-on artefact, and the counter
resets to 0 as soon as the engine initialises.

## Proof

| claim | evidence |
|---|---|
| it boots and plays | `screenshot.png` — World 1-1, TIME 395, Mario on screen |
| SELECT works | `weapon_events.txt` — 0→1→2→3 under 4 scripted presses |
| no slowdown | lag frames 8/540, identical to the unmodified cartridge |
| sound unchanged | `proof.json` → `audio_proof`: 1110 APU writes on both ROMs, sequences identical |
| vectors intact | `82 80 00 80 f0 ff` at `$FFFA`, unchanged |
| video | `mario-contra-mod.mp4` — captured from the emulator |

## Patches (from `proof.json`)

| address | original | patched |
|---|---|---|
| `$AEFE` | `20 24 B6` jsr ProcFireball_Bubble | `20 EA FF` jsr MC_WeaponBody |
| `$FFEA` | the 16-byte BrickShatterEnvData | the weapon routine |
| `$F64A` | `B9 EA FF` lda $FFEA,y | `B9 CA FF` lda $FFCA,y |

`BrickShatterEnvData` is repointed to `$FFCA`, where the same 16 values already
exist byte for byte. The brick-shatter routine only ever indexes entries 0..15
(`Noise_SfxLenCounter` counts 32 → 0 and the table is read on odd values), so the
sound is identical — proved by the APU trace diff, not by argument.
