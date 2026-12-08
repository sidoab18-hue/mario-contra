#!/usr/bin/env python3
"""
chrbuild.py - text pixel art  ->  NES 2bpp CHR + asm constants + PNG atlas.

No external dependencies (pure stdlib) so it runs on any OS / any CI runner.

Input   : assets/tiles/bg.txt, assets/tiles/spr.txt   (see file headers)
Output  : assets/chr/bg.chr      4096 bytes (pattern table 0 = 256 tiles)
          assets/chr/spr.chr     4096 bytes (pattern table 1 = 256 tiles)
          src/gen/chr_ids.inc    tile id constants (TILE_<NAME>)
          build/tilemap.json     machine readable tile map + hashes
          evidence/chr_atlas.png visual atlas (4x zoom) for human proof
Usage   : python3 tools/chr/chrbuild.py [--repo-root .]
"""
import argparse
import hashlib
import json
import os
import struct
import sys
import zlib

TILE_BYTES = 16
BANK_BYTES = 4096   # one NES pattern table = 4096 bytes = 256 x 8x8 2bpp
TILES_PER_BANK = BANK_BYTES // TILE_BYTES  # 256

# NES palette indices used for the atlas preview only.
PREVIEW_PALETTE = [(0x0F, 0x0F, 0x0F), (0x00, 0x00, 0x00), (0x16, 0x2C, 0x3C), (0x36, 0x2A, 0x12)]


def parse_tiles(path):
    """Return ordered dict name -> list of 8 rows (str of 8 chars)."""
    tiles = {}
    order = []
    name = None
    rows = []
    with open(path, 'r', encoding='utf-8') as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.rstrip('\n').rstrip('\r')
            if not line.strip() or line.lstrip().startswith(';'):
                continue
            if line.startswith('@'):
                if name is not None:
                    _commit(tiles, order, name, rows, path, lineno)
                name = line[1:].strip()
                rows = []
                continue
            if name is None:
                raise SystemExit(f'{path}:{lineno}: pixel row before any @tile')
            if len(line) not in (8, 16) or any(c not in '.123' for c in line):
                raise SystemExit(f'{path}:{lineno}: bad row {line!r} (need 8 or 16 chars of .123)')
            rows.append(line)
    if name is not None:
        _commit(tiles, order, name, rows, path, lineno=None)
    return order, tiles


def _commit(tiles, order, name, rows, path, lineno):
    h = len(rows)
    w = len(rows[0]) if rows else 0
    if (w, h) not in ((8, 8), (16, 16), (16, 8)):
        raise SystemExit(f'{path}: tile @{name} has {w}x{h}, expected 8x8, 16x8 or 16x16')
    if any(len(r) != w for r in rows):
        raise SystemExit(f'{path}: tile @{name} has ragged rows')
    if name in tiles:
        raise SystemExit(f'{path}: duplicate tile @{name}')
    if (w, h) == (8, 8):
        subs = {'': (0, 0)}
    elif (w, h) == (16, 8):
        subs = {'_l': (0, 0), '_r': (8, 0)}
    else:
        subs = {'_tl': (0, 0), '_tr': (8, 0), '_bl': (0, 8), '_br': (8, 8)}
    parts = []
    for suffix, (ox, oy) in subs.items():
        block = [row[ox:ox + 8] for row in rows[oy:oy + 8]]
        parts.append((suffix, block))
    tiles[name] = parts
    order.append(name)


def tile_bytes(block):
    """8 rows -> 16 bytes: 8x plane0 then 8x plane1."""
    p0 = bytearray(8)
    p1 = bytearray(8)
    for y, row in enumerate(block):
        for x, ch in enumerate(row):
            v = 0 if ch == '.' else int(ch)
            p0[y] |= (v & 1) << (7 - x)
            p1[y] |= ((v >> 1) & 1) << (7 - x)
    return bytes(p0 + p1)


def build_bank(order, tiles, label, prev_ids=None):
    chrdata = bytearray()
    ids = dict(prev_ids or {})
    start = len(ids)
    if prev_ids:
        chrdata = bytearray(bytes(TILE_BYTES * len(prev_ids)))
    for name in order:
        ids[name] = len(chrdata) // TILE_BYTES
        for suffix, block in tiles[name]:
            chrdata += tile_bytes(block)
        if len(chrdata) % TILE_BYTES:
            raise SystemExit('internal: unaligned tile emit')
    if len(chrdata) > BANK_BYTES:
        raise SystemExit(f'{label}: {len(chrdata)//TILE_BYTES} tiles > {TILES_PER_BANK} bank limit')
    used = len(chrdata) // TILE_BYTES
    chrdata += bytes(BANK_BYTES - len(chrdata))
    return bytes(chrdata), ids, used


def png_write(path, width, height, rgb_rows):
    """Minimal RGB writer (no PIL)."""
    raw = b''.join(b'\x00' + bytes(row) for row in rgb_rows)

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)

    hdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', hdr) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def atlas_png(path, banks, zoom=4, cols=32):
    """Draw every tile of every bank on a grid with 1px separators."""
    tile_list = []
    for label, (data, _ids, used) in banks.items():
        for i in range(used):
            tile_list.append((label, data[i * TILE_BYTES:(i + 1) * TILE_BYTES]))
    rows = (len(tile_list) + cols - 1) // cols
    cell = 8 * zoom
    W = cols * (cell + 2) + 2
    H = rows * (cell + 2) + 2
    img = [[20] * (W * 3) for _ in range(H)]
    for idx, (_label, tb) in enumerate(tile_list):
        cx = 2 + (idx % cols) * (cell + 2)
        cy = 2 + (idx // cols) * (cell + 2)
        for y in range(8):
            b0 = tb[y]
            b1 = tb[y + 8]
            for x in range(8):
                bit = 7 - x
                v = ((b0 >> bit) & 1) | (((b1 >> bit) & 1) << 1)
                r, g, b = PREVIEW_PALETTE[v]
                for dy in range(zoom):
                    row = img[cy + y * zoom + dy]
                    for dx in range(zoom):
                        o = (cx + x * zoom + dx) * 3
                        row[o] = r
                        row[o + 1] = g
                        row[o + 2] = b
    png_write(path, W, H, img)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo-root', default='.')
    args = ap.parse_args()
    root = os.path.abspath(args.repo_root)

    os.makedirs(os.path.join(root, 'assets/chr'), exist_ok=True)
    os.makedirs(os.path.join(root, 'src/gen'), exist_ok=True)
    os.makedirs(os.path.join(root, 'build'), exist_ok=True)
    os.makedirs(os.path.join(root, 'evidence'), exist_ok=True)

    banks = {}
    manifest = {'tile_bytes': TILE_BYTES, 'bank_bytes': BANK_BYTES, 'banks': {}}
    SOURCES = [('bg', ['assets/tiles/bg.txt']), ('spr', ['assets/tiles/spr.txt',
                                                        'assets/tiles/spr_extra.txt'])]
    for label, srcs in SOURCES:
        order = []
        tiles = {}
        for src in srcs:
            o, t = parse_tiles(os.path.join(root, src))
            for n in o:
                if n in tiles:
                    raise SystemExit(f'{src}: duplicate tile @{n} across sources')
                tiles[n] = t[n]
                order.append(n)
        data, ids, used = build_bank(order, tiles, label)
        banks[label] = (data, ids, used)
        outp = os.path.join(root, f'assets/chr/{label}.chr')
        with open(outp, 'wb') as fh:
            fh.write(data)
        manifest['banks'][label] = {
            'sources': srcs,
            'out': f'assets/chr/{label}.chr',
            'bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest(),
            'tiles_used': used,
            'tiles_free': TILES_PER_BANK - used,
            'ids': ids,
        }

    # asm constants: sprite ids are the raw PPU pattern index (bank 1 = 256..511)
    lines = ['; AUTO-GENERATED by tools/chr/chrbuild.py - do not edit by hand',
             '; Tile ids are PPU pattern-table indices (bg bank = 0..255, spr bank = 256..511).',
             '']
    for label, base in (('bg', 0), ('spr', 0)):
        lines.append(f'; ---- {label.upper()} BANK ----')
        for name, tid in banks[label][1].items():
            lines.append(f'TILE_{name.upper()} = {base + tid}')
        lines.append('')
    with open(os.path.join(root, 'src/gen/chr_ids.inc'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines))

    with open(os.path.join(root, 'build/tilemap.json'), 'w', encoding='utf-8') as fh:
        json.dump(manifest, fh, indent=1, sort_keys=True)

    atlas_png(os.path.join(root, 'evidence/chr_atlas.png'), banks)

    for label in banks:
        b = manifest['banks'][label]
        print(f"{label}: {b['tiles_used']:3d} tiles used, {b['tiles_free']:3d} free, "
              f"{b['bytes']} bytes, sha256={b['sha256'][:16]}...")
    print('wrote assets/chr/*.chr, src/gen/chr_ids.inc, build/tilemap.json, evidence/chr_atlas.png')


if __name__ == '__main__':
    main()
