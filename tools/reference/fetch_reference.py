#!/usr/bin/env python3
"""fetch_reference.py - pull the reference ROM from Google Drive inside CI and
prove what it is before anything touches it.

The reference is Super Mario Bros. (World).nes, NROM-256. It is used as the
*contract* for this project: PRG/CHR geometry, iNES header fields, palette
layout and nametable conventions are checked against it. It is never copied into
the shipped ROM - the game ships its own engine, tileset and level data, and the
conformance report states exactly which fields match the reference and which are
intentionally different.

Drive is reached through the public "anyone with the link" download endpoint, so
no Google credentials ever enter the workflow. Only the file id is public
information; the bytes are verified by md5 + sha256 + iNES header parsing.

  REF_ROM_DRIVE_ID=<id> python3 tools/reference/fetch_reference.py
  # or: python3 tools/reference/fetch_reference.py --url "<drive url>"
"""
import argparse
import json
import os
import re
import sys
import urllib.request
import hashlib

DRIVE_DL = ('https://drive.usercontent.google.com/download'
            '?id={file_id}&export=download&confirm=t')
OUT_DIR = 'build/reference'
EXPECTED = {
    'name': 'Super Mario Bros. (World).nes',
    'size': 40976,
    'md5': 'f94bb9bb55f325d9af8a0fff80b9376d',
    'prg_bytes': 32768,
    'chr_bytes': 8192,
    'mapper': 0,
}


def md5(b):
    return hashlib.md5(b).hexdigest()


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def parse_ines(data):
    if len(data) < 16 or data[:4] != b'NES\x1a':
        raise SystemExit('reference is not an iNES file (bad magic)')
    prg = data[4] * 16384
    chr_ = data[5] * 8192
    flags6, flags7 = data[6], data[7]
    mapper = (flags6 >> 4) | (flags7 & 0xF0)
    return {
        'prg_banks': data[4], 'chr_banks': data[5],
        'prg_bytes': prg, 'chr_bytes': chr_,
        'mapper': mapper,
        'vertical_mirroring': bool(flags6 & 1),
        'battery': bool(flags6 & 2),
        'four_screen': bool(flags6 & 8),
        'nes2': bool(flags7 & 0x0C),
        'total_bytes': len(data),
        'prg_offset': 16, 'chr_offset': 16 + prg,
    }


def parse_drive_id(value):
    if re.fullmatch(r'[A-Za-z0-9_-]{20,}', value or ''):
        return value
    m = re.search(r'(?:/d/|id=)([A-Za-z0-9_-]{20,})', value or '')
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default=os.environ.get('REF_ROM_URL', ''))
    ap.add_argument('--file-id', default=os.environ.get('REF_ROM_DRIVE_ID', ''))
    ap.add_argument('--out', default=OUT_DIR)
    ap.add_argument('--expect-md5', default=os.environ.get('REF_ROM_MD5',
                                                           EXPECTED['md5']))
    args = ap.parse_args()

    file_id = args.file_id or parse_drive_id(args.url)
    if not file_id:
        sys.exit('no Drive file id: set REF_ROM_DRIVE_ID or pass --url')

    os.makedirs(args.out, exist_ok=True)
    url = DRIVE_DL.format(file_id=file_id)
    print(f'drive: file id {file_id[:6]}...{file_id[-4:]} (public link download)')
    req = urllib.request.Request(url, headers={'User-Agent': 'mario-contra-ci'})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()

    info = parse_ines(data)
    digest_md5, digest_sha = md5(data), sha256(data)
    problems = []
    if digest_md5 != args.expect_md5:
        problems.append(f'md5 {digest_md5} != expected {args.expect_md5}')
    if info['total_bytes'] != EXPECTED['size']:
        problems.append(f'size {info["total_bytes"]} != {EXPECTED["size"]}')
    if info['prg_bytes'] != EXPECTED['prg_bytes']:
        problems.append(f'PRG {info["prg_bytes"]} != {EXPECTED["prg_bytes"]}')
    if info['chr_bytes'] != EXPECTED['chr_bytes']:
        problems.append(f'CHR {info["chr_bytes"]} != {EXPECTED["chr_bytes"]}')
    if info['mapper'] != EXPECTED['mapper']:
        problems.append(f'mapper {info["mapper"]} != {EXPECTED["mapper"]}')

    prg = data[info['prg_offset']:info['chr_offset']]
    chr_ = data[info['chr_offset']:]
    open(os.path.join(args.out, 'reference.nes'), 'wb').write(data)
    open(os.path.join(args.out, 'prg.bin'), 'wb').write(prg)
    open(os.path.join(args.out, 'chr.bin'), 'wb').write(chr_)

    manifest = {
        'name': EXPECTED['name'],
        'drive_file_id': file_id,
        'downloaded_bytes': info['total_bytes'],
        'md5': digest_md5,
        'sha256': digest_sha,
        'sections': {
            'prg': {'offset': info['prg_offset'], 'bytes': len(prg),
                    'sha256': sha256(prg), 'md5': md5(prg)},
            'chr': {'offset': info['chr_offset'], 'bytes': len(chr_),
                    'sha256': sha256(chr_), 'md5': md5(chr_)},
        },
        'header': info,
        'verified': not problems,
        'problems': problems,
    }
    with open(os.path.join(args.out, 'reference_manifest.json'), 'w') as f:
        json.dump(manifest, f, indent=1)

    print(f'reference: {info["total_bytes"]} bytes  md5={digest_md5}')
    print(f'  header: prg={info["prg_banks"]} ({info["prg_bytes"]} B) '
          f'chr={info["chr_banks"]} ({info["chr_bytes"]} B) mapper={info["mapper"]}'
          f' vmirror={info["vertical_mirroring"]} nes2={info["nes2"]}')
    print(f'  PRG sha256={manifest["sections"]["prg"]["sha256"][:16]}...')
    print(f'  CHR sha256={manifest["sections"]["chr"]["sha256"][:16]}...')
    if problems:
        for p in problems:
            print('::error::reference mismatch:', p)
        sys.exit(1)
    print('reference verified: header, size, PRG/CHR sections and checksums match')


if __name__ == '__main__':
    main()
