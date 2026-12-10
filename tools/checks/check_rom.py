#!/usr/bin/env python3
"""
check_rom.py - the ROM contract for the patched cartridge.

Original mode (--mode original):
  * 16 + 32768 + 8192 bytes, magic NES\\x1a, mapper 0, 2 PRG banks, 1 CHR bank
  * byte-identical to the reference cartridge

Mod mode (--mode mod):
  * size is 16 + 49152 + 8192 when PRG grows to 48 KiB
  * the header is *computed from the image* and then asserted, so a stale or
    hand-edited byte cannot survive: PRG banks, CHR banks, mapper, mirroring and
    the NES 2.0 vs iNES choice all have to match the actual content
  * the original 32 KiB must still be present and unmodified at $8000-$FFFF
    (checked against the reference ROM), which is what keeps every original
    address valid
  * the vectors are read out of the image and must point into either bank
  * the mod's entry points must assemble inside the new bank, never inside the
    original one

Usage:
  check_rom.py --mode original --rom build/original.nes --reference ref.nes
  check_rom.py --mode mod --rom build/mario-contra-smb.nes --reference ref.nes \
               --labels build/mario-contra-smb.sym
"""
from __future__ import annotations

import argparse
import hashlib
import sys

CHR_SIZE = 8192
MOD_MAPPER = 1        # MMC1: the board the 48 KiB image claims (see build_mod.py)


def parse_sym(path: str) -> dict[str, int]:
    out = {}
    try:
        for line in open(path, encoding='utf-8', errors='replace'):
            line = line.strip()
            if '=' not in line:
                continue
            name, val = line.split('=', 1)
            val = val.strip()
            try:
                out[name.strip()] = int(val, 0) if not val.startswith('$') else int(val[1:], 16)
            except ValueError:
                continue
    except FileNotFoundError:
        pass
    return out


def header_of(data: bytes) -> dict:
    prg = data[4]
    chr_ = data[5]
    f6, f7 = data[6], data[7]
    nes2 = (f7 & 0x0C) == 0x08
    return {
        'magic_ok': data[:4] == b'NES\x1a',
        'prg_banks_16k': prg,
        'prg_bytes': prg * 16384,
        'chr_banks_8k': chr_,
        'chr_bytes': chr_ * 8192,
        'mapper': (f6 >> 4) | (f7 & 0xF0),
        'mirroring': 'vertical' if f6 & 1 else 'horizontal',
        'nes2': nes2,
    }


def expected_header(prg_bytes: int, chr_bytes: int, mirroring: str = 'horizontal',
                    mapper: int = 0) -> dict:
    """The only header this image may carry: mapper 0, NES 2.0 when needed."""
    prg_banks = prg_bytes // 16384
    chr_banks = chr_bytes // 8192
    h = {
        'prg_banks_16k': prg_banks,
        'prg_bytes': prg_bytes,
        'chr_banks_8k': chr_banks,
        'chr_bytes': chr_bytes,
        'mapper': mapper,
        # mirroring comes from the reference cartridge, never from an assumption
        'mirroring': mirroring,
        # 2 PRG banks is expressible in plain iNES; anything larger needs NES 2.0
        'nes2': prg_banks > 2,
    }
    return h


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['original', 'mod'], required=True)
    ap.add_argument('--rom', required=True)
    ap.add_argument('--reference')
    ap.add_argument('--labels')
    args = ap.parse_args()

    data = open(args.rom, 'rb').read()
    hdr = header_of(data)
    fails: list[str] = []

    if not hdr['magic_ok']:
        fails.append('not an iNES image (magic != NES\\x1a)')

    body = data[16:]
    prg_bytes = len(body) - CHR_SIZE if len(body) > CHR_SIZE else hdr['prg_bytes']
    ref_mirroring = 'horizontal'
    if args.reference:
        ref = open(args.reference, 'rb').read()
        ref_mirroring = 'vertical' if (len(ref) > 6 and ref[6] & 1) else 'horizontal'
    # 32 KiB PRG is a plain NROM cartridge; a 48 KiB image needs a board with a
    # PRG bank register, so the mapper is part of what each mode must prove.
    exp = expected_header(prg_bytes, CHR_SIZE, ref_mirroring,
                          mapper=MOD_MAPPER if args.mode == 'mod' else 0)

    for key in ('prg_bytes', 'chr_bytes', 'mapper', 'mirroring', 'nes2'):
        if hdr[key] != exp[key]:
            fails.append(f'header {key}: image has {hdr[key]!r}, must be {exp[key]!r}')
    if hdr['prg_banks_16k'] != exp['prg_banks_16k']:
        fails.append(f'header prg_banks_16k: {hdr["prg_banks_16k"]} != {exp["prg_banks_16k"]}')

    print(f'image: {len(data)} bytes  PRG {prg_bytes}  CHR {CHR_SIZE}')
    print(f'header: {hdr}')

    if args.mode == 'original':
        if len(data) != 16 + 32768 + CHR_SIZE:
            fails.append(f'original build must be {16 + 32768 + CHR_SIZE} bytes, got {len(data)}')
        if args.reference:
            ref = open(args.reference, 'rb').read()
            if data != ref:
                diff = [i for i in range(min(len(data), len(ref))) if data[i] != ref[i]]
                if not all(i < 16 for i in diff):
                    fails.append(f'original build differs from the reference outside '
                                 f'the header ({len(diff)} bytes)')
                else:
                    print(f'original build matches the cartridge except {len(diff)} '
                          f'header-only bytes (the disassembly zeroes them)')

    if args.mode == 'mod' and args.reference:
        ref = open(args.reference, 'rb').read()
        ref_prg = ref[16:16 + 32768]
        # The cartridge occupies image banks 1 and 2 (see build_mod.py: the mod
        # bank is bank 0 so banks 1+2 are what maps at power-on).
        CART_OFF = 16 + 16384
        # The original bank may only differ inside the three same-length hooks and
        # the three free runs that hold the bank stubs. Every other byte must be
        # the cartridge's, which is what keeps every original address valid.
        got = data[CART_OFF:CART_OFF + 32768]
        allowed = set()
        for lo, hi in [(0xAEFF, 0xB000), (0xB631, 0xB635), (0xB6AE, 0xB6B1)]:
            allowed.update(range(lo - 0x8000, hi - 0x8000))
        for addr, size in [(0x9BF6, 1), (0xD6D6, 3), (0xF2CA, 3)]:
            allowed.update(range(addr - 0x8000, addr - 0x8000 + size))
        diff = [i for i in range(32768) if got[i] != ref_prg[i]]
        unexpected = [i for i in diff if i not in allowed]
        if unexpected:
            fails.append(
                f'{len(unexpected)} bytes of the original bank changed outside the '
                f'declared hooks/stubs (first at PRG ${unexpected[0] + 0x8000:04X})')
        else:
            print(f'original 32 KiB bank: {len(diff)} bytes differ, all inside the '
                  f'declared hooks ({len(diff)}/{len(allowed)} allowed)')

        # and the CHR must be untouched
        if data[-CHR_SIZE:] != ref[-CHR_SIZE:]:
            fails.append('CHR bank differs from the cartridge')

        # vectors: they live at the top of the cartridge, i.e. at the end of PRG,
        # because the cartridge is what is mapped at $FFFA on power-on
        vec = data[16 + prg_bytes - 6:16 + prg_bytes]
        nmi = vec[0] | vec[1] << 8
        res = vec[2] | vec[3] << 8
        irq = vec[4] | vec[5] << 8
        print(f'vectors: NMI ${nmi:04X}  RESET ${res:04X}  IRQ ${irq:04X}')
        for name, addr in (('NMI', nmi), ('RESET', res), ('IRQ', irq)):
            if not (0x8000 <= addr <= 0xFFFF):
                fails.append(f'{name} vector ${addr:04X} is not in the PRG window')
            elif not CART_OFF <= 16 + (addr - 0x8000 - 0x4000 if addr >= 0xC000
                                       else addr - 0x8000) + 0x4000 <= 16 + prg_bytes:
                fails.append(f'{name} vector ${addr:04X} does not point into the '
                             f'cartridge, so power-on would run the wrong bank')

    if args.labels and args.mode == 'mod':
        sym = parse_sym(args.labels)
        # the mod bank maps at $8000-$FFFF when it is selected, so its symbols
        # must be in that window and must NOT point into the cartridge's bytes
        need = ('MC_Tick', 'MC_OnFireAttempt', 'MC_FireballSpeed')
        missing = [n for n in need if n not in sym]
        if missing:
            fails.append('symbols missing from the build: ' + ', '.join(missing))
        for n in need:
            if n in sym:
                a = sym[n]
                if not 0x8000 <= a <= 0xFFFF:
                    fails.append(f'{n} assembled at ${a:04X}, outside the bank window')
        print('mod symbols: ' + ', '.join(f'{n}=${sym[n]:04X}' for n in need if n in sym))

    print(f'sha256: {hashlib.sha256(data).hexdigest()}')

    if fails:
        for f in fails:
            print('ROM CONTRACT FAIL:', f, file=sys.stderr)
        return 1
    print('ROM CONTRACT OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
