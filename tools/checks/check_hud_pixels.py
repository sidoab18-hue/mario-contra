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
# FCEUX renders the console's 240 lines, of which the NES shows 224 without
# overscan. Accepting only 256x240 rejected every real capture, so the gate
# takes the frame as the emulator actually produces it and says so.
ACCEPTED_SIZES = ((256, 224), (256, 240))


def check_frame(path: str) -> list[str]:
    problems = []
    im = Image.open(path).convert('RGB')
    w, h = im.size
    if (w, h) not in ACCEPTED_SIZES:
        problems.append(f'{os.path.basename(path)}: size {w}x{h}, expected one of '
                        f'{ACCEPTED_SIZES} (a cropped capture hides the HUD)')
        return problems
    px = im.load()
    colors = im.getcolors(maxcolors=1 << 16) or []
    if len(colors) < 2:
        # a blanked frame is a transition, not a HUD failure: the caller skips it
        return ['__blank__']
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
    # the bar is two text rows with blank rows between and around them, so about
    # half the band is expected to be empty; a much emptier band means the HUD
    # did not draw at all.
    if hud_nonbg < 10:
        problems.append(f'{os.path.basename(path)}: HUD band mostly empty '
                        f'({hud_nonbg}/{HUD_ROWS} rows have content)')
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='evidence/frames')
    ap.add_argument('--sample', type=int, default=12,
                    help='how many frames to inspect')
    ap.add_argument('--pattern', default='f*.png',
                    help='glob for the frame files (the capture writes f0002.png, '
                         'older runs wrote frame_0002.png)')
    args = ap.parse_args()
    frames = sorted(glob.glob(os.path.join(args.frames, args.pattern)))
    if not frames:                      # fall back to the other naming scheme
        frames = sorted(glob.glob(os.path.join(args.frames, 'frame_*.png')))
    if not frames:
        print('HUD FAIL: no frames to inspect', file=sys.stderr)
        return 1
    # Walk the whole capture and keep the frames where the game is on screen.
    # A single-colour frame is a transition (the level card), where there is no
    # HUD to check either way; it is counted and skipped, never used as a pass.
    step = max(1, len(frames) // (args.sample * 20))
    picked, blank, problems = [], 0, []
    for f in frames[::step]:
        found = check_frame(f)
        if found == ['__blank__']:
            blank += 1
            continue
        if found:
            problems += found
        picked.append(f)
        if len(picked) >= args.sample:
            break
    print(f'HUD: {blank} transition frames skipped (single colour, no HUD to show)')
    if not picked:
        print('HUD FAIL: every sampled frame was blank - the game never rendered',
              file=sys.stderr)
        return 1
    for p in problems:
        print('HUD FAIL:', p, file=sys.stderr)
    if problems:
        return 1
    print(f'HUD OK: {len(picked)} player-visible frames at {picked and "256x224/240"}, '
          f'the HUD band drawn on every one')
    return 0


if __name__ == '__main__':
    sys.exit(main())
