#!/usr/bin/env python3
"""
apu_wav.py - synthesise WAV audio from the *real* APU register trace.

The trace comes from inside the emulator (tools/emu/run_proof.lua logs every
write to $4000-$4013 with its frame number), so the WAV is derived from what
the ROM actually did on the 2A03, not from a re-implementation.

Usage:
  python3 tools/emu/apu_wav.py --trace evidence/apu_trace.csv \
      --wav evidence/audio/apu_full.wav \
      [--start-frame N --end-frame M --out-segment evidence/audio/pump.wav]

Outputs an 8-bit mono 44.1 kHz WAV (plus optional per-weapon segments).
Also writes evidence/audio/apu_events.json summarising detected events.
"""
import argparse
import json
import math
import os
import struct
import wave

CPU_HZ = 1789773.0
FPS = 60.0988
SR = 44100


def apu_tables():
    length = [10, 254, 20, 2, 40, 4, 80, 6, 160, 8, 60, 10, 14, 12, 26, 14,
              12, 16, 24, 18, 48, 20, 96, 22, 192, 24, 72, 26, 16, 28, 32, 30]
    noise = [4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068]
    return length, noise


LEN, NOISE = apu_tables()
DUTY = [[0, 1, 0, 0, 0, 0, 0, 0],
        [0, 1, 1, 0, 0, 0, 0, 0],
        [0, 1, 1, 1, 1, 0, 0, 0],
        [1, 0, 0, 1, 1, 1, 1, 1]]  # duty 3 approximated by inverted 25%


class Pulse:
    def __init__(self):
        self.vol = 0
        self.duty = 2
        self.constant = False
        self.lo = 0
        self.hi = 0
        self.timer = 0
        self.phase = 0.0

    def write(self, reg, v):
        if reg == 0:
            self.vol = v & 0x0F
            self.constant = bool(v & 0x10)
            self.duty = (v >> 6) & 3
        elif reg == 2:
            self.lo = v
        elif reg == 3:
            self.hi = v
            self.timer = 0

    def period(self):
        t = ((self.hi & 7) << 8) | self.lo
        return (t + 1) * 2 / CPU_HZ if t > 7 else 0.0

    def sample(self, dt, length_counter):
        p = self.period()
        if p <= 0 or not length_counter:
            return 0.0
        self.phase = (self.phase + dt / p) % 1.0
        v = 1.0 if DUTY[self.duty][int(self.phase * 8) % 8] else 0.0
        amp = self.vol / 15.0 if self.constant else (self.vol / 15.0) * min(1.0, length_counter / 15.0)
        return (v * 2 - 1) * amp


class Noise:
    def __init__(self):
        self.vol = 0
        self.constant = False
        self.period_idx = 4
        self.hi = 0
        self.phase = 0.0
        self.reg = 1
        self.lfsr = 1

    def write(self, reg, v):
        if reg == 12:
            self.vol = v & 0x0F
            self.constant = bool(v & 0x10)
        elif reg == 14:
            self.period_idx = v & 0x0F
            self.reg = 0 if v & 0x80 else 1
        elif reg == 15:
            self.hi = v & 0x07
            self.lfsr = 1

    def sample(self, dt, length_counter):
        if not length_counter:
            return 0.0
        p = NOISE[self.period_idx] / CPU_HZ
        if p <= 0:
            return 0.0
        n = int(dt / p) + 1
        bit = 1 if self.reg else 6
        for _ in range(n):
            fb = (self.lfsr ^ (self.lfsr >> bit)) & 1
            self.lfsr = (self.lfsr >> 1) | (fb << 14)
        v = 1.0 if (self.lfsr & 1) else 0.0
        amp = self.vol / 15.0 if self.constant else (self.vol / 15.0) * min(1.0, length_counter / 15.0)
        return (v * 2 - 1) * amp


class Triangle:
    def __init__(self):
        self.lo = 0
        self.hi = 0
        self.counter = 0
        self.halt = False
        self.step = 0

    def write(self, reg, v):
        if reg == 8:
            self.halt = bool(v & 0x80)
        elif reg == 10:
            self.lo = v
        elif reg == 11:
            self.hi = v & 7
            self.counter = 0

    def sample(self, dt, length_counter):
        t = (self.hi << 8) | self.lo
        if t < 2 or (not length_counter and self.halt):
            return 0.0
        freq = CPU_HZ / (32.0 * (t + 1))
        self.step = (self.step + dt * freq * 32) % 32
        idx = int(self.step)
        v = abs(idx - 15.5) / 15.5
        return (v * 2 - 1) * 0.5


def parse_trace(path):
    """-> list of (frame, reg, value)"""
    ev = []
    with open(path) as fh:
        hdr = fh.readline()
        for line in fh:
            parts = line.strip().split(',')
            if len(parts) != 3:
                continue
            try:
                ev.append((int(parts[0]), int(parts[1]), int(parts[2])))
            except ValueError:
                continue
    ev.sort(key=lambda e: e[0])
    return ev


def render(events, f_start, f_end, path, detect=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    p1, p2, noise, tri = Pulse(), Pulse(), Noise(), Triangle()
    length = {1: 0, 2: 0, 3: 0, 4: 0}   # approximate length counters (frames)
    frames = list(range(f_start, f_end + 1))
    per_frame = [0.0] * len(frames)
    idx = 0
    out = []
    detected = []
    last_ammo_like = {}
    for fi, f in enumerate(frames):
        # apply all register writes belonging to this frame
        while idx < len(events) and events[idx][0] <= f:
            _, reg, v = events[idx]
            if reg in (0x4000, 0x4002, 0x4003):
                p1.write({0x4000: 0, 0x4002: 2, 0x4003: 3}[reg], v)
                if reg == 0x4000 and (v & 0x1F):
                    length[1] = LEN[(v >> 3) & 0x1F] if not (v & 0x20) else 120
                    if (v & 0x10) and (v & 0x0F):
                        detected.append({'frame': f, 'channel': 'pulse1', 'value': v})
            elif reg in (0x4004, 0x4006, 0x4007):
                p2.write({0x4004: 0, 0x4006: 2, 0x4007: 3}[reg], v)
                if reg == 0x4004 and (v & 0x1F):
                    length[2] = 120
                    if (v & 0x10) and (v & 0x0F):
                        detected.append({'frame': f, 'channel': 'pulse2', 'value': v})
            elif reg in (0x4008, 0x400A, 0x400B):
                tri.write({0x4008: 8, 0x400A: 10, 0x400B: 11}[reg], v)
                if reg == 0x400B and (v & 7):
                    length[4] = 400
            elif reg in (0x400C, 0x400E, 0x400F):
                noise.write({0x400C: 12, 0x400E: 14, 0x400F: 15}[reg], v)
                if reg == 0x400C and (v & 0x1F):
                    length[3] = 60
                    if (v & 0x10) and (v & 0X0F):
                        detected.append({'frame': f, 'channel': 'noise', 'value': v})
            idx += 1
        n = int(SR / FPS)
        dt = 1.0 / SR
        mix = 0.0
        peak = 0.0
        for _ in range(n):
            s = (p1.sample(dt, length[1]) * 0.35 + p2.sample(dt, length[2]) * 0.25
                 + noise.sample(dt, length[3]) * 0.30 + tri.sample(dt, length[4]) * 0.25)
            out.append(s)
            peak = max(peak, abs(s))
        # decay the approximate length counters (one frame each)
        for k in list(length):
            if length[k] > 0:
                length[k] -= 1
            elif k in (1, 2, 3):
                pass
        per_frame[fi] = peak
    # normalise to 8-bit
    top = max(0.001, max(abs(x) for x in out))
    scale = 110.0 / top
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        import struct as _struct
        w.writeframes(_struct.pack('<%dh' % len(out),
                      *[int(max(-32000, min(32000, x * scale * 250))) for x in out]))
    return per_frame, detected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trace', default='evidence/apu_trace.csv')
    ap.add_argument('--wav', default='evidence/audio/apu_full.wav')
    ap.add_argument('--segments', default='')
    ap.add_argument('--report', default='evidence/audio/apu_events.json')
    a = ap.parse_args()
    events = parse_trace(a.trace)
    if not events:
        raise SystemExit('empty APU trace')
    f_end = events[-1][0]
    peaks, detected = render(events, 0, f_end, a.wav)
    # loudness per frame -> find the segments of real sound
    loud = [i for i, p in enumerate(peaks) if p > 0.002]
    segments = []
    if loud:
        start = prev = loud[0]
        for i in loud[1:]:
            if i - prev > 8:
                segments.append((start, prev))
                start = i
            prev = i
        segments.append((start, prev))
    os.makedirs(os.path.dirname(os.path.abspath(a.report)), exist_ok=True)
    json.dump({'trace': a.trace, 'wav': a.wav, 'events': len(events),
               'sound_segments': segments, 'detected_onsets': detected[:200]},
              open(a.report, 'w'), indent=1)
    print(f'apu_wav: {len(events)} register writes, {len(segments)} sound segments -> {a.wav}')
    for s in segments[:12]:
        print(f'  segment frames {s[0]}..{s[1]}')
    if a.segments:
        # write every segment as its own wav so the CI can publish named clips
        os.makedirs(a.segments, exist_ok=True)
        for n, (s, e) in enumerate(segments[:24]):
            render(events, s, e + 2, os.path.join(a.segments, f'segment_{n:02d}_f{s}-{e}.wav'))


if __name__ == '__main__':
    main()
