#!/usr/bin/env bash
# Installs the whole toolchain inside the CI runner (never on a local machine):
#   asm6f     6502 assembler, built from freem/asm6f source
#   fceux     headless-capable NES emulator (Xvfb)
#   ffmpeg    video/audio post-processing
#   xvfb      virtual X server for fceux
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
sudo -E apt-get update -qq -o Acquire::Retries=3
sudo -E apt-get install -y -qq -o Dpkg::Options::=--force-confdef \
     -o Dpkg::Options::=--force-confold fceux xvfb ffmpeg imagemagick jq > /dev/null
if [ ! -x "${ASM6F:-}" ]; then
  ASM6F=/opt/asm6f/asm6f
fi
if [ ! -x "$ASM6F" ]; then
  sudo mkdir -p /opt/asm6f
  git clone -q --depth 1 https://github.com/freem/asm6f /tmp/asm6f.s
  gcc -O2 -w -o /tmp/asm6f/asm6f /tmp/asm6f.s/asm6f.c
  sudo cp /tmp/asm6f/asm6f /opt/asm6f/asm6f
fi
echo "ASM6F=$ASM6F"
"$ASM6F" | head -2
echo "fceux: $(fceux --help 2>&1 | head -1)"
echo "ffmpeg: $(ffmpeg -version | head -1)"
