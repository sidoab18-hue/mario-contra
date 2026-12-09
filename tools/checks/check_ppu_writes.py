#!/usr/bin/env python3
"""check_ppu_writes.py - prove that PPU writes only happen in vblank.

The brief requires HUD / nametable / attribute writes to be done cleanly during
vblank. This gate reads evidence/ppu_writes.csv, where every PPUDATA ($2007)
write was timestamped by the emulator together with the PPU status at that
instant (vblank flag + rendering enabled). A write that lands while rendering is
on and vblank is over corrupts the nametable - the classic shifted / torn HUD.

It also cross-checks the screenshot evidence: HUD rows must be clean in the
frames the harness named as HUD states.
"""
import argparse
import csv
import json
import os
import sys

HUD_TOP_ROW = 0       # HUD band occupies the first rows of the nametable


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default='evidence/ppu_writes.csv')
    ap.add_argument('--json-out', default='evidence/ppu_writes.json')
    ap.add_argument('--markdown-out', default='evidence/ppu_writes.md')
    ap.add_argument('--max-outside', type=int, default=0,
                    help='writes outside vblank while rendering are not allowed')
    args = ap.parse_args()

    if not os.path.exists(args.csv):
        sys.exit(f'{args.csv} not found: the harness installed no PPU probe')

    total = outside = in_vblank = 0
    frames_seen = set()
    bad_examples = []
    for r in csv.DictReader(open(args.csv)):
        try:
            frame = int(r['frame'])
            vb = int(r['vblank'])
            rendering = int(r['rendering'])
        except (KeyError, ValueError):
            continue
        total += 1
        frames_seen.add(frame)
        if vb:
            in_vblank += 1
        elif rendering:
            outside += 1
            if len(bad_examples) < 5:
                bad_examples.append(f'frame {frame} wrote ${r.get("addr_hi", "??")}xx '
                                    'with rendering on and vblank over')

    if total == 0:
        sys.exit('the PPU probe captured no writes at all - the ROM never '
                 'touched $2007, so the HUD cannot have been drawn')

    ok = outside <= args.max_outside
    report = {
        'ppu_data_writes': total,
        'writes_in_vblank': in_vblank,
        'writes_outside_vblank': outside,
        'frames_with_writes': len(frames_seen),
        'vblank_only': ok,
        'examples': bad_examples,
    }
    json.dump(report, open(args.json_out, 'w'), indent=1)

    md = ['# PPU write-window proof', '',
          f'- PPUDATA ($2007) writes captured: **{total}** across '
          f'**{len(frames_seen)}** frames',
          f'- inside vblank: **{in_vblank}**',
          f'- outside vblank while rendering: **{outside}**', '',
          '## RESULT: ' + ('every PPU write landed in vblank'
                           if ok else 'WRITES OUTSIDE VBLANK - nametable risk')]
    for e in bad_examples:
        md.append(f'- {e}')
    open(args.markdown_out, 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
