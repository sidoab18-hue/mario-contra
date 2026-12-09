#!/usr/bin/env python3
"""build_video.py - turn the captured NES frames into a video that plays at the
real speed of the console.

The emulator writes one PNG per emulated frame (60 fps). Naively encoding them
with -framerate 30 (or sampling every 3rd frame at 30 fps) plays the game at
half or triple speed; this script pins the timing to the capture and scales with
nearest-neighbour so the 8-bit pixels stay square and crisp.

  python3 tools/checks/build_video.py --frames evidence/frames \
      --audio evidence/audio/apu_full.wav --out evidence/video
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys


def ffmpeg_bin():
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:                                  # noqa: BLE001
        sys.exit('ffmpeg not found (install ffmpeg or pip install imageio-ffmpeg)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='evidence/frames')
    ap.add_argument('--audio', default='evidence/audio/apu_full.wav')
    ap.add_argument('--out', default='evidence/video')
    ap.add_argument('--fps', type=int, default=60, help='NES frames per second')
    ap.add_argument('--scale', type=int, default=4, help='integer upscale factor')
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.frames, 'frame_*.png')))
    if not files:
        sys.exit(f'no frames in {args.frames}')
    nums = [int(re.search(r'(\d+)\.png$', f).group(1)) for f in files]
    deltas = {b - a for a, b in zip(nums, nums[1:])}
    print(f'{len(files)} frames, index deltas {sorted(deltas)}')
    if len(deltas) > 1 or (deltas and deltas != {1}):
        print('::warning::the frame index is not continuous: the video timing '
              'cannot match the console exactly')

    ff = ffmpeg_bin()
    os.makedirs(args.out, exist_ok=True)
    vf = f'scale=iw*{args.scale}:ih*{args.scale}:flags=neighbor'
    common = ['-y', '-hide_banner', '-loglevel', 'error',
              '-framerate', str(args.fps), '-pattern_type glob',
              '-i', os.path.join(args.frames, 'frame_*.png')]

    silent = os.path.join(args.out, 'gameplay.mp4')
    subprocess.run([ff, *common, '-vf', vf, '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', '-crf', '18',
                    '-movflags', '+faststart', silent], check=True)
    print('wrote', silent, os.path.getsize(silent), 'bytes')

    if os.path.exists(args.audio):
        with_sound = os.path.join(args.out, 'gameplay_with_apu.mp4')
        subprocess.run([ff, *common, '-i', args.audio, '-vf', vf,
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18',
                        '-c:a', 'aac', '-b:a', '160k', '-shortest',
                        '-movflags', '+faststart', with_sound], check=True)
        print('wrote', with_sound, os.path.getsize(with_sound), 'bytes')
    else:
        print('no APU audio found, skipping the soundtrack mix')

    gif = os.path.join(args.out, 'gameplay.gif')
    subprocess.run([ff, *common, '-vf', f'{vf},fps=20,split[a][b];[a]palettegen[p];'
                    '[b][p]paletteuse', '-loop', '0', gif], check=True)
    print('wrote', gif, os.path.getsize(gif), 'bytes')


if __name__ == '__main__':
    main()
