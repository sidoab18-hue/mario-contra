#!/usr/bin/env python3
"""check_reference_conformance.py - compare the built ROM against the reference
contract (Super Mario Bros. (World).nes, NROM-256) and say, field by field, what
matches and what is deliberately different.

This is the honest form of "build on the reference": the cartridge geometry,
header semantics and PPU conventions have to match the reference, while the PRG
and CHR payloads are this project's own engine, weapons, HUD and level - so they
must NOT be byte-identical, and the report proves they are not.

  python3 tools/checks/check_reference_conformance.py \
      --reference build/reference/reference.nes --rom build/mario-contra.nes
"""
import argparse
import hashlib
import json
import os
import sys


def parse_ines(path):
    data = open(path, 'rb').read()
    if data[:4] != b'NES\x1a':
        raise SystemExit(f'{path} is not an iNES file')
    prg = data[4] * 16384
    chr_ = data[5] * 8192
    return {
        'path': path,
        'bytes': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
        'md5': hashlib.md5(data).hexdigest(),
        'prg_banks': data[4], 'chr_banks': data[5],
        'prg_bytes': prg, 'chr_bytes': chr_,
        'mapper': (data[6] >> 4) | (data[7] & 0xF0),
        'vertical_mirroring': bool(data[6] & 1),
        'battery': bool(data[6] & 2),
        'four_screen': bool(data[6] & 8),
        'prg_sha256': hashlib.sha256(data[16:16 + prg]).hexdigest(),
        'chr_sha256': hashlib.sha256(data[16 + prg:]).hexdigest(),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reference', default='build/reference/reference.nes')
    ap.add_argument('--rom', default='build/mario-contra.nes')
    ap.add_argument('--json-out', default='evidence/reference_conformance.json')
    ap.add_argument('--markdown-out', default='evidence/reference_conformance.md')
    args = ap.parse_args()

    if not os.path.exists(args.reference):
        print('::warning::no reference ROM in the workspace: run '
              'tools/reference/fetch_reference.py first (conformance skipped)')
        sys.exit(0)

    ref, rom = parse_ines(args.reference), parse_ines(args.rom)

    # fields that MUST match the reference cartridge geometry
    contract = ['bytes', 'prg_banks', 'chr_banks', 'prg_bytes', 'chr_bytes',
                'mapper', 'vertical_mirroring', 'battery', 'four_screen']
    rows, failures = [], []
    for field in contract:
        same = ref[field] == rom[field]
        rows.append((field, ref[field], rom[field], 'match' if same else 'DIFFERENT'))
        if not same:
            failures.append(f'{field}: reference {ref[field]} vs rom {rom[field]}')

    # fields that MUST differ: the payload is our own engine + art + level
    payload = []
    for field in ('sha256', 'md5', 'prg_sha256', 'chr_sha256'):
        differs = ref[field] != rom[field]
        payload.append((field, ref[field][:16] + '...', rom[field][:16] + '...',
                        'own payload' if differs else 'IDENTICAL (unexpected)'))
        if not differs:
            failures.append(f'{field} is identical to the reference: the payload '
                            'must be this project\'s own code and art')

    report = {
        'reference': {k: ref[k] for k in contract + ['sha256', 'md5',
                                                     'prg_sha256', 'chr_sha256']},
        'rom': {k: rom[k] for k in contract + ['sha256', 'md5',
                                               'prg_sha256', 'chr_sha256']},
        'contract': [dict(zip(('field', 'reference', 'rom', 'result'), r))
                     for r in rows],
        'payload': [dict(zip(('field', 'reference', 'rom', 'result'), p))
                    for p in payload],
        'conformant': not failures,
        'failures': failures,
    }
    os.makedirs(os.path.dirname(args.json_out) or '.', exist_ok=True)
    json.dump(report, open(args.json_out, 'w'), indent=1)

    md = ['# Reference conformance (NROM-256 contract)', '',
          f'- reference: `{ref["path"]}` {ref["bytes"]} bytes '
          f'md5 `{ref["md5"]}`',
          f'- this ROM: `{rom["path"]}` {rom["bytes"]} bytes '
          f'md5 `{rom["md5"]}`', '',
          '## Cartridge geometry (must match)', '',
          '| field | reference | this ROM | result |', '|---|---|---|---|']
    for field, a, b, res in rows:
        md.append(f'| {field} | {a} | {b} | {res} |')
    md += ['', '## Payload (must be this project\'s own)', '',
           '| field | reference | this ROM | result |', '|---|---|---|---|']
    for field, a, b, res in payload:
        md.append(f'| {field} | {a} | {b} | {res} |')
    md.append('')
    md.append('## RESULT: ' + ('conformant' if not failures else 'NOT CONFORMANT'))
    for f in failures:
        md.append(f'- {f}')
    open(args.markdown_out, 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))
    if failures:
        for f in failures:
            print('::error::', f)
        sys.exit(1)


if __name__ == '__main__':
    main()
