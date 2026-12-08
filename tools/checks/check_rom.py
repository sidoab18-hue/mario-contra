#!/usr/bin/env python3
"""
check_rom.py - hard ROM contract checks (run in CI after asm6f).

  1. size      : exactly 16 + 32768 + 8192 = 40976 bytes (iNES + 32 KiB PRG + 8 KiB CHR)
  2. header    : "NES\\x1a", PRG banks = 2 (32768 bytes), CHR banks = 1, mapper 0
  3. vectors   : NMI/RESET/IRQ at $FFFA-$FFFF inside $C000-$FFFF
  4. targets   : every label in build/address_manifest.json keeps its exact address
                 (this is the "address stability" gate across builds)
  5. optional  : --update writes the manifest (used by the first build only)

Usage: python3 tools/checks/check_rom.py --rom build/mario-contra.nes \
           --labels build/mario-contra.lua --manifest build/address_manifest.json [--update]
"""
import argparse
import hashlib
import json
import os
import re
import sys

PRG_SIZE = 32768
CHR_SIZE = 8192
TOTAL = 16 + PRG_SIZE + CHR_SIZE
MANAGED_PREFIX = ('player_', 'weapon_', 'fire_weapon', 'bullet', 'bullets_', 'wpn_',
                  'oam_', 'ppu_', 'hud_', 'targets_', 'read_pad', 'main_loop',
                  'vblank_service', 'game_init', 'sfx_', 'nmi', 'reset', 'irq',
                  'ammo_ptr', 'digits3', 'is_solid', 'solid_at_point', 'accel_',
                  'apply_friction', 'stop_h', 'wait_frame')


def parse_labels(path):
    """asm6f symbol file (produced with -f): 'name = 0xC123'."""
    labels = {}
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^\s*([A-Za-z_@][A-Za-z0-9_@\-]*)\s*=\s*(0x[0-9A-Fa-f]+|\$[0-9A-Fa-f]+)\s*$', line)
        if m:
            v = m.group(2)
            labels[m.group(1)] = int(v[2:], 16)
    return labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rom', default='build/mario-contra.nes')
    ap.add_argument('--labels', default='build/mario-contra.lua')
    ap.add_argument('--manifest', default='build/address_manifest.json')
    ap.add_argument('--update', action='store_true')
    ap.add_argument('--expect-labels', type=int, default=25,
                    help='minimum number of managed labels for the stability gate')
    a = ap.parse_args()
    fails = []

    data = open(a.rom, 'rb').read()
    print(f'rom: {a.rom} {len(data)} bytes sha256={hashlib.sha256(data).hexdigest()[:16]}...')
    if len(data) != TOTAL:
        fails.append(f'ROM size {len(data)} != {TOTAL} (16 + 32768 PRG + 8192 CHR)')
    if data[:4] != b'NES\x1a':
        fails.append('bad iNES magic')
    prg_banks, chr_banks, flags6, flags7 = data[4], data[5], data[6], data[7]
    print(f'header: prg={prg_banks} ({prg_banks*16384} bytes) chr={chr_banks} '
          f'({chr_banks*8192} bytes) mapper={(flags6>>4)|(flags7&0xF0)} mirroring={flags6&1}')
    if prg_banks != 2:
        fails.append(f'PRG banks {prg_banks} != 2 (need exactly 32768 bytes)')
    if chr_banks != 1:
        fails.append(f'CHR banks {chr_banks} != 1 (need 8192 bytes of 2bpp tiles)')
    if ((flags6 >> 4) | (flags7 & 0xF0)) != 0:
        fails.append('mapper is not 0 (NROM)')

    prg = data[16:16 + PRG_SIZE]
    vectors = prg[-6:]
    nmi = vectors[0] | (vectors[1] << 8)
    rst = vectors[2] | (vectors[3] << 8)
    irq = vectors[4] | (vectors[5] << 8)
    print(f'vectors: nmi=${nmi:04X} reset=${rst:04X} irq=${irq:04X}')
    for name, v in (('nmi', nmi), ('reset', rst), ('irq', irq)):
        if not (0xC000 <= v <= 0xFFF9):
            fails.append(f'{name} vector ${v:04X} outside PRG window ($C000-$FFF9)')

    labels = parse_labels(a.labels)
    managed = {k: v for k, v in labels.items()
               if not k.startswith('@') and v >= 0xC000 and k.startswith(MANAGED_PREFIX)}
    print(f'labels: {len(labels)} total, {len(managed)} managed by the stability gate')
    if len(managed) < a.expect_labels:
        fails.append(f'only {len(managed)} managed labels found - label file looks wrong')

    if a.update or not os.path.exists(a.manifest):
        os.makedirs(os.path.dirname(a.manifest) or '.', exist_ok=True)
        json.dump({'rom_sha256': hashlib.sha256(data).hexdigest(), 'labels': managed},
                  open(a.manifest, 'w'), indent=1, sort_keys=True)
        print(f'manifest written: {a.manifest} ({len(managed)} labels)')
    else:
        old = json.load(open(a.manifest))
        changed = []
        for k, v in managed.items():
            if k in old['labels'] and old['labels'][k] != v:
                changed.append(f'{k}: ${old["labels"][k]:04X} -> ${v:04X}')
            if k not in old['labels']:
                changed.append(f'{k}: new label (missing in manifest)')
        if changed:
            fails.append('label addresses drifted:\n   ' + '\n   '.join(changed[:20]))
        else:
            print(f'address stability: OK ({len(managed)} labels byte-identical to manifest)')

    if fails:
        print('\nFAILED:')
        for f in fails:
            print(' -', f)
        sys.exit(1)
    print('check_rom: ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
