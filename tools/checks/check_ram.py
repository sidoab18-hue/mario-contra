#!/usr/bin/env python3
"""
check_ram.py - prove the bytes the mod writes in RAM are not used by the game.

The mod keeps its state in zero page at $47 (10 bytes, $47-$50). Zero page bytes
are precious in this ROM: every one that is referenced would silently corrupt
game state. This gate reads the disassembly, strips comments and data
directives, and fails if any address the mod claims is named or referenced by an
instruction.

Zero page is also where the engine's own scratch pointers live, so the check
additionally refuses any address below $10 (the 6502 zero-page indirect
pointers) and any address that another label owns.
"""
from __future__ import annotations

import argparse
import re
import sys

MOD_BASE = 0x47
MOD_BYTES = 10


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default='src/smb.asm')
    ap.add_argument('--base', type=lambda s: int(s, 0), default=MOD_BASE)
    ap.add_argument('--count', type=int, default=MOD_BYTES)
    args = ap.parse_args()

    text = open(args.src, encoding='utf-8', errors='surrogateescape').read()

    code_lines = []
    label_owner: dict[int, str] = {}
    for raw in text.splitlines():
        line = raw.split(';')[0]
        if re.match(r'^\s*(?:[A-Za-z_][A-Za-z0-9_]*:\s*)?\.(db|dw|byte|word|incbin|align|fill|pad|dsb)\b', line):
            continue
        m = re.match(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\$([0-9a-fA-F]+)\s*$', line)
        if m:
            label_owner[int(m.group(2), 16)] = m.group(1)
            continue
        code_lines.append(line)
    code = '\n'.join(code_lines)

    problems = []
    for addr in range(args.base, args.base + args.count):
        if addr < 0x10:
            problems.append(f'${addr:02X}: inside the zero-page indirect pointers')
            continue
        if addr in label_owner:
            problems.append(f'${addr:02X}: already owned by label {label_owner[addr]}')
            continue
        # An immediate operand ($47 after '#') is a constant, not an address:
        # `lda #$48` must not count as a reference to zero page $48.
        zp_rule = re.compile(
            r'(?<!#)\$(?:00)?%02x\b' % addr, re.I)
        if zp_rule.search(code):
            problems.append(f'${addr:02X}: referenced as ${addr:02x} in code')
            continue
        if re.search(r'\$%04x\b' % addr, code, re.I):
            problems.append(f'${addr:02X}: referenced as ${addr:04x} in code')

    for p in problems:
        print('FREE-RAM FAIL:', p, file=sys.stderr)
    if problems:
        return 1
    print(f'RAM ${args.base:02X}-${args.base + args.count - 1:02X}: '
          f'{args.count} bytes claimable (no label, no instruction reference)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
