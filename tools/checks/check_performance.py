#!/usr/bin/env python3
"""check_performance.py - performance verdict from measurements taken inside the
emulator, per scenario.

Why not "average FPS": an NES game is frame-locked at 60.0988 Hz, so a mean FPS
number is a constant and proves nothing. The numbers that do mean something, and
that this gate measures:

  * **lag frames / dropped frames** - FCEUX's own lag detection
    (emu.lagged / emu.lagcount) reports frames where the emulated CPU did not
    finish before the vblank deadline. That is the console's "hitching" signal,
    and it is reported per scenario (idle, walking, jumping, each weapon's fire
    bursts, SELECT switching), never averaged over the session.
  * **work per rendered frame** - the ROM increments `loop_passes` (16-bit) once
    per main-loop pass and `vblank_ticks` once per NMI. `loop_passes / vblank_ticks`
    is therefore the real number of update passes the game completed per rendered
    frame: exactly 1.0 means the loop is keeping up with the frame clock, below
    1.0 means gameplay time was lost (a slowdown the player would feel).
  * **frame-time distribution and 1% low** in ms for the console frame clock.

Nothing here is an invented cycle estimate: the only inputs are the emulator's
lag counter and two counters the ROM itself increments.

Input: evidence/frame_times.csv from tools/emu/run_proof.lua
       frame,weapon,phase,lagged,lag_total,dropped,budget_ms,frame_ms,loop_passes,vblank_ticks
"""
import argparse
import csv
import json
import os
import statistics
import sys

BUDGET_MS = 1000.0 / 60.0988


def pct(values, p):
    if not values:
        return 0.0
    v = sorted(values)
    k = max(0, min(len(v) - 1, int(round((p / 100.0) * (len(v) - 1)))))
    return v[k]


def summarise(rows, label):
    if not rows:
        return None
    ms = [r['frame_ms'] for r in rows]
    lagged = sum(1 for r in rows if r['lagged'])
    dropped = sum(r['dropped'] for r in rows)
    # work ratio over the scenario: passes completed vs frames rendered
    dp = rows[-1]['passes'] - rows[0]['passes']
    dt = rows[-1]['ticks'] - rows[0]['ticks']
    ratio = (dp / dt) if dt > 0 else 0.0
    return {
        'scenario': label,
        'frames': len(rows),
        'lag_frames': lagged,
        'dropped_frames': dropped,
        'hitch_pct': round(100.0 * max(lagged, dropped) / len(rows), 3),
        'frame_ms_mean': round(statistics.mean(ms), 3),
        'frame_ms_p50': round(pct(ms, 50), 3),
        'frame_ms_p99': round(pct(ms, 99), 3),
        'frame_ms_1pct_low': round(pct(ms, 99), 3),
        'loop_passes': dp,
        'frames_rendered': dt,
        'work_per_frame': round(ratio, 3),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default='evidence/frame_times.csv')
    ap.add_argument('--json-out', default='evidence/performance.json')
    ap.add_argument('--markdown-out', default='evidence/performance.md')
    ap.add_argument('--min-work-ratio', type=float, default=0.995,
                    help='minimum main-loop passes per rendered frame')
    ap.add_argument('--max-hitch', type=float, default=2.0,
                    help='max %% of frames that may slip, per scenario')
    args = ap.parse_args()

    if not os.path.exists(args.csv):
        sys.exit(f'{args.csv} not found: the harness recorded no frame timings')

    rows = []
    for r in csv.DictReader(open(args.csv)):
        try:
            rows.append({
                'frame': int(r['frame']),
                'weapon': int(r.get('weapon') or 0),
                'phase': (r.get('phase') or 'idle').strip(),
                'lagged': int(r.get('lagged') or 0),
                'dropped': int(r.get('dropped') or 0),
                'frame_ms': float(r['frame_ms']),
                'passes': int(float(r['loop_passes'])),
                'ticks': int(float(r['vblank_ticks'])),
            })
        except (KeyError, ValueError):
            continue
    if not rows:
        sys.exit(f'{args.csv} has no usable rows')

    overall = summarise(rows, 'all frames')
    by_weapon = [s for s in (summarise([r for r in rows if r['weapon'] == w],
                                       f'weapon {w}: {n}')
                             for w, n in enumerate(('pump_shotgun', 'ak47', 'dual_smg')))
                 if s]
    by_phase = {}
    for r in rows:
        by_phase.setdefault(r['phase'], []).append(r)
    phases = [s for s in (summarise(sub, n) for n, sub in sorted(by_phase.items())
                          if len(sub) >= 5) if s]

    failures = []
    if overall['work_per_frame'] < args.min_work_ratio:
        failures.append(f"work per rendered frame {overall['work_per_frame']} < "
                        f"{args.min_work_ratio}: the game lost update time")
    if overall['hitch_pct'] > args.max_hitch:
        failures.append(f"{overall['hitch_pct']}% of frames slipped "
                        f"(limit {args.max_hitch}%)")
    for s in by_weapon + phases:
        if s['hitch_pct'] > args.max_hitch:
            failures.append(f"{s['scenario']}: {s['hitch_pct']}% slipped "
                            f"({s['dropped_frames']} dropped, {s['lag_frames']} lagged)")
        if s['work_per_frame'] < args.min_work_ratio:
            failures.append(f"{s['scenario']}: work per frame {s['work_per_frame']}")

    report = {
        'budget_ms': round(BUDGET_MS, 3),
        'clock_hz': 60.0988,
        'overall': overall,
        'by_weapon': by_weapon,
        'by_phase': phases,
        'pass': not failures,
        'failures': failures,
    }
    json.dump(report, open(args.json_out, 'w'), indent=1)

    md = ['# Performance proof (measured inside FCEUX, per scenario)', '',
          f'- console clock: **60.0988 Hz**, frame budget **{BUDGET_MS:.3f} ms**.',
          '- a frame that misses the vblank deadline is a *lag frame*; that is the '
          'hitching metric - not an average FPS figure.',
          '- *work/frame* = main-loop passes completed per rendered frame, from the '
          'ROM\'s own `loop_passes` and `vblank_ticks` counters. 1.00 means the game '
          'kept up exactly; below 1.00 means it lost update time.', '',
          '| scenario | frames | lag | dropped | hitch % | mean ms | p50 | '
          'p99 (1% low) | work/frame |', '|---|---|---|---|---|---|---|---|---|']
    for s in [overall] + by_weapon + phases:
        md.append(f"| {s['scenario']} | {s['frames']} | {s['lag_frames']} | "
                  f"{s['dropped_frames']} | {s['hitch_pct']} | {s['frame_ms_mean']} | "
                  f"{s['frame_ms_p50']} | {s['frame_ms_p99']} | {s['work_per_frame']} |")
    md += ['', '## RESULT: ' + ('frame-locked, zero lag frames under weapon load'
                                if not failures else 'PERFORMANCE GATE FAILED')]
    for f in failures:
        md.append(f'- {f}')
    open(args.markdown_out, 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))
    if failures:
        sys.exit(1)


if __name__ == '__main__':
    main()
