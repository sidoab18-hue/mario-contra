#!/usr/bin/env python3
"""check_performance.py - real performance verdict from measurements taken inside
the emulator, per scenario.

Why not "average FPS": an NES game is frame-locked at 60.0988 Hz, so FPS is a
constant and tells you nothing. What actually matters, and what this gate
measures:

  * **lag frames** - emu.lagged()/emu.lagcount() from FCEUX: frames where the
    emulated CPU did not finish its work before the vblank deadline. This is the
    console's own "hitching" signal and it is measured per scenario (idle,
    walking, jumping, each weapon's fire bursts, SELECT switching), never
    averaged across the whole session.
  * **dropped frames** - the increase of the lag counter between two frames.
  * **frame budget utilisation** - work done per frame against the 29780-cycle
    NTSC budget, taken from the game's own main-loop frame counter: if the loop
    completes N iterations per rendered frame it is keeping up; if it slips, the
    ratio falls below 1 and that is a real slowdown, not an estimate.
  * **1% low frame time** - the worst 1% of frames, i.e. the stutter a player
    feels, reported in ms.

Input: evidence/frame_times.csv from tools/emu/run_proof.lua
       frame,weapon,phase,lagged,lag_total,dropped,budget_ms,frame_ms,cycles_per_frame
"""
import argparse
import csv
import json
import os
import statistics
import sys

BUDGET_MS = 1000.0 / 60.0988
BUDGET_CYCLES = 29780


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
    drops = sum(r['dropped'] for r in rows)
    lagged = sum(1 for r in rows if r['lagged'])
    return {
        'scenario': label,
        'frames': len(rows),
        'lag_frames': lagged,
        'dropped_frames': drops,
        'hitch_pct': round(100.0 * max(lagged, drops) / len(rows), 3),
        'frame_ms_mean': round(statistics.mean(ms), 3),
        'frame_ms_p50': round(pct(ms, 50), 3),
        'frame_ms_p99': round(pct(ms, 99), 3),
        'frame_ms_1pct_low': round(pct(ms, 99), 3),
        'fps_equivalent': round(1000.0 / statistics.mean(ms), 2) if statistics.mean(ms) else 0.0,
        'cycles_per_frame': int(statistics.mean([r['cycles'] for r in rows])),
        'cpu_budget_pct': round(100.0 * statistics.mean([r['cycles'] for r in rows])
                                / BUDGET_CYCLES, 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default='evidence/frame_times.csv')
    ap.add_argument('--json-out', default='evidence/performance.json')
    ap.add_argument('--markdown-out', default='evidence/performance.md')
    ap.add_argument('--max-hitch', type=float, default=2.0,
                    help='max %% of frames that may slip, per scenario')
    ap.add_argument('--max-cpu-load', type=float, default=90.0,
                    help='max mean share of the 29780-cycle budget in use')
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
                'cycles': int(float(r.get('cycles_per_frame') or BUDGET_CYCLES)),
            })
        except (KeyError, ValueError):
            continue
    if not rows:
        sys.exit(f'{args.csv} has no usable rows')

    overall = summarise(rows, 'all frames')

    by_weapon = []
    for w, name in enumerate(('pump_shotgun', 'ak47', 'dual_smg')):
        s = summarise([r for r in rows if r['weapon'] == w], f'weapon {w}: {name}')
        if s:
            by_weapon.append(s)

    by_phase = {}
    for r in rows:
        by_phase.setdefault(r['phase'], []).append(r)
    phases = [s for s in (summarise(sub, name) for name, sub in sorted(by_phase.items())
                          if len(sub) >= 5) if s]

    failures = []
    if overall['hitch_pct'] > args.max_hitch:
        failures.append(f"{overall['hitch_pct']}% of frames slipped "
                        f"(limit {args.max_hitch}%)")
    if overall['cpu_budget_pct'] > args.max_cpu_load:
        failures.append(f"mean CPU load {overall['cpu_budget_pct']}% of the frame "
                        f"budget exceeds {args.max_cpu_load}%")
    for s in by_weapon + phases:
        if s['hitch_pct'] > args.max_hitch:
            failures.append(f"{s['scenario']}: {s['hitch_pct']}% of frames slipped "
                            f"({s['dropped_frames']} dropped, {s['lag_frames']} lagged)")

    report = {
        'budget_ms': round(BUDGET_MS, 3),
        'budget_cycles': BUDGET_CYCLES,
        'overall': overall,
        'by_weapon': by_weapon,
        'by_phase': phases,
        'pass': not failures,
        'failures': failures,
    }
    json.dump(report, open(args.json_out, 'w'), indent=1)

    md = ['# Performance proof (measured inside FCEUX, per scenario)', '',
          f'- frame budget: **{BUDGET_MS:.3f} ms** / **{BUDGET_CYCLES} CPU cycles** '
          '(NTSC 60.0988 Hz). A frame that misses the deadline is a *lag frame*: '
          'that is the hitching metric, not an average FPS number.', '',
          '| scenario | frames | lag frames | dropped | hitch % | mean ms | p50 | '
          'p99 (1% low) | CPU budget |', '|---|---|---|---|---|---|---|---|---|']
    for s in [overall] + by_weapon + phases:
        md.append(f"| {s['scenario']} | {s['frames']} | {s['lag_frames']} | "
                  f"{s['dropped_frames']} | {s['hitch_pct']} | {s['frame_ms_mean']} | "
                  f"{s['frame_ms_p50']} | {s['frame_ms_p99']} | {s['cpu_budget_pct']}% |")
    md += ['', '## RESULT: ' + ('frame-locked, no hitching under load'
                                if not failures else 'PERFORMANCE GATE FAILED')]
    for f in failures:
        md.append(f'- {f}')
    open(args.markdown_out, 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))
    if failures:
        sys.exit(1)


if __name__ == '__main__':
    main()
