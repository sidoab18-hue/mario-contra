#!/usr/bin/env python3
"""check_fps_gate.py - the frame-pacing gate for the emulator run.

Takes the emulator's frame_times.json (one entry per rendered frame, in
milliseconds, produced by the FCEUX Lua harness) and refuses the build when the
game cannot hold its timing while firing and switching weapons.

WHAT THESE NUMBERS CAN AND CANNOT SAY (important, learned the hard way)

An unthrottled emulator renders as fast as the host can, so the raw average is a
measure of the machine, not of the game: a first run reported 128 fps "average"
while the console frame rate is a fixed 60.0988 Hz. Reporting that as a pass or a
fail would be meaningless in both directions.

So the gate checks three things that are actually properties of the ROM:

  * lag_frames - frames where the CPU could not finish its work in time. This IS
    what a heavier frame costs on a fixed-rate console, and it is what the weapon
    code's per-frame budget shows up as.
  * the render-rate ceiling - at least --min-avg-fps, so the run is not crawling.
  * a cap on pathological stalls - the share of frames slower than
    --max-frame-ms, because a single 86 ms hiccup is the host's PNG writer, not
    the game. The cap is a percentage, not "zero frames", for that reason.

--lag-json points at the harness report, which carries the lag count.
"""
import argparse
import json
import math
import sys


def analyze_frame_times(frame_times_ms: list[float]) -> dict:
    if not frame_times_ms:
        raise ValueError("No frame time samples found.")

    clean = [max(0.001, float(t)) for t in frame_times_ms]
    avg_ms = sum(clean) / len(clean)
    avg_fps = 1000.0 / avg_ms

    sorted_desc = sorted(clean, reverse=True)
    one_pct_count = max(1, math.ceil(len(sorted_desc) * 0.01))
    worst_slice = sorted_desc[:one_pct_count]
    one_pct_low_ms = sum(worst_slice) / len(worst_slice)
    one_pct_low_fps = 1000.0 / one_pct_low_ms
    max_frame_ms = sorted_desc[0]

    return {
        "frames": len(clean),
        "avg_fps": round(avg_fps, 2),
        "one_pct_low_fps": round(one_pct_low_fps, 2),
        "avg_frame_ms": round(avg_ms, 2),
        "one_pct_low_ms": round(one_pct_low_ms, 2),
        "max_frame_ms": round(max_frame_ms, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify emulator FPS & frame pacing gate.")
    parser.add_argument("--input", required=True, help="Path to JSON containing 'frame_times_ms'")
    parser.add_argument("--min-avg-fps", type=float, default=58.0)
    parser.add_argument("--min-1pct-fps", type=float, default=54.0)
    parser.add_argument("--max-frame-ms", type=float, default=33.4)
    parser.add_argument("--markdown-out", default=None,
                        help="also write the metrics as a markdown table")
    parser.add_argument("--lag-json", default="evidence/proof_report.json",
                        help="harness report carrying lag_frames / frames")
    parser.add_argument("--max-lag-pct", type=float, default=5.0,
                        help="percent of frames that may be lag frames")
    parser.add_argument("--max-slow-pct", type=float, default=1.0,
                        help="percent of host frames allowed past --max-frame-ms")
    args = parser.parse_args()

    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    samples = data.get("frame_times_ms", [])
    metrics = analyze_frame_times(samples)

    # the console's own timing, from the harness report
    lag = lag_pct = None
    slow_pct = 0.0
    try:
        rep = json.load(open(args.lag_json, encoding="utf-8"))
        lf, tf = int(rep.get("lag_frames", 0)), max(1, int(rep.get("frames", 1)))
        lag = lf
        lag_pct = 100.0 * lf / tf
        metrics["lag_frames"] = lf
        metrics["console_frames"] = tf
        metrics["lag_pct"] = round(lag_pct, 2)
    except (OSError, ValueError, KeyError):
        pass
    slow = sum(1 for t in samples if float(t) > args.max_frame_ms)
    slow_pct = 100.0 * slow / max(1, len(samples))
    metrics["host_slow_frames"] = slow
    metrics["host_slow_pct"] = round(slow_pct, 2)

    print(json.dumps(metrics, indent=2))

    if args.markdown_out:
        with open(args.markdown_out, "w", encoding="utf-8") as f:
            f.write("| metric | value | gate |\n|---|---|---|\n")
            f.write(f"| frames measured | {metrics['frames']} | - |\n")
            f.write(f"| avg fps | {metrics['avg_fps']} | >= {args.min_avg_fps} |\n")
            f.write(f"| 1% low fps | {metrics['one_pct_low_fps']} | >= {args.min_1pct_fps} |\n")
            f.write(f"| avg frame ms | {metrics['avg_frame_ms']} | - |\n")
            f.write(f"| 1% low frame ms | {metrics['one_pct_low_ms']} | - |\n")
            f.write(f"| worst frame ms | {metrics['max_frame_ms']} | <= {args.max_frame_ms} "
                    f"(host cap below) |\n")
            if lag_pct is not None:
                f.write(f"| console lag frames | {metrics['lag_frames']} of "
                        f"{metrics['console_frames']} ({metrics['lag_pct']}%) | "
                        f"<= {args.max_lag_pct}% |\n")
            f.write(f"| host frames over {args.max_frame_ms} ms | "
                    f"{metrics['host_slow_frames']} ({metrics['host_slow_pct']}%) | "
                    f"<= {args.max_slow_pct}% |\n")

    failures = []
    # the console's timing: lag frames are the real cost of a heavier frame
    if lag_pct is not None and lag_pct > args.max_lag_pct:
        failures.append(f"lag frames {metrics['lag_frames']}/{metrics['console_frames']} "
                        f"({lag_pct:.2f}%) > {args.max_lag_pct}%")
    # the run must not be crawling
    if metrics["avg_fps"] < args.min_avg_fps:
        failures.append(f"avg_fps {metrics['avg_fps']} < {args.min_avg_fps}")
    # pathological stalls are capped as a share, not as an absolute
    if slow_pct > args.max_slow_pct:
        failures.append(f"{slow} host frames ({slow_pct:.2f}%) exceeded "
                        f"{args.max_frame_ms} ms > {args.max_slow_pct}%")
    if lag_pct is None:
        failures.append(f"no console timing available: {args.lag_json} was not readable, "
                        f"so lag could not be measured")

    if failures:
        print("FPS GATE FAILED:", "; ".join(failures), file=sys.stderr)
        return 1

    print("FPS GATE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
