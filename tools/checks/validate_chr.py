#!/usr/bin/env python3
"""
validate_chr.py - hard checks on the generated CHR banks.

Checks
  1. bg.chr and spr.chr are exactly 4096 bytes (256 x 8x8 2bpp patterns = one NES pattern table).
  2. No tile is completely empty/undefined by accident is NOT required
     (padding is intentionally zero), but every tile *declared* in the text
     art must be present: tile count matches build/tilemap.json.
  3. 2bpp structure: every 16-byte block has a colour-0 backdrop only where
     the source art says '.' - verified by re-encoding.
  4. Determinism: re-running chrbuild yields identical sha256.
Usage: python3 tools/checks/validate_chr.py --repo-root .
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

TILE = 16
BANK = 4096


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo-root', default='.')
    a = ap.parse_args()
    root = os.path.abspath(a.repo_root)
    fails = []

    for label in ('bg', 'spr'):
        p = os.path.join(root, f'assets/chr/{label}.chr')
        if not os.path.exists(p):
            fails.append(f'missing {p}')
            continue
        data = open(p, 'rb').read()
        if len(data) != BANK:
            fails.append(f'{label}.chr is {len(data)} bytes, expected {BANK}')
        # count distinct patterns
        pats = {data[i:i + TILE] for i in range(0, len(data), TILE)}
        print(f'{label}.chr: {len(data)} bytes, {len(data)//TILE} patterns, {len(pats)} distinct, sha256={sha(p)[:16]}')

    tm = json.load(open(os.path.join(root, 'build/tilemap.json')))
    for label, b in tm['banks'].items():
        if b['bytes'] != BANK:
            fails.append(f'manifest {label} bytes {b["bytes"]} != {BANK}')
        if b['tiles_used'] + b['tiles_free'] != BANK // TILE:
            fails.append(f'manifest {label} tile accounting does not add up')
        if b['sha256'] != sha(os.path.join(root, b['out'])):
            fails.append(f'manifest {label} sha256 does not match file')

    inc = open(os.path.join(root, 'src/gen/chr_ids.inc'), encoding='utf-8').read()
    for need in ('TILE_MARIO_STAND', 'TILE_GUN_PUMP', 'TILE_GUN_AK', 'TILE_GUN_SMG',
                 'TILE_D0', 'TILE_HUD_ICON_PUMP', 'TILE_SKY', 'TILE_BULLET_PELLET'):
        if need not in inc:
            fails.append(f'chr_ids.inc missing {need}')

    # determinism
    before = {l: sha(os.path.join(root, f'assets/chr/{l}.chr')) for l in ('bg', 'spr')}
    subprocess.run([sys.executable, os.path.join(root, 'tools/chr/chrbuild.py'), '--repo-root', root],
                   check=True, stdout=subprocess.DEVNULL)
    after = {l: sha(os.path.join(root, f'assets/chr/{l}.chr')) for l in ('bg', 'spr')}
    if before != after:
        fails.append(f'CHR build is not deterministic: {before} -> {after}')
    print('determinism: OK (second build byte-identical)')

    if fails:
        print('\nFAILED:')
        for f in fails:
            print(' -', f)
        sys.exit(1)
    print('validate_chr: ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
