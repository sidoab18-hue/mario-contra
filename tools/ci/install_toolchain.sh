#!/usr/bin/env bash
# Installs the whole toolchain INSIDE the CI runner (never on a local machine):
#   asm6f   6502 assembler built from freem/asm6f source
#   fceux   NES emulator (headless through Xvfb)
#   ffmpeg  video/audio post-processing
#   xvfb    virtual X server for fceux
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
sudo -E apt-get update -qq -o Acquire::Retries=3
sudo -E apt-get install -y -qq -o Dpkg::Options::=--force-confdef \
     -o Dpkg::Options::=--force-confold fceux xvfb ffmpeg imagemagick jq > /dev/null

echo "apt install finished: $(date -u +%H:%M:%S)"
ASM6F_DEST=/opt/asm6f/asm6f
if [ ! -x "$ASM6F_DEST" ]; then
  WORK=$(mktemp -d)
  echo "fetching freem/asm6f source"
  curl -fsSL --retry 3 -o "$WORK/asm6f.c" \
    https://raw.githubusercontent.com/freem/asm6f/master/asm6f.c
  gcc -O2 -w -o "$WORK/asm6f" "$WORK/asm6f.c"
  sudo install -d -m 0755 /opt/asm6f
  sudo install -m 0755 "$WORK/asm6f" "$ASM6F_DEST"
  rm -rf "$WORK"
  echo "asm6f built from source: $ASM6F_DEST"
else
  echo "asm6f already cached on the runner image"
fi
echo "toolchain ready: $(date -u +%H:%M:%S)"
echo "ASM6F=$ASM6F_DEST"
"$ASM6F_DEST" 2>&1 | head -2 || true
echo "fceux: $(command -v fceux)"
echo "ffmpeg: $(ffmpeg -version | head -1)"
