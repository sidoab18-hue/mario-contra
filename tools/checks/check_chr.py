#!/usr/bin/env python3
"""check_chr.py - the patched ROM still carries the cartridge's exact CHR.

The weapons use the existing 2bpp CHR bank, so the gate is strict: the CHR in the
patched image must be byte-identical to the reference, every 16-byte tile must
decode as valid 2bpp, and the number of distinct tiles must not change. That
proves no tile was clipped, replaced or recoloured.
"""
import argparse
import hashlib
import sys

TILE = 16


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--rom', required=True)
    ap.add_argument('--reference', required=True)
    args = ap.parse_args()

    rom = open(args.rom, 'rb').read()
    ref = open(args.reference, 'rb').read()
    chr_rom = rom[-8192:]
    chr_ref = ref[-8192:]

    fails = []
    if chr_rom != chr_ref:
        diff = sum(1 for a, b in zip(chr_rom, chr_ref) if a != b)
        fails.append(f'CHR differs from the cartridge in {diff} bytes')

    n_tiles = len(chr_rom) // TILE
    if len(chr_rom) % TILE:
        fails.append('CHR is not a whole number of 16-byte tiles')

    # 2bpp sanity: each tile is two 8-byte bitplanes, so every byte is a valid
    # row of pixel pairs by construction - what can be checked is that the tile
    # count and the distinct-tile count match the cartridge's.
    distinct = len({chr_rom[i:i + TILE] for i in range(0, len(chr_rom), TILE)})
    distinct_ref = len({chr_ref[i:i + TILE] for i in range(0, len(chr_ref), TILE)})
    if distinct != distinct_ref:
        fails.append(f'distinct tiles {distinct} != cartridge {distinct_ref}')

    print(f'CHR: {len(chr_rom)} bytes, {n_tiles} tiles, {distinct} distinct, '
          f'sha256 {hashlib.sha256(chr_rom).hexdigest()[:16]}...')

    for f in fails:
        print('CHR FAIL:', f, file=sys.stderr)
    if fails:
        return 1
    print('CHR OK: identical to the cartridge, 2bpp structure intact')
    return 0


if __name__ == '__main__':
    sys.exit(main())
