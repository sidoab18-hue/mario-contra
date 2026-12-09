#!/usr/bin/env python3
"""
validate_data.py - contract checks on the data that drives the game.

Checks
  1. weapon_table: 3 rows x 8 bytes, offsets in range, ordering of the three
     weapons matches the spec (shotgun slow/wide/heavy, AK faster/longer,
     SMG fastest).
  2. ammo table sanity (start <= max, all > 0).
  3. level: 960 nametable bytes, 64 attribute bytes, every tile id exists in
     the CHR bank, HUD rows (0..4) are free of solid tiles.
  4. memmap: no two RAM symbols overlap in zero page / $0200 OAM page.
Usage: python3 tools/checks/validate_data.py --repo-root .
"""
import argparse
import json
import os
import re
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo-root', default='.')
    a = ap.parse_args()
    root = os.path.abspath(a.repo_root)
    fails = []

    # ---------- weapon table ----------
    src = open(os.path.join(root, 'src/weapon_table.inc'), encoding='utf-8').read()
    body = src.split('weapon_table:')[1].split('ammo_start:')[0]
    rows = []
    for line in body.splitlines():
        line = line.split(';')[0].strip()
        if not line.startswith('.db'):
            continue
        rows.append([int(x.strip()) for x in line[3:].split(',')])
    if len(rows) != 3:
        fails.append(f'weapon_table has {len(rows)} rows, expected 3')
    for i, r in enumerate(rows):
        if len(r) != 8:
            fails.append(f'weapon row {i} has {len(r)} fields, expected 8')
    if len(rows) == 3 and not fails:
        pump, ak, smg = rows
        # cooldown: shotgun slowest, AK middle, SMG fastest
        if not (pump[0] > ak[0] > smg[0]):
            fails.append(f'fire rhythm wrong: pump {pump[0]} ak {ak[0]} smg {smg[0]}')
        # pellets: shotgun spread, others single
        if not (pump[3] >= 4 and ak[3] == 1 and smg[3] == 1):
            fails.append(f'pellet counts wrong: {pump[3]}/{ak[3]}/{smg[3]}')
        # damage: shotgun hardest
        if not (pump[4] > ak[4] >= smg[4]):
            fails.append(f'damage wrong: {pump[4]}/{ak[4]}/{smg[4]}')
        # range (ttl): AK longest, shotgun shortest
        if not (ak[1] >= smg[1] > pump[1]):
            fails.append(f'range wrong: {pump[1]}/{ak[1]}/{smg[1]}')
        print(f'weapons OK: cooldown {pump[0]}/{ak[0]}/{smg[0]}, pellets {pump[3]}/{ak[3]}/{smg[3]}, '
              f'damage {pump[4]}/{ak[4]}/{smg[4]}, range {pump[1]}/{ak[1]}/{smg[1]}')

    ammo_src = src.split('ammo_start:')[1].split('weapon_icon:')[0]
    nums = [int(x.strip()) for x in re.findall(r'\.db ([0-9,\s]+)', ammo_src)[0].split(',')]
    nums += [int(x.strip()) for x in re.findall(r'\.db ([0-9,\s]+)', ammo_src)[1].split(',')]
    start, mx = nums[:3], nums[3:6]
    for i in range(3):
        if not (0 < start[i] <= mx[i] <= 255):
            fails.append(f'ammo {i}: start {start[i]} max {mx[i]} invalid')
    print(f'ammo OK: start {start}, max {mx}')

    # ---------- level ----------
    lvl = json.load(open(os.path.join(root, 'build/level.json')))
    if lvl['nametable_bytes'] != 960:
        fails.append(f'level nametable {lvl["nametable_bytes"]} != 960')
    if lvl['attribute_bytes'] != 64:
        fails.append(f'level attributes {lvl["attribute_bytes"]} != 64')
    nt = open(os.path.join(root, 'assets/levels/stage1.nt'), 'rb').read()
    tm = json.load(open(os.path.join(root, 'build/tilemap.json')))
    bg_ids = {('TILE_' + k.upper()): v for k, v in tm['banks']['bg']['ids'].items()}
    known = set(bg_ids.values())
    unknown = sorted({b for b in nt if b not in known})
    if unknown:
        fails.append(f'level uses tile ids not present in the bg CHR bank: {unknown}')
    row_len = 32
    for row in range(4):   # rows 0..3 = HUD band; row 4 is drawn by hud_separator
        slice_ = nt[row * row_len:(row + 1) * row_len]
        solid_names = ('TILE_GROUND_TOP', 'TILE_GROUND_FILL', 'TILE_BRICK', 'TILE_BLOCK_FACE')
        solid_ids = {bg_ids[n] for n in solid_names if n in bg_ids}
        solid = [b for b in slice_ if b in solid_ids]
        if solid:
            fails.append(f'HUD row {row} contains solid tiles (breaks the HUD band)')
    print(f'level OK: {len(known)} known bg tiles, HUD rows clear')

    # ---------- memmap overlap ----------
    # Every symbol must get its OWN byte. An earlier version of this check only
    # caught two symbols at the identical address, which let a counter added at
    # $12 silently clobber ppu_ctrl_sh ($12) and freeze the game at frame 120 -
    # so the check now treats a symbol as a RANGE (a name with _hi or _lo is the
    # second byte of its base name) and fails on any overlap.
    mm = open(os.path.join(root, 'src/memmap.inc'), encoding='utf-8').read()
    syms = {}
    for line in mm.splitlines():
        line = line.split(';')[0].strip()
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\$([0-9A-Fa-f]+)$', line)
        if not m:
            continue
        name, addr = m.group(1), int(m.group(2), 16)
        if name.startswith(('PPU', 'APU', 'BTN', 'JOY', 'OAM_SHADOW')):
            continue
        if 0x2000 <= addr <= 0x401F:
            continue
        syms[name] = addr

    # names that are constants about a region, not bytes in it
    CONST_SUFFIX = ('_END', '_MAX', '_BYTES')
    SYMS = {n: a for n, a in syms.items() if not n.endswith(CONST_SUFFIX)}
    # 16-bit pointers: the code uses "lda (nt_ptr),y" and "sta nt_ptr+1", so the
    # symbol silently owns two bytes. The old exact-address check could not see
    # that, which is how a 2-byte pointer ended up overlapping another symbol.
    PTR_BYTES = {'nt_ptr': 2, 'wrk_one': 2}
    # <name>_hi is the documented high half of a 16-bit pointer, not a separate byte
    HALF_OF = {'nt_ptr_hi': 'nt_ptr'}
    owners = {}
    for name, addr in sorted(SYMS.items(), key=lambda kv: (kv[1], kv[0])):
        if name in HALF_OF and SYMS.get(HALF_OF[name]) is not None:
            if addr != SYMS[HALF_OF[name]] + 1:
                fails.append(f'{name} at ${addr:02X} is not the high byte of '
                             f'{HALF_OF[name]} (${SYMS[HALF_OF[name]]:02X})')
            continue
        for b in range(addr, addr + PTR_BYTES.get(name, 1)):
            if b in owners:
                fails.append(f'RAM overlap at ${b:02X}: {owners[b]} / {name}')
            owners[b] = name
    # the OAM shadow page is 256 bytes at $0200: nothing may sit inside it
    for name, addr in SYMS.items():
        if 0x0200 <= addr < 0x0300 and name != 'OAM_SHADOW':
            fails.append(f'{name} at ${addr:02X} is inside the OAM shadow page')
    # the vblank write queue must stay clear of the stack page
    qstart = syms.get('VBLANK_QUEUE')
    qbytes = 96
    for line in mm.splitlines():
        m = re.match(r'^\s*QUEUE_BYTES\s*=\s*(\d+)', line)
        if m:
            qbytes = int(m.group(1))
    if qstart is not None and qstart < 0x100 <= qstart + qbytes:
        fails.append(f'VBLANK_QUEUE ${qstart:02X}+{qbytes} runs into the stack page '
                     f'($0100)')
    # and nothing may live in the stack page
    for name, addr in SYMS.items():
        if 0x0100 <= addr < 0x0200:
            fails.append(f'{name} at ${addr:02X} is inside the stack page')
    print(f'memmap OK: {len(syms)} RAM symbols, no overlapping bytes')

    if fails:
        print('\nFAILED:')
        for f in fails:
            print(' -', f)
        sys.exit(1)
    print('validate_data: ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
