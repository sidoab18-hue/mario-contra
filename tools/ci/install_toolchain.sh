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

ASM6F_DEST=/opt/asm6f/asm6f
if [ ! -x "$ASM6F_DEST" ]; then
  WORK=$(mktemp -d)
  git clone -q --depth 1 https://github.com/freem/asm6f "$WORK/src"
  gcc -O2 -w -o "$WORK/asm6f" "$WORK/src/asm6f.c"
  sudo install -d -m 0755 /opt/asm6f
  sudo install -m 0755 "$WORK/asm6f" "$ASM6F_DEST"
  rm -rf "$WORK"
fi
echo "ASM6F=$ASM6F_DEST"
"$ASM6F_DEST" 2>&1 | head -2 || true
echo "fceux: $(fceux --help 2>&1 | head -1)"
echo "ffmpeg: $(ffmpeg -version | head -1)"
