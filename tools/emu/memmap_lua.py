#!/usr/bin/env python3
"""memmap_lua.py - parse src/memmap.inc into a Lua table so the emulator
harness never duplicates a single constant.

Usage: python3 tools/emu/memmap_lua.py src/memmap.inc > build/memmap.lua
"""
import re
import sys

src = sys.argv[1] if len(sys.argv) > 1 else 'src/memmap.inc'
out = ['-- AUTO-GENERATED from %s - do not edit' % src, 'RAM = {']
consts = {}
for line in open(src, encoding='utf-8'):
    line = line.split(';')[0].strip()
    m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$', line)
    if not m:
        continue
    name, val = m.group(1), m.group(2).strip()
    if name.startswith('PPU') or name.startswith('APU') or name in ('JOY1', 'JOY2'):
        continue
    if val.startswith('$'):
        try:
            v = int(val[1:].replace(' ', ''), 16)
        except ValueError:
            continue
    elif val.startswith('%'):
        try:
            v = int(val[1:].replace(' ', ''), 2)
        except ValueError:
            continue
    elif re.fullmatch(r'\d+', val):
        v = int(val)
    else:
        # a plain count such as BL_MAX = 12 must survive: the harness uses it
        m2 = re.match(r'^%s\s*=\s*(\d+)\b' % re.escape(name),
                      line.replace(' ', ' '))
        if m2:
            v = int(m2.group(1))
        elif val in consts:
            v = consts[val]
        else:
            continue
    consts[name] = v
    out.append('  %s = %d,' % (name, v))
out.append('}')
print('\n'.join(out))
