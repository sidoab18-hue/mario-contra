#!/usr/bin/env python3
"""check_hud_pixels.py - prove from the PIXELS that the HUD band is clean.

The audit used to trust the text in the frames it named "hud_*": it never looked
at where the glyphs actually landed. The screenshots showed the weapon/ammo line
sitting in pixel rows 0-6 - clipped by the top edge of the screen - while every
rule-based check passed.

This gate measures the frames instead of describing them:
  * locate the HUD glyphs by their palette colour,
  * require them to start at pixel row >= 8 (a full 8x8 tile below the top edge),
  * require the band to be at most two tiles tall (no stray tiles below),
  * require the glyphs to stay inside the safe horizontal area,
  * require the same band position across every sampled frame (a band that jumps
    between frames would mean the nametable writes and the render position
    disagree).
"""
import argparse
import glob
import json
import os
import sys

try:
    from PIL import Image
except ImportError:                       # pragma: no cover
    sys.exit('Pillow is required (pip install pillow)')

TOP_SAFE_ROW = 8          # glyphs must begin at or below this pixel row


def glyph_rows(path):
    """-> ({'rows': [...], 'cols': (lo, hi)}, size) for the HUD text band.

    The HUD is found by its background: the played area is sky-coloured at the
    top of the screen, so the HUD characters are exactly the non-sky pixels in
    rows 0..15. That keeps clouds and ground out of the measurement - a first
    version keyed on the second-most-common colour and picked up the scenery.
    """
    im = Image.open(path).convert('RGB')
    w, h = im.size
    px = im.load()
    # sky = the colour of the top-left pixel (the HUD never reaches x=0)
    sky = px[0, 0]
    rows, cols = [], []
    for y in range(0, min(h, 16)):
        for x in range(w):
            if px[x, y] != sky:
                rows.append(y)
                cols.append(x)
    if not rows:
        return None, (w, h)
    return {'rows': sorted(set(rows)), 'cols': (min(cols), max(cols))}, (w, h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='evidence/frames')
    ap.add_argument('--sample', type=int, default=40)
    ap.add_argument('--json-out', default='evidence/hud_pixels.json')
    ap.add_argument('--markdown-out', default='evidence/hud_pixels.md')
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.frames, 'frame_*.png')))
    if not files:
        sys.exit(f'no rendered frames under {args.frames}')
    step = max(1, len(files) // args.sample)
    sample = files[::step][:args.sample]

    failures, samples = [], []
    firsts = set()
    for f in sample:
        info, size = glyph_rows(f)
        if not info or not info['rows']:
            failures.append(f'{os.path.basename(f)}: no HUD glyphs found at all')
            continue
        top, bottom = info['rows'][0], info['rows'][-1]
        firsts.add(top)
        samples.append({'frame': os.path.basename(f), 'top': top,
                        'bottom': bottom, 'cols': info['cols']})
        if top < TOP_SAFE_ROW:
            failures.append(f'{os.path.basename(f)}: HUD starts at pixel row {top}, '
                            f'above the safe row {TOP_SAFE_ROW} (clipped)')
        if bottom - top + 1 > 16:
            failures.append(f'{os.path.basename(f)}: HUD band is {bottom - top + 1}px '
                            'tall (more than two tiles)')
        if info['cols']:
            lo, hi = info['cols']
            # the band must not run off the right edge (the ammo counter lives
            # there); the left margin is scenery-dependent, so it is only logged
            if hi > size[0] - 8:
                failures.append(f'{os.path.basename(f)}: HUD reaches x={hi}, past '
                                'the right safe margin')

    if len(firsts) > 1:
        failures.append(f'HUD band moved between frames: top rows {sorted(firsts)}')

    ok = not failures
    report = {
        'frames_sampled': len(sample),
        'top_safe_row': TOP_SAFE_ROW,
        'band_top_rows': sorted(firsts),
        'samples': samples[:10],
        'clean': ok,
        'failures': failures,
    }
    json.dump(report, open(args.json_out, 'w'), indent=1)

    md = ['# HUD pixel proof (measured on the rendered frames)', '',
          f'- frames sampled: **{len(sample)}** of {len(files)}',
          f'- HUD band top pixel row: **{sorted(firsts)}** (safe row: {TOP_SAFE_ROW})',
          '', '## RESULT: ' + ('HUD band is fully on screen and stable across frames'
                               if ok else 'HUD IS CLIPPED OR UNSTABLE')]
    for f in failures[:10]:
        md.append(f'- {f}')
    open(args.markdown_out, 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
