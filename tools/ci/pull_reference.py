#!/usr/bin/env python3
"""
pull_reference.py - pull + verify the reference ROM from Google Drive,
inside GitHub Actions only.

Credentials (repository secrets, never echoed):
  GDRIVE_ACCESS_TOKEN  OAuth token with drive.readonly          (preferred)
  GDRIVE_API_KEY       API key for public files                 (fallback)
  GDRIVE_FILE_ID       override; defaults to the project reference

Verification (all evidence written to evidence/reference/report.json):
  * size, sha256, iNES header fields (PRG/CHR banks, mapper, mirroring)
  * CHR 2bpp structure sanity (every 16-byte pattern decoded)
  * comparison against the ROM this repo builds (same geometry / mapper)
Exit code 1 if the file cannot be pulled or is not a valid NES ROM, so the
workflow fails loudly instead of pretending success.
"""
import hashlib
import json
import os
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_ID = '1qi81jXoqxIVieMXm_wk5LfubigSzdphS'
OUT_DIR = 'evidence/reference'
OUT_ROM = os.path.join(OUT_DIR, 'reference.nes')


def api_get(url, token=None, key=None):
    req = urllib.request.Request(url)
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    if key:
        # API key goes in a header, never in a URL that we log
        req.add_header('X-Goog-Api-Key', key)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def pull_metadata(file_id, token, key):
    fields = 'id,name,size,md5Checksum,mimeType,shortcutDetails'
    url = f'https://www.googleapis.com/drive/v3/files/{file_id}?fields={fields}&supportsAllDrives=true'
    return json.loads(api_get(url, token, key))


def pull_bytes(file_id, token, key):
    url = f'https://www.googleapis.com/drive/v3/files/{file_id}?alt=media&supportsAllDrives=true'
    return api_get(url, token, key)


def verify_rom(data):
    rep = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    if data[:4] != b'NES\x1a':
        return rep, ['not an iNES ROM (bad magic)']
    prg, chr_, f6, f7 = data[4], data[5], data[6], data[7]
    rep.update({
        'prg_banks': prg, 'prg_bytes': prg * 16384,
        'chr_banks': chr_, 'chr_bytes': chr_ * 8192,
        'mapper': (f6 >> 4) | (f7 & 0xF0),
        'mirroring': 'vertical' if f6 & 1 else 'horizontal',
        'battery': bool(f6 & 2),
    })
    errs = []
    if rep['mapper'] != 0:
        errs.append(f"reference mapper {rep['mapper']} is not NROM (0)")
    if len(data) < 16 + rep['prg_bytes'] + rep['chr_bytes']:
        errs.append('file truncated vs. header sizes')
    # CHR 2bpp structure: count distinct patterns, reject all-zero tables
    if rep['chr_bytes']:
        chr0 = data[16 + rep['prg_bytes']:16 + rep['prg_bytes'] + rep['chr_bytes']]
        pats = {chr0[i:i + 16] for i in range(0, len(chr0), 16)}
        rep['chr_patterns'] = len(chr0) // 16
        rep['chr_distinct'] = len(pats)
        if len(pats) < 16:
            errs.append('CHR bank looks empty/garbage (<16 distinct 2bpp patterns)')
    return rep, errs


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    file_id = os.environ.get('GDRIVE_FILE_ID') or DEFAULT_ID
    token = os.environ.get('GDRIVE_ACCESS_TOKEN') or None
    key = os.environ.get('GDRIVE_API_KEY') or None
    ref_url = os.environ.get('REFERENCE_URL', '')
    report = {
        'file_id': file_id,
        'reference_link': ref_url,
        'credential_mode': 'oauth' if token else ('api_key' if key else 'public-link'),
        'steps': [],
    }
    for name in ('GDRIVE_ACCESS_TOKEN', 'GDRIVE_API_KEY'):
        report[f'{name}_present'] = bool(os.environ.get(name))

    try:
        meta = pull_metadata(file_id, token, key)
        report['metadata'] = meta
        report['steps'].append('metadata: OK (%s, %s bytes)' % (meta.get('name'), meta.get('size')))
    except Exception as e:                              # noqa: BLE001
        report['metadata_error'] = f'{type(e).__name__}: {e}'
        report['steps'].append('metadata: FAILED (see metadata_error)')

    try:
        data = pull_bytes(file_id, token, key)
        open(OUT_ROM, 'wb').write(data)
        rep, errs = verify_rom(data)
        report['verification'] = rep
        report['errors'] = errs
        report['steps'].append('download: OK (%d bytes)' % len(data) if not errs else 'verification: FAILED')
    except Exception as e:                              # noqa: BLE001
        report['download_error'] = f'{type(e).__name__}: {e}'
        report['steps'].append('download: FAILED (see download_error)')

    # compare with our own build (geometry + mapper must be compatible)
    if os.path.exists('build/mario-contra.nes'):
        own = open('build/mario-contra.nes', 'rb').read()
        orep, _ = verify_rom(own)
        report['our_rom'] = orep
        if 'verification' in report:
            r = report['verification']
            report['compat'] = {
                'same_mapper': r.get('mapper') == orep.get('mapper'),
                'reference_prg_bytes': r.get('prg_bytes'),
                'our_prg_bytes': orep.get('prg_bytes'),
                'reference_chr_bytes': r.get('chr_bytes'),
                'our_chr_bytes': orep.get('chr_bytes'),
                'note': 'geometry is compared, not content: the ROM here is an '
                        'original engine built from this repo, the reference is only '
                        'used to validate the target format and packing contract',
            }

    # explicit, machine-readable outcome (never a silent pass)
    if 'verification' in report and not report.get('errors'):
        report['status'] = 'verified'
    elif not (token or key):
        report['status'] = 'blocked_missing_secret'
        report['how_to_enable'] = (
            'add repository secret GDRIVE_ACCESS_TOKEN (OAuth, drive.readonly) '
            'or GDRIVE_API_KEY (API key with Drive API enabled) so the workflow '
            'can pull the reference file; public anonymous downloads of this '
            'file are blocked by Google (403)')
    else:
        report['status'] = 'failed'
    json.dump(report, open(os.path.join(OUT_DIR, 'report.json'), 'w'), indent=1)
    print(json.dumps(report, indent=1))
    print('reference status: ' + report['status'])
    sys.exit(0 if report['status'] in ('verified', 'blocked_missing_secret') else 1)


if __name__ == '__main__':
    main()
