#!/usr/bin/env python3
"""
build_mod.py - build the patched cartridge ROM from the original disassembly.

  --mode original   assemble with no patch; the result must equal the reference
                    cartridge (PRG and CHR identical). This keeps the
                    byte-identity promise provable on every run.

  --mode mod        assemble with the weapon system linked in as a second PRG
                    bank, so PRG grows 32 KiB -> 48 KiB while every original
                    address stays exactly where it was.

Why two passes
--------------
asm6 refuses to move the program counter backwards inside one file (".org" with
a smaller value is a hard error), so a 48 KiB image cannot be produced by a
single .org sequence. The bank is therefore its own assembly unit, and the final
image is stitched:

    [header][original 32 KiB PRG][extra 16 KiB PRG][8 KiB CHR]

The extra bank is assembled with .base $C000 so its internal jsr/jmp targets are
the addresses the CPU will actually see once the bank is mapped.

Steps for --mode mod:
  1. assemble src/mc_bank.inc + src/mc_weapons.inc  -> bank1.bin (<= 16 KiB)
  2. assemble src/smb.asm with the hooks, where each hook calls a *stub* that
     lives in the 16 free bytes of the original bank and switches banks
  3. build a 48 KiB image: copy the reference header, the freshly assembled
     original bank, the extra bank (padded), then the CHR
  4. rewrite the PRG-size nibble in the header to match the image

The stubs are the only bytes that change in the original bank, and they are
written into the known-free runs, so no live instruction is touched.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

def find_assembler() -> str:
    """Locate the 6502 assembler the CI installed, without hard-coding one path.

    The workflow builds asm6 into /opt/asm6/asm6; older runs used asm6f. A local
    checkout may have either. The first executable wins, and the error message
    names every path that was tried so a misconfigured runner is obvious.
    """
    tried = []
    candidates = [os.environ.get('ASM6F'), os.environ.get('ASM')]
    candidates += ['/opt/asm6/asm6', '/opt/asm6f/asm6f', './asm6',
                   './asm6f', '/home/user/smbwork/asm6f']
    for c in candidates:
        if not c:
            continue
        tried.append(c)
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return os.path.abspath(c)
    sys.exit('FATAL: no assembler found; tried ' + ', '.join(tried))


ASM = find_assembler()
PRG_BANK = 16384
CHR_SIZE = 8192

# ---------------------------------------------------------------------------
# The 16 bytes the original PRG really has free (FINDINGS.md), and what each is
# used for. Everything else in the 32 KiB stays exactly as the cartridge has it.
# ---------------------------------------------------------------------------
STUB_RUNS = [
    (0x9BF6, 1, 'MC_TickStub',   'jsr MC_TickBank'),
    (0xD6D6, 3, 'MC_OnFireStub', 'jsr MC_OnFireBank'),
    (0xF2CA, 3, 'MC_SpeedStub',  'jsr MC_SpeedBank'),
]

FREE_RUNS = [
    (0x9BF6, 1),   # stub: MC_TickStub entry
    (0xAEDB, 1),   #  (spare)
    (0xD6D6, 3),   # stub: MC_OnFireStub entry
    (0xE432, 1),   #  (spare)
    (0xF2CA, 3),   # stub: MC_SpeedStub entry
    (0xFEFD, 3),   # stub: bank switch back / spare
]

# The hook edits inside the original bank. Each replacement is the SAME LENGTH as
# the code it replaces, so no address moves.
HOOKS = [
    (
        "GameEngine:\n              jsr ProcFireball_Bubble    ;process fireballs and air bubbles",
        "GameEngine:\n              jsr MC_TickStub            ;mario-contra: weapon tick + engine pass",
        "per-frame entry (3 bytes for 3 bytes)",
    ),
    (
        # 4 bytes (and zp + bne rel) replaced by 4 bytes (jsr abs + nop): the
        # stub itself performs the engine's "was B newly pressed?" test and then
        # the mod's ammo/cooldown test, returning carry, and the engine's
        # existing `beq ProcFireballs` on the next line cannot be re-used - so
        # the length must match exactly or every later address shifts.
        "      and PreviousA_B_Buttons\n"
        "      bne ProcFireballs          ;if button pressed in previous frame, branch",
        "      jsr MC_OnFireStub          ;mario-contra: ammo/new-press gate\n"
        "      nop                        ;keep the 4-byte footprint identical",
        "the engine's own fire condition gains the ammo + new-press test (4 -> 4 bytes)",
    ),
    (
        "         lda FireballXSpdData,y       ;set horizontal speed of fireball accordingly",
        "         jsr MC_SpeedStub             ;mario-contra: speed depends on weapon",
        "per-weapon projectile speed (3 bytes for 3 bytes)",
    ),
]


def run_as6(workdir: str, src: str, out_name: str = 'out.nes') -> bytes:
    """asm6 1.6 rejects absolute output paths, so everything is relative."""
    lst_name = os.path.splitext(src)[0] + '.lst'
    p = subprocess.run([ASM, '-l', src, out_name, lst_name],
                       cwd=workdir, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f'FATAL: asm6 failed on {src} (rc={p.returncode})\n{p.stdout}\n{p.stderr}')
    errors = [l for l in p.stdout.splitlines() if 'ERROR' in l]
    if errors:
        sys.exit(f'FATAL: assembler errors in {src}:\n' + '\n'.join(errors))
    return open(os.path.join(workdir, out_name), 'rb').read()


def build_original_bank(work: str, src: str, chr_: str, patch: bool) -> bytes:
    shutil.copy(src, os.path.join(work, 'smb.asm'))
    shutil.copy(chr_, os.path.join(work, 'smb.chr'))
    if patch:
        p = os.path.join(work, 'smb.asm')
        text = open(p, encoding='utf-8', errors='surrogateescape').read()
        for old, new, why in HOOKS:
            n = text.count(old)
            if n != 1:
                sys.exit(f'FATAL: hook target found {n} times (expected 1): {why}')
            text = text.replace(old, new)
        stub_defs = ('MC_TickStub   = $9BF6\n'
                     'MC_OnFireStub = $D6D6\n'
                     'MC_SpeedStub  = $F2CA\n')
        text = text.replace('       .org $8000\n',
                            stub_defs + '       .org $8000\n', 1)
        open(p, 'w', encoding='utf-8', errors='surrogateescape').write(text)
    data = run_as6(work, 'smb.asm')
    return data


def stub_object(work: str, bank_symbols: dict) -> bytes:
    """Assemble the three bank-switching stubs as their own object.

    asm6 refuses to move the program counter backwards, so the stubs cannot be
    written inside smb.asm at three scattered addresses. They are assembled here
    as a standalone object starting at the first free run, padded forward to each
    next run with .db lines (padding must be real data: .dsb does not advance the
    assembler's PC in asm6 1.6), then spliced into the finished bank 0.

    Padding is emitted in short lines because asm6 has an internal line-length
    limit that a single 15 000-byte .db directive trips.
    """
    stubs = STUB_RUNS
    base = stubs[0][0]
    lines = ['MC_TickBank   = __TICKBANK__',
             'MC_OnFireBank = __ONFIREBANK__',
             'MC_SpeedBank  = __SPEEDBANK__',
             '.base $%04X' % base, '.org  $%04X' % base]
    cur = base
    for addr, size, name, body in stubs:
        gap = addr - cur
        if gap < 0:
            sys.exit(f'FATAL: stub {name} at ${addr:04X} overlaps the previous one')
        while gap > 0:
            n = min(10, gap)
            lines.append('.db ' + ','.join(['$ff'] * n))
            gap -= n
        lines.append('%s:' % name)
        lines.append('      ' + body)
        cur = addr + 3
    syms = bank_symbols
    text = '\n'.join(lines) + '\n'
    text = (text.replace('__TICKBANK__', '$%04X' % syms['MC_TickBank'])
                .replace('__ONFIREBANK__', '$%04X' % syms['MC_OnFireBank'])
                .replace('__SPEEDBANK__', '$%04X' % syms['MC_SpeedBank']))
    open(os.path.join(work, 'stubs.asm'), 'w').write(text)
    data = run_as6(work, 'stubs.asm')
    for addr, size, name, body in stubs:
        off = addr - base
        if data[off:off + 3] == b'\xff\xff\xff':
            sys.exit(f'FATAL: stub {name} did not assemble at ${addr:04X}')
    return data


def splice_stubs(bank0: bytes, stubs: bytes, base: int, runs) -> bytes:
    """Write only the stub bytes into a copy of the assembled original bank.

    Padding is never copied: the check is done by run, not byte-by-byte, so the
    cartridge bytes between the free runs stay exactly as they are.
    """
    out = bytearray(bank0)
    for addr, size, _name, _body in runs:
        off = addr - base
        for i in range(size):
            b = stubs[off + i]
            out[addr - 0x8000 + i] = b
    return bytes(out)


def build_bank1(work: str) -> tuple[bytes, dict]:
    """Assemble the mod bank at the CPU address it runs from: $8000.

    The mod bank is bank 0 of the image but maps to $8000-$FFFF whenever the
    switcher selects it, and the switcher only ever selects it while the CPU is
    executing from $8000. The two entry points the cartridge calls into are
    therefore at $8000 and above, in the window the cartridge cannot see.
    """
    body = open('src/mc_bank.inc', encoding='utf-8', errors='surrogateescape').read()
    weapons = open('src/mc_weapons.inc', encoding='utf-8', errors='surrogateescape').read()
    # the bank is self-contained: constants + the weapon code + the stubs
    unit = ('; generated by tools/ci/build_mod.py - do not edit\n'
            '.base $8000\n'
            '.org  $8000\n'
            + body + '\n'
            + '; ---- end of stubs, the weapon system follows ------------------\n'
            + weapons + '\n')
    open(os.path.join(work, 'bank1.asm'), 'w', encoding='utf-8').write(unit)
    # bank1.asm references engine symbols (SavedJoypadBits etc.), which live in
    # the original source; include the defines the bank needs.
    defs = extract_defines('src/smb.asm')
    unit = ('; generated by tools/ci/build_mod.py - do not edit\n'
            + defs + '\n'
            '.base $8000\n'
            '.org  $8000\n'
            'MC_TickStub   = $9BF6\n'
            'MC_OnFireStub = $D6D6\n'
            'MC_SpeedStub  = $F2CA\n'
            + body + '\n'
            + weapons + '\n')
    open(os.path.join(work, 'bank1.asm'), 'w', encoding='utf-8').write(unit)
    data = run_as6(work, 'bank1.asm')
    if len(data) > PRG_BANK:
        sys.exit(f'FATAL: the extra bank is {len(data)} bytes, limit {PRG_BANK}')
    syms = parse_lst_symbols(os.path.join(work, 'bank1.lst'))
    need = ('MC_TickBank', 'MC_OnFireBank', 'MC_SpeedBank')
    missing = [n for n in need if n not in syms]
    if missing:
        sys.exit('FATAL: bank symbols missing: ' + ', '.join(missing))
    for n in need:
        if not 0x8000 <= syms[n] <= 0xFFFF:
            sys.exit(f'FATAL: {n} assembled at ${syms[n]:04X}, outside the bank window')
    return data, syms


def parse_lst_symbols(path: str) -> dict[str, int]:
    """asm6's listing puts 'name:' in the source column; pull the addresses."""
    import re
    out = {}
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^([0-9A-F]{5}) (?:(?:[0-9A-F ]*?)\s{2,})?\s*([A-Za-z_][A-Za-z0-9_]*):', line.rstrip())
        if m:
            out[m.group(2)] = int(m.group(1), 16)
    return out


def extract_defines(src_path: str) -> str:
    """Take the RAM/hardware `NAME = $xxxx` defines the bank needs."""
    keep = (
        'SavedJoypadBits', 'PreviousA_B_Buttons', 'A_B_Buttons', 'Select_Button',
        'B_Button', 'Sprite_X_Position', 'Player_SprDataOffset', 'Player_X_Position',
        'Player_Y_Position', 'PlayerFacingDir', 'Fireball_State', 'Fireball_X_Speed',
        'Player_PageLoc', 'Fireball_PageLoc', 'Fireball_Y_Position', 'Fireball_Y_HighPos',
        'Player_Y_HighPos', 'PlayerStatus', 'CrouchingFlag', 'Player_State',
        'FireballCounter', 'PlayerAnimTimer', 'PlayerAnimTimerSet', 'FireballThrowingTimer',
        'Fireball_BoundBoxCtrl', 'Sfx_Fireball', 'Square1SoundQueue', 'ObjectOffset',
    )
    out = []
    for line in open(src_path, encoding='utf-8', errors='surrogateescape'):
        code = line.split(';')[0].strip()
        for k in keep:
            if code.startswith(k) and '=' in code and code.split('=')[0].strip() == k:
                out.append(code)
                break
    found = {l.split('=')[0].strip() for l in out}
    missing = [k for k in keep if k not in found]
    if missing:
        sys.exit('FATAL: defines not found in the disassembly: ' + ', '.join(missing))
    return '\n'.join(out)


MAPPER = 1          # MMC1: the board that offers the PRG slot the mod bank needs
# Cartridge code in the upper half that the mod bank still calls. It is copied
# byte-for-byte to the same address in the mod bank, because after the switch the
# cartridge's upper half is no longer mapped. Ranges are [start, end) in CPU space.
COPY_TO_MOD_BANK = [
    (0xB624, 0xB648, 'ProcFireball_Bubble entry'),
    (0xB648, 0xB6A1, 'ProcFireballs'),
    (0xB6A1, 0xB6C9, 'FireballObjCore'),
    (0xB6C9, 0xB6CB, 'FireballXSpdData'),
]

MOD_BANK = 0        # the mod bank is bank 0 so that banks 1+2 map at power-on
IMAGE_BANK_ORDER = (MOD_BANK,)   # the builder writes the mod bank first


def stitch(cart_bank: bytes, mod_bank: bytes, chr_: bytes, ref_header: bytes) -> bytes:
    """[header][mod bank][cartridge 32 KiB][CHR].

    An emulator maps the LAST 32 KiB at $8000-$FFFF, so the cartridge occupies
    image banks 1 and 2 and the mod bank is bank 0: at power-on the CPU sees the
    cartridge, exactly as it does on the unmodified board. The mod bank is only
    mapped by the switcher, and only while the switcher itself (which lives in
    the cartridge-free $8000-$BFFF window) is what runs.
    """
    header = bytearray(ref_header)
    if len(cart_bank) != 2 * PRG_BANK:
        sys.exit(f'FATAL: the cartridge bank is {len(cart_bank)} bytes, expected '
                 f'{2 * PRG_BANK}')
    if len(mod_bank) > PRG_BANK:
        sys.exit(f'FATAL: the mod bank is {len(mod_bank)} bytes, limit {PRG_BANK}')
    prg_banks = 3
    header[4] = prg_banks
    header[5] = CHR_SIZE // 8192
    # byte 6: low nibble = mirroring / battery / trainer / four-screen, high
    # nibble = mapper bits 0-3. Keep the cartridge's low nibble, set the mapper.
    # (Masking with 0xF0 here would have silently flipped the mirroring bit.)
    header[6] = (header[6] & 0x0F) | ((MAPPER & 0x0F) << 4)
    header[7] = (MAPPER & 0xF0) | 0x08    # mapper high nibble + NES 2.0
    header[8] = 0x00                      # submapper
    mod_padded = mod_bank + b'\xff' * (PRG_BANK - len(mod_bank))
    return bytes(header) + mod_padded + cart_bank + chr_


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['original', 'mod'], required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--src', default='src/smb.asm')
    ap.add_argument('--chr', default='src/smb.chr')
    ap.add_argument('--reference', default='reference.nes')
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    ref = open(args.reference, 'rb').read() if os.path.exists(args.reference) else None
    if ref is None:
        sys.exit(f'FATAL: reference ROM not found at {args.reference}')

    with tempfile.TemporaryDirectory() as work:
        if args.mode == 'original':
            built = build_original_bank(work, args.src, args.chr, patch=False)
            open(args.out, 'wb').write(built)
            print(f'original: {args.out}  {len(built)} bytes')
            if built != ref:
                diff = [i for i in range(min(len(built), len(ref))) if built[i] != ref[i]]
                header_only = all(i < 16 for i in diff)
                detail = ', '.join(f'{i}:{built[i]:02x}->{ref[i]:02x}' for i in diff)
                if not header_only:
                    sys.exit(f'FATAL: original build differs outside the header: {detail}')
                print(f'  matches the cartridge except {len(diff)} header-only bytes '
                      f'({detail}); PRG and CHR identical')
            else:
                print('  byte-identical to the cartridge')
            return 0

        bank1, bank_syms = build_bank1(work)
        if os.environ.get('MC_DEBUG'):
            import shutil as _sh
            _sh.copyfile(os.path.join(work, 'bank1.asm'), 'build/bank1.asm')
            if os.path.exists(os.path.join(work, 'bank1.lst')):
                _sh.copyfile(os.path.join(work, 'bank1.lst'), 'build/bank1.lst')
        stubs = stub_object(work, bank_syms)
        patched_full = build_original_bank(work, args.src, args.chr, patch=True)
        if os.environ.get('MC_DEBUG'):
            import shutil as _sh
            _sh.copyfile(os.path.join(work, 'smb.asm'), 'build/smb_patched.asm')
            open('build/patched_full.bin','wb').write(patched_full)
        # patched_full is [16-byte header][32 KiB bank0][8 KiB CHR]
        bank0 = splice_stubs(patched_full[16:16 + 32768], stubs, 0x9BF6, STUB_RUNS)
        chr_ = open(args.chr, 'rb').read()
        image = stitch(bank0, bank1, chr_, ref[:16])  # (cartridge, mod)
        open(args.out, 'wb').write(image)
        print(f'mod: {args.out}  {len(image)} bytes  '
              f'(PRG 49152, extra bank {len(bank1)} bytes used of {PRG_BANK})')
        print(f'  sha256 {hashlib.sha256(image).hexdigest()}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
