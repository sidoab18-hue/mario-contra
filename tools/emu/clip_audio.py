#!/usr/bin/env python3
"""clip_audio.py - cut named proof clips out of the APU render.

The emulator session (tools/emu/run_proof.lua) records the exact frame of
every fire and every weapon switch, the APU trace is rendered to one WAV,
and this tool slices that WAV at those frames so each proof clip is a
genuinely emulated APU event rather than a hand-made tone.

Usage:
  python3 tools/emu/clip_audio.py --report evidence/proof_report.json \
      --wav evidence/audio/apu_full.wav --out evidence/audio
"""
import argparse
import json
import os
import struct
import wave

FRAMES_PER_SEC = 60.0988
NAMES = {0: 'pump_shotgun', 1: 'ak47', 2: 'dual_smg'}


def read_wav(path):
    with wave.open(path, 'rb') as w:
        assert w.getnchannels() == 1, 'expected mono'
        assert w.getsampwidth() == 2, 'expected 16-bit'
        rate = w.getframerate()
        data = w.readframes(w.getnframes())
    return rate, list(struct.unpack('<%dh' % (len(data) // 2), data))


def write_wav(path, rate, samples):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack('<%dh' % len(samples), *samples))


def slice_frames(samples, rate, f0, f1):
    a = max(0, int(f0 / FRAMES_PER_SEC * rate))
    b = min(len(samples), int(f1 / FRAMES_PER_SEC * rate))
    return samples[a:b]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--report', default='evidence/proof_report.json')
    ap.add_argument('--wav', default='evidence/audio/apu_full.wav')
    ap.add_argument('--out', default='evidence/audio')
    a = ap.parse_args()

    report = json.load(open(a.report))
    rate, samples = read_wav(a.wav)
    os.makedirs(a.out, exist_ok=True)

    events = report.get('events', [])
    made = []
    # one clip per weapon: from 2 frames before the first shot to 45 frames after
    for w in (0, 1, 2):
        shots = [e['frame'] for e in events if e.get('event') == 'fire' and e.get('weapon') == w]
        if not shots:
            print('WARNING: no fire event for weapon %d' % w)
            continue
        f0, f1 = shots[0] - 2, shots[0] + 45
        clip = slice_frames(samples, rate, f0, f1)
        p = os.path.join(a.out, 'weapon_%s_fire.wav' % NAMES[w])
        write_wav(p, rate, clip)
        made.append((p, len(clip), shots[0]))

    switches = [e['frame'] for e in events if e.get('event') == 'switch']
    if switches:
        f0, f1 = switches[0] - 2, switches[0] + 40
        p = os.path.join(a.out, 'select_switch.wav')
        write_wav(p, rate, slice_frames(samples, rate, f0, f1))
        made.append((p, f1 - f0, switches[0]))

    # a wide clip around the first shot: recoil, HUD and body reaction on screen
    first = min([e['frame'] for e in events if e.get('event') == 'fire'] or [0])
    p = os.path.join(a.out, 'first_trigger.wav')
    write_wav(p, rate, slice_frames(samples, rate, first - 10, first + 60))
    made.append((p, 70, first))

    manifest = {'source_wav': a.wav, 'report': a.report, 'rate': rate,
                'frames_per_second': FRAMES_PER_SEC,
                'clips': [{'path': p, 'samples': n, 'start_frame': f} for p, n, f in made]}
    json.dump(manifest, open(os.path.join(a.out, 'clips.json'), 'w'), indent=1)
    for p, n, f in made:
        print('clip %-46s %6d samples  start frame %d' % (os.path.basename(p), n, f))
    print('clip_audio: %d clips in %s' % (len(made), a.out))


if __name__ == '__main__':
    main()
