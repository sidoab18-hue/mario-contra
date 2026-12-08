#!/usr/bin/env bash
# package.sh - builds the "unpacked & universal" payload for every target.
# Nothing here is a pre-made archive: every bundle is produced from the
# separate source units so any toolchain can consume the same files.
set -euo pipefail
VER="${VERSION:-$(git describe --tags --always 2>/dev/null || echo dev)}"
OUT=dist
rm -rf "$OUT"; mkdir -p "$OUT"

mkdir -p "$OUT/source" "$OUT/rom" "$OUT/chr" "$OUT/data" "$OUT/evidence"
cp -r src tools assets packaging README.md main.asm "$OUT/source/"
cp build/mario-contra.nes build/address_manifest.json "$OUT/rom/"
cp assets/chr/*.chr "$OUT/chr/"
cp build/tilemap.json build/level.json assets/levels/stage1.map assets/levels/stage1.nt "$OUT/data/"
cp -r evidence/frames evidence/video evidence/audio evidence/audit_summary.md "$OUT/evidence/" 2>/dev/null || true

# machine readable bundle manifest (hash every artefact)
python3 - "$OUT" "$VER" <<'PY'
import hashlib, json, os, sys
out, ver = sys.argv[1], sys.argv[2]
files = []
for root, _, names in os.walk(out):
    for n in sorted(names):
        p = os.path.join(root, n)
        rel = os.path.relpath(p, out)
        if rel.startswith('bundle'):
            continue
        files.append({'path': rel, 'bytes': os.path.getsize(p),
                      'sha256': hashlib.sha256(open(p, 'rb').read()).hexdigest()})
json.dump({'name': 'mario-contra', 'version': ver, 'generated_by': 'packaging/package.sh',
           'rom': {'file': 'rom/mario-contra.nes', 'prg_bytes': 16384, 'chr_bytes': 8192,
                   'file_bytes': 24592, 'mapper': 0},
           'files': files}, open(os.path.join(out, 'bundle.json'), 'w'), indent=1)
print(f'bundle.json: {len(files)} files, version {ver}')
PY
tar -C "$OUT" -czf "$OUT/mario-contra-$VER-unpacked-src.tar.gz" source rom chr data
(cd "$OUT" && zip -qr "mario-contra-$VER-unpacked-src.zip" source rom chr data)
ls -l "$OUT" | head -20
