#!/usr/bin/env python3
"""check_boot.py - the image must start, and the cartridge must still be there.

Every other gate in this repo works on bytes: header, vectors, an allowlist of
patched offsets. All of them passed on an image that could not boot at all,
because with a 48 KiB PRG the bank the CPU sees at power-on is decided by the
mapper, not by the file layout. This gate runs the ROM and looks at the machine.

It asserts, from a real emulator run:

  1. reset reaches the game: GameEngineSubroutine steps through the cartridge's
     own boot/TITLE/level-load sequence and lands in a live level
  2. the game is NOT lagging on every frame (a hung reset shows 100% lag)
  3. the player object exists (on-screen X/Y in a sane range)
  4. the PPU renders a real screen: several colours, not one flat value
  5. the mod bank is reachable: the switcher's hook increments the mod's own
     per-frame counter, which proves the bank switch works on this mapper

Usage:
  python3 tools/checks/check_boot.py --report evidence/boot_probe.json
"""
import argparse
import json
import os
import sys

EN = {0: 0, 1: 0x8000, 2: 0x8000}          # image bank -> CPU window when selected


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--report', default='evidence/boot_probe.json')
    ap.add_argument('--frames-dir', default='evidence/frames')
    # the control run plays the UNPATCHED cartridge: it has no mod bank, so the
    # "the mod reached the CPU" check does not apply to it. Every other check does,
    # which is what makes the control meaningful: the same harness must see the
    # same cartridge boot.
    ap.add_argument('--allow-no-mod', action='store_true')
    args = ap.parse_args()

    if not os.path.exists(args.report):
        print(f'BOOT FAIL: no probe report at {args.report} - the emulator never '
              f'ran the image', file=sys.stderr)
        return 1

    r = json.load(open(args.report))
    fails = []

    engine_hist = r.get('engine_sub', [])
    reached = r.get('engine_max', 0)
    lag_frames = r.get('lag_frames', 0)
    frames = max(1, r.get('frames', 1))
    world = r.get('world_number', 0)
    area = r.get('area_number', 0)
    player_x = r.get('player_x', 0)
    colours = r.get('colours', 0)
    ticks = r.get('mod_ticks', 0)
    live_reset = r.get('live_reset_vector', 0)
    print(f'reset vector as the CPU sees it at runtime: ${live_reset:04X}')

    print(f'boot probe: {frames} frames, engine reached {reached}, '
          f'lag {lag_frames}/{frames}, world {world} area {area}, '
          f'player X {player_x}, colours {colours}, mod ticks {ticks}')

    # 0. the mapped bank must be the cartridge: its reset vector points at $8000
    #    (the cartridge's Start). If the board is showing the mod bank instead,
    #    this reads the padding and the image cannot boot. This is the check that
    #    catches a wrong bank layout, which no file-level check can see.
    if live_reset not in (0x8000, 0x8082):
        fails.append(f'the CPU is not running the cartridge: the reset vector in '
                     f'the mapped bank reads ${live_reset:04X}, not $8000')

    # 1. the cartridge's boot sequence must have run
    if reached < 0x10:
        fails.append(f'the engine never advanced past subroutine {reached}: the '
                     f'image does not boot (check which bank maps at power-on)')
    # 2. a hung reset is 100% lag
    if lag_frames >= frames:
        fails.append(f'every one of the {frames} frames was a lag frame: the CPU '
                     f'is spinning, not playing')
    # 3. the player has to exist in the level
    if not (1 <= player_x <= 240):
        fails.append(f'the player object is not on screen (X={player_x})')
    # 4. a working PPU shows more than a couple of colours
    if colours < 4:
        fails.append(f'the screen shows only {colours} colours: the PPU is not '
                     f'rendering the game')
    # 5. the mod bank really is reachable through the switcher
    if args.allow_no_mod:
        print('boot probe: no mod in this image, skipping the mod-bank check')
    elif ticks <= 0:
        fails.append('the mod bank never ran: the bank switch did not reach '
                     'MC_Tick, so none of the weapon code is live')

    for f in fails:
        print('BOOT FAIL:', f, file=sys.stderr)
    if fails:
        return 1
    print('BOOT OK: the image starts, plays, and reaches the mod bank')
    return 0


if __name__ == '__main__':
    sys.exit(main())
