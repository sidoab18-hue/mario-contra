#!/usr/bin/env python3
"""build_video.py - turn the emulator's per-frame PNGs into an MP4 with sound.

The frames come from the emulator itself (one PNG per rendered console frame),
so the video is a recording of the ROM running, not a re-render. The audio is the
WAV synthesised from the APU register trace of the same run, so picture and sound
are from the same session.
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='evidence/frames')
    ap.add_argument('--audio', default='evidence/audio/apu_full.wav')
    ap.add_argument('--out', default='evidence/video')
    ap.add_argument('--fps', type=float, default=60.0988)
    args = ap.parse_args()

    frames = sorted(glob.glob(os.path.join(args.frames, 'frame_*.png')))
    if len(frames) < 30:
        print(f'VIDEO FAIL: only {len(frames)} frames captured', file=sys.stderr)
        return 1
    os.makedirs(args.out, exist_ok=True)
    print(f'{len(frames)} frames from {args.frames}')

    cmd = [
        'ffmpeg', '-y', '-loglevel', 'error',
        '-framerate', f'{args.fps:.4f}',
        '-i', os.path.join(args.frames, 'frame_%04d.png'),
    ]
    have_audio = os.path.exists(args.audio) and os.path.getsize(args.audio) > 1024
    if have_audio:
        cmd += ['-i', args.audio]
    cmd += [
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18',
        '-vf', 'scale=1024:960:flags=neighbor',
    ]
    if have_audio:
        cmd += ['-c:a', 'aac', '-b:a', '128k', '-shortest']
    out = os.path.join(args.out, 'mario-contra-smb.mp4')
    cmd.append(out)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print('VIDEO FAIL: ffmpeg\n' + r.stderr[-3000:], file=sys.stderr)
        return 1

    # a short GIF of the weapon switching, for quick review
    gif = os.path.join(args.out, 'weapon-switch.gif')
    subprocess.run([
        'ffmpeg', '-y', '-loglevel', 'error',
        '-i', out, '-vf',
        'fps=12,scale=512:480:flags=neighbor,split[a][b];[a]palettegen[p];[b][p]paletteuse',
        '-ss', '3', '-t', '6', gif,
    ], capture_output=True, text=True)

    for p in (out, gif):
        if os.path.exists(p):
            print(f'  {p}  {os.path.getsize(p)} bytes')
    return 0


if __name__ == '__main__':
    sys.exit(main())
