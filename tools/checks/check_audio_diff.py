#!/usr/bin/env python3
"""Fail the build if the modded ROM's audio diverges from the original.

Both traces are produced by tools/emu/run_proof.lua (or apu_trace.py) under the
same scripted input, so a matching trace means the APU saw the same writes in
the same order - the only honest definition of "the sound did not change".

    frame,reg,val
    216,4000,191
    ...

Rows before --skip-frame are ignored: that is the boot/title sequence, where the
cartridge has not started playing the level yet.
"""
from __future__ import annotations

import argparse
import csv
import sys


def load(path: str, skip_frame: int) -> list[tuple[int, str, int]]:
    rows = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            frame = int(row["frame"])
            if frame < skip_frame:
                continue
            rows.append((frame, row["reg"].upper(), int(row["val"])))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--original", required=True)
    ap.add_argument("--modded", required=True)
    ap.add_argument("--skip-frame", type=int, default=200,
                    help="ignore boot/title writes before this frame")
    ap.add_argument("--report", default=None)
    args = ap.parse_args()

    orig = load(args.original, args.skip_frame)
    mod = load(args.modded, args.skip_frame)

    ok = orig == mod
    print(f"APU writes, original: {len(orig)}")
    print(f"APU writes, modded  : {len(mod)}")
    if not ok:
        for i, (a, b) in enumerate(zip(orig, mod)):
            if a != b:
                print(f"first difference at write {i}: {a} vs {b}", file=sys.stderr)
                break
        if len(orig) != len(mod):
            print(f"length differs by {len(mod) - len(orig)} writes", file=sys.stderr)
        print("AUDIO FAIL: the modded ROM does not produce the same sound", file=sys.stderr)
        return 1

    print("AUDIO OK: identical register writes, in the same order")
    if args.report:
        import json
        json.dump({"original_writes": len(orig), "modded_writes": len(mod),
                   "identical": True}, open(args.report, "w"), indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
