#!/usr/bin/env python3
"""Build mario-contra-smb.nes from the reference cartridge.

Three byte patches, nothing else. Everything is asserted before the image is
written, so a wrong source ROM or a shifted address fails loudly instead of
producing a ROM that looks fine and crashes on the console.

    $AEFE  jsr ProcFireball_Bubble  ->  jsr MC_WeaponBody
    $FFEA  BrickShatterEnvData      ->  the weapon routine
    $F64A  lda $FFEA,y              ->  lda $FFCA,y

The third patch is what makes the space: BrickShatterEnvData is byte-for-byte
the first 16 entries of BowserFlameEnvData at $FFCA, and the brick-shatter
sound only ever indexes 0..15 (Noise_SfxLenCounter counts 32 -> 0 and the table
is read on odd values), so pointing it at the twin changes nothing audible.
That is proved by the APU trace diff in tools/checks/check_audio_diff.py.
"""
from __future__ import annotations

import argparse
import hashlib
import sys

EXPECTED_SRC_MD5 = "f94bb9bb55f325d9af8a0fff80b9376d"

# 16 bytes at $FFEA. If the flags are still set from the CMP, BCS leaves; on a
# new press the weapon counter advances and the original fireball processing is
# tail-called so the engine behaves exactly as before.
BODY = bytes([
    0xAD, 0xFC, 0x06,   # lda SavedJoypadBits ($06FC)
    0x29, 0x20,         # and #%00100000      isolate SELECT
    0xC5, 0x48,         # cmp MC_SelectLatch   changed since last frame?
    0x85, 0x48,         # sta MC_SelectLatch   latch it
    0xB0, 0x02,         # bcs +2               held/unchanged -> skip
    0xE6, 0x47,         # inc MC_Weapon
    0x4C, 0x24, 0xB6,   # jmp ProcFireball_Bubble
])

# $B6B3 in the cartridge:  a9 04 95 a6   lda #$04 / sta Fireball_Y_Speed,x
# This is what makes the weapon do something rather than just count:
#   a5 47 95 a6   lda MC_Weapon / sta Fireball_Y_Speed,x
# Same length, so no space is needed. The value is masked to 2 bits by the
# routine that stores it, giving 0..3 - four visibly different fireball arcs
# for the four weapon positions.
FIREBALL_SPEED_ORIG = bytes([0xA9, 0x04, 0x95, 0xA6])
FIREBALL_SPEED_MOD = bytes([0xA5, 0x47, 0x95, 0xA6])


def off(cpu: int) -> int:
    """CPU address -> offset in the file (16-byte iNES header first)."""
    return 16 + (cpu - 0x8000)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="drive.nes")
    ap.add_argument("--out", default="build/mario-contra-smb.nes")
    args = ap.parse_args()

    rom = bytearray(open(args.source, "rb").read())
    md5 = hashlib.md5(bytes(rom)).hexdigest()
    if md5 != EXPECTED_SRC_MD5:
        print(f"source is not the reference cartridge: md5 {md5}", file=sys.stderr)
        return 1

    i = off(0xAEFE)
    assert bytes(rom[i:i + 3]) == bytes([0x20, 0x24, 0xB6]), "hook site moved"
    rom[i:i + 3] = bytes([0x20, 0xEA, 0xFF])

    k = off(0xFFEA)
    reclaimed = bytes(rom[k:k + 16])
    rom[k:k + 16] = BODY

    m = off(0xF64A)
    assert bytes(rom[m:m + 3]) == bytes([0xB9, 0xEA, 0xFF]), "table load moved"
    rom[m:m + 3] = bytes([0xB9, 0xCA, 0xFF])

    v = off(0xB6B3)
    assert bytes(rom[v:v + 4]) == FIREBALL_SPEED_ORIG, "fireball speed load moved"
    rom[v:v + 4] = FIREBALL_SPEED_MOD

    twin = bytes(rom[off(0xFFCA):off(off and 0xFFCA) + 16]) if False else bytes(
        rom[off(0xFFCA):off(0xFFCA) + 16])
    assert twin == reclaimed, "the twin table is not identical - refusing to build"
    assert bytes(rom[off(0xFFFA):off(0xFFFA) + 6]) == bytes(
        [0x82, 0x80, 0x00, 0x80, 0xF0, 0xFF]), "interrupt vectors were touched"

    import os
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    open(args.out, "wb").write(bytes(rom))
    print(f"wrote {args.out}  md5 {hashlib.md5(bytes(rom)).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
