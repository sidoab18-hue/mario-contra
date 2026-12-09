#!/usr/bin/env python3
"""build_video.py - turn the captured NES frames into a video that plays at the
real speed of the console.

The emulator writes one PNG per emulated frame (60 fps). Encoding them with
-framerate 30, or sampling every 3rd frame at 30 fps, plays the game at two or
three times its real speed, which is why the earlier clips looked wrong. This
script:

  * keeps the contiguous run of frames (the harness also saves one boot still
    before the settle, which would otherwise inject a 4-second freeze),
  * renumbers the run into a sequential pattern ffmpeg can read,
  * encodes at a true 60 fps with integer nearest-neighbour scaling so the 8-bit
    pixels stay square and crisp,
  * mixes the APU soundtrack synthesised from the emulator's register trace.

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
import tempfile


def ffmpeg_bin():
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:                                   # noqa: BLE001
        sys.exit('ffmpeg not found (install ffmpeg or pip install imageio-ffmpeg)')


def contiguous_run(files):
    """Longest run of frames whose captured indices increase by exactly 1."""
    nums = [int(re.search(r'(\d+)\.png$', f).group(1)) for f in files]
    best, cur = [], [0]
    for i in range(1, len(nums)):
        if nums[i] - nums[i - 1] == 1:
            cur.append(i)
        else:
            if len(cur) > len(best):
                best = cur
            cur = [i]
    if len(cur) > len(best):
        best = cur
    return [files[i] for i in best], [nums[i] for i in best]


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

    seq, idx = contiguous_run(files)
    if len(seq) != len(files):
        print(f'::warning::kept the contiguous run of {len(seq)} frames '
              f'(frames {idx[0]}..{idx[-1]}); the rest are boot stills')
    print(f'encoding {len(seq)} frames at {args.fps} fps '
          f'= {len(seq) / args.fps:.2f} s of gameplay')

    ff = ffmpeg_bin()
    os.makedirs(args.out, exist_ok=True)

    # ffmpeg reads a sequential pattern reliably; a glob on a sparse index
    # produces gaps (or a rejected input), so the run is staged by number
    # renumber ONLY when the captured index is not already a clean 0..n run;
    # renaming a 300-file run costs a copy per frame, and on the real capture
    # (240..539) it is pointless work
    first_num = int(re.search(r'(\d+)\.png$', seq[0]).group(1))
    if first_num == 0 and len(seq) == idx[-1] + 1:
        stage = None
        pattern = os.path.join(args.frames, 'frame_%04d.png')
        # ffmpeg needs the run to start at 0 for a %04d pattern
        if first_num != 0:
            stage = tempfile.mkdtemp(prefix='.nesframes_', dir=args.out)
            for i, f in enumerate(seq):
                shutil.copyfile(f, os.path.join(stage, f'f_{i:05d}.png'))
            pattern = os.path.join(stage, 'f_%05d.png')
    else:
        stage = tempfile.mkdtemp(prefix='.nesframes_', dir=args.out)
        for i, f in enumerate(seq):
            shutil.copyfile(f, os.path.join(stage, f'f_{i:05d}.png'))
        pattern = os.path.join(stage, 'f_%05d.png')

    vf = f'scale=iw*{args.scale}:ih*{args.scale}:flags=neighbor'
    common = ['-y', '-hide_banner', '-loglevel', 'error',
              '-framerate', str(args.fps),
              '-i', pattern]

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

    # the GIF is a convenience preview: cheap settings, and a failure must not
    # take down a run whose MP4s are already good
    gif = os.path.join(args.out, 'gameplay.gif')
    gif_run = subprocess.run(
        [ff, *common, '-vf', f'{vf},fps=20,scale=256:224:flags=neighbor,split[a][b];'
         '[a]palettegen[p];[b][p]paletteuse', '-loop', '0', gif],
        capture_output=True, text=True)
    if gif_run.returncode == 0 and os.path.getsize(gif) > 0:
        print('wrote', gif, os.path.getsize(gif), 'bytes')
    else:
        if os.path.exists(gif):
            os.remove(gif)
        print('::warning::GIF preview could not be built:',
              (gif_run.stderr or '').strip()[:200])
    if stage:
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == '__main__':
    main()
