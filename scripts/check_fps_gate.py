#!/usr/bin/env python3
"""check_fps_gate.py - the frame-pacing gate for the emulator run.

Takes the emulator's frame_times.json (one entry per rendered frame, in
milliseconds, produced by the FCEUX Lua harness) and refuses the build when the
game cannot hold its timing while firing and switching weapons.

The thresholds default to what the requirement asks for and can be tightened on
the command line by the workflow.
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
    args = parser.parse_args()

    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    samples = data.get("frame_times_ms", [])
    metrics = analyze_frame_times(samples)
    print(json.dumps(metrics, indent=2))

    if args.markdown_out:
        with open(args.markdown_out, "w", encoding="utf-8") as f:
            f.write("| metric | value | gate |\n|---|---|---|\n")
            f.write(f"| frames measured | {metrics['frames']} | - |\n")
            f.write(f"| avg fps | {metrics['avg_fps']} | >= {args.min_avg_fps} |\n")
            f.write(f"| 1% low fps | {metrics['one_pct_low_fps']} | >= {args.min_1pct_fps} |\n")
            f.write(f"| avg frame ms | {metrics['avg_frame_ms']} | - |\n")
            f.write(f"| 1% low frame ms | {metrics['one_pct_low_ms']} | - |\n")
            f.write(f"| worst frame ms | {metrics['max_frame_ms']} | <= {args.max_frame_ms} |\n")

    failures = []
    if metrics["avg_fps"] < args.min_avg_fps:
        failures.append(f"avg_fps {metrics['avg_fps']} < {args.min_avg_fps}")
    if metrics["one_pct_low_fps"] < args.min_1pct_fps:
        failures.append(f"1pct_low_fps {metrics['one_pct_low_fps']} < {args.min_1pct_fps}")
    if metrics["max_frame_ms"] > args.max_frame_ms:
        failures.append(f"max_frame_ms {metrics['max_frame_ms']} > {args.max_frame_ms}")

    if failures:
        print("FPS GATE FAILED:", "; ".join(failures), file=sys.stderr)
        return 1

    print("FPS GATE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
