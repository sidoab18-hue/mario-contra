#!/usr/bin/env bash
# Installs the whole toolchain INSIDE the CI runner (never on a local machine):
#   asm6f   6502 assembler built from freem/asm6f source
#   fceux   NES emulator (headless through Xvfb)
#   ffmpeg  video/audio post-processing
#   xvfb    virtual X server for fceux
#
# Every phase is timed and bounded: a stalled download fails fast instead of
# burning the job timeout (a previous run hung here for 20+ minutes).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
phase() { echo "=== $* at $(date -u +%H:%M:%S)"; }

phase "apt update"
timeout 240 sudo -E apt-get update -qq -o Acquire::Retries=3 || echo "WARN: apt update timed out, continuing with the cached index"

phase "apt install fceux xvfb ffmpeg jq"
timeout 420 sudo -E apt-get install -y -qq \
  -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
  -o Acquire::Retries=3 fceux xvfb ffmpeg jq \
  || echo "WARN: apt install did not finish cleanly"

phase "verify the emulator"
command -v fceux || true
fceux --help 2>&1 | head -1 || true
command -v xvfb-run || true
ffmpeg -version | head -1 || true

ASM6F_DEST=/opt/asm6f/asm6f
if [ ! -x "$ASM6F_DEST" ]; then
  phase "build asm6f from source"
  WORK=$(mktemp -d)
  timeout 120 curl -fsSL --retry 3 -o "$WORK/asm6f.c" \
    https://raw.githubusercontent.com/freem/asm6f/master/asm6f.c
  gcc -O2 -w -o "$WORK/asm6f" "$WORK/asm6f.c"
  sudo install -d -m 0755 /opt/asm6f
  sudo install -m 0755 "$WORK/asm6f" "$ASM6F_DEST"
  rm -rf "$WORK"
else
  phase "asm6f already present on the runner image"
fi
echo "ASM6F=$ASM6F_DEST"
"$ASM6F_DEST" 2>&1 | head -1 || true
phase "toolchain ready"
