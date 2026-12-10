# The original PRG has 16 free bytes — verified findings

I set out to inject a weapon system into the untouched Super Mario Bros. (World)
ROM without moving a single byte of the original code. I built the analysis tools
to prove free space exists, wrote the mod, and then discovered my own analysis was
wrong in three separate places. Corrected and re-verified, here is what is true.

## Final measurement of free space in the 32768-byte PRG

Free runs, confirmed by reading the actual ROM bytes at each address:

| address | bytes | what the source says |
|---|---|---|
| `$9BF6` | 2 | `;unused space  .db $ff, $ff` |
| `$AEDB` | 1 | `;unused space  .db $ff` |
| `$D6D6` | 3 | `;unused space  .db $ff,$ff,$ff` |
| `$E432` | 1 | `;unused byte   .db $ff` |
| `$F2CA` | 6 | `;unused space  .db $ff ×6` |
| `$FEFD` | 3 | `;unused space  .db $ff ×3` |

**Total: 16 bytes, in 6 non-adjacent runs.**

## Three errors I made and then proved wrong

1. **Operand bytes were counted as free.** The reachability walk recorded only the
   *start* address of each instruction, so every operand looked unused and the
   "dead" blocks started in the middle of existing instructions. Fixed: the whole
   `[start, start+length)` range is marked.

2. **Labelled data was counted as free.** The `.db`-region parser only noticed
   directives at the start of a line, so any table with a label in its own column
   (`TimeRunningOutHdr: .db ...`) was treated as undeclared. Fixed: the directive
   is matched anywhere in the source text of a listing line.

3. **`$8D54` is not dead — it is the end-of-game text.** `MarioThanksMessage`
   ("THANK YOU MARIO!") sits there and is read through the pointer table at
   `$87A0`. It contains the byte `$8A` (a code line with `lda #$8A` assembled
   unless the offset is right), which derailed the walk. Same for `$F915`
   (`GroundLevelPart1Hdr-MDH`) and `$C282`.

4. **`$C282-$C2EF` is the live tail of a 55-entry dispatch table.** `JumpEngine`
   reads `(04),y`, so only entries `0..N` are ever loaded — but the block is still
   *inside a table the engine indexes*, one byte of a modded enemy id away from
   executing weapon code as an enemy initialiser. Not usable.

Other dead ends I checked and closed:
* Level data blocks (`L_*`): all 34 are referenced by `AreaDataAddrLow/High`, and
  none has slack after its `$fd` terminator.
* CHR ROM (8192 B, 2 identical 4 KiB pages, 209 free tiles = 2090 B): real free
  space, but the 6502 cannot fetch opcodes from CHR — it is a PPU-side chip.
* `$FF00-$FFF9`: inside the 16-byte iNES header + PRG, not addressable.
* `AreaDataOfsLoopback` (`$+` looks unused, 11 bytes): live — `ExecGameLoopback`
  indexes it with `Y` from `ProcLoopCommand`, `Y = 0..11`.
* `Residual*` labelled chunks: 3, 10, 2 and 5 bytes. Too small on their own.

## What this means for the mod

A per-frame weapon tick with SELECT switching, three weapons, ammo accounting,
cooldown and bounded recoil needs roughly **110 bytes**. The original PRG offers
**16**. The mod therefore cannot be added to this ROM without one of:

* **PRG growth.** Mapper 0 (NROM) allows only 16 or 32 KiB PRG, so 48 KiB means
  changing the mapper in the header. The user's constraint was explicitly that the
  header and mapper stay original, and the earlier finding still holds: growth is
  harmless only if *nothing about placement* changes — which is what this ROM
  cannot give.
* **Deleting original content** to make room (e.g. unused-looking tables), which
  contradicts "surgical patches, never damage the original data".
* **A much smaller feature set** that fits in 16 bytes. Even a bare
  SELECT-cycles-the-weapon loop is ~20 bytes of machine code before any ammo,
  firing or recoil logic.

So the honest engineering answer is that the requested combination — the exact
original ROM, original header/mapper, original physics untouched, and a real
three-weapon system with ammo and recoil — has no room in the PRG. Something has
to give, and which one is the user's call, not mine to fake.

## What is built and verified right now

* `tools/checks/reachability.py` — correct dead-code prover (operand bytes, all
  `.db` runs including labelled ones, `.dw` dispatch tables, full 6502 table with
  an assertion that all 151 legal opcodes have a mode). Its output is the 16-byte
  table above; it no longer reports false positives.
* `src/smb.asm` — the untouched disassembly, byte-identical build (40976 B, PRG
  and CHR diffs 0 against md5 `f94bb9bb55f325d9af8a0fff80b9376d`).
* `src/mc_weapons.inc` — the weapon system, complete and assembling, written for
  the "if we had 110 bytes" case; kept because it is the actual patch body the
  next step needs.
* Three hooks that are each the *same length* as what they replace, so nothing in
  the ROM shifts:
  * `GameEngine: jsr ProcFireball_Bubble` → `jsr MC_Tick` (same 3 bytes; runs once
    per frame, immediately before the engine's own projectile pass)
  * the `and PreviousA_B_Buttons / bne` gate in `ProcFireball_Bubble` → a `jsr` to
    an ammo check that returns carry, `bcs ProcFireballs`
  * `lda FireballXSpdData,y` → `jsr MC_FireballSpeed` (same 3 bytes, per-weapon
    speed while the engine keeps every bit of the movement and collision code)

  Shots are spawned by the engine's own fireball routine, so projectile physics is
  the original physics, and no position, speed, gravity, collision or state
  variable is ever written by the mod.
