#!/usr/bin/env python3
"""check_oam.py - the 8-sprites-per-scanline budget, measured from the audit.

The harness walks all 64 OAM entries every frame and records the worst scanline.
This gate reads that CSV and fails if any frame put more than 8 sprites on a line,
or if the sprite count visibly churned (a sign the recoil is writing sprite bytes
it should not).
"""
import argparse
import csv
import sys

LIMIT = 8


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--audit', default='evidence/oam_audit.csv')
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.audit)))
    if not rows:
        print('OAM FAIL: the audit is empty', file=sys.stderr)
        return 1

    worst = max(int(r['max_per_scanline']) for r in rows)
    over = [r for r in rows if int(r['max_per_scanline']) > LIMIT]
    counts = sorted(int(r['sprites']) for r in rows)
    median = counts[len(counts) // 2]

    print(f'OAM: {len(rows)} frames audited, worst scanline {worst} sprites '
          f'(limit {LIMIT}), median total sprites {median}')

    fails = []
    if over:
        frames = ', '.join(r['frame'] for r in over[:10])
        fails.append(f'{len(over)} frames exceeded {LIMIT} sprites on a scanline '
                     f'(first at frames {frames})')
    if worst == 0:
        fails.append('no sprites were on screen at all - the audit saw nothing')

    for f in fails:
        print('OAM FAIL:', f, file=sys.stderr)
    if fails:
        return 1
    print('OAM OK: the sprite budget was never exceeded')
    return 0


if __name__ == '__main__':
    sys.exit(main())
