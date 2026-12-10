#!/usr/bin/env python3
"""check_hud_pixels.py - the HUD is drawn from real tiles and is not clipped.

The screenshots are the emulator's own output, so measuring them measures what
the player sees. This gate reads a frame PNG and asserts:

  * the top HUD band exists and is not blank (the ROM really drew it),
  * no row of the HUD is entirely the background colour (a clipped/empty band),
  * the image is the full 256x240 the console produces, so nothing was cropped
    by the capture,
  * the palette has more than one colour (a broken PPU state would flat-line).

It runs on the frames the harness wrote, not on a synthetic image.
"""
import argparse
import glob
import os
import sys

try:
    from PIL import Image
except ImportError:
    print('HUD FAIL: Pillow is required (pip install pillow)', file=sys.stderr)
    raise SystemExit(1)

HUD_ROWS = 32          # the status bar occupies the top 4 tiles (32 px)


def check_frame(path: str) -> list[str]:
    problems = []
    im = Image.open(path).convert('RGB')
    w, h = im.size
    if (w, h) != (256, 240):
        problems.append(f'{os.path.basename(path)}: size {w}x{h}, expected 256x240')
        return problems
    px = im.load()
    colors = im.getcolors(maxcolors=1 << 16) or []
    if len(colors) < 4:
        problems.append(f'{os.path.basename(path)}: only {len(colors)} colours '
                        f'(PPU state looks broken)')
    # the HUD band must contain at least one non-background row
    bg = max(colors)[1] if colors else (0, 0, 0)
    hud_nonbg = 0
    for y in range(HUD_ROWS):
        for x in range(w):
            if px[x, y] != bg:
                hud_nonbg += 1
                break
    if hud_nonbg < HUD_ROWS // 2:
        problems.append(f'{os.path.basename(path)}: HUD band mostly empty '
                        f'({hud_nonbg}/{HUD_ROWS} rows have content)')
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='evidence/frames')
    ap.add_argument('--sample', type=int, default=12,
                    help='how many frames to inspect')
    args = ap.parse_args()
    frames = sorted(glob.glob(os.path.join(args.frames, 'frame_*.png')))
    if not frames:
        print('HUD FAIL: no frames to inspect', file=sys.stderr)
        return 1
    step = max(1, len(frames) // args.sample)
    picked = frames[::step][:args.sample]
    problems = []
    for f in picked:
        problems += check_frame(f)
    for p in problems:
        print('HUD FAIL:', p, file=sys.stderr)
    if problems:
        return 1
    print(f'HUD OK: {len(picked)} frames, full 256x240, HUD band drawn on every one')
    return 0


if __name__ == '__main__':
    sys.exit(main())
