#!/usr/bin/env bash
# Installs the proof toolchain INSIDE the CI runner (never on a local machine):
#   asm6   the 6502 assembler the disassembly is written for
#   fceux  NES emulator, driven headlessly by Lua
#   xvfb   virtual X server FCEUX needs even in headless mode
#   ffmpeg video/audio post-processing
# A missing emulator is a HARD failure: a proof run without one is worthless.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
phase() { echo "=== $* at $(date -u +%H:%M:%S)"; }

break_locks() {
  sudo systemctl stop unattended-upgrades 2>/dev/null || true
  sudo pkill -f unattended-upgrades 2>/dev/null || true
  sudo fuser -k -TERM /var/lib/dpkg/lock-frontend /var/lib/apt/lists/lock 2>/dev/null || true
  sleep 2
  sudo dpkg --configure -a > /dev/null 2>&1 || true
}

apt_install() {
  local deadline=$(( $(date +%s) + 900 ))
  for attempt in 1 2 3 4; do
    break_locks
    echo "  apt attempt $attempt at $(date -u +%H:%M:%S)"
    if timeout 200 sudo -E apt-get install -y -qq \
         -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
         "$@" > /dev/null 2>&1; then
      return 0
    fi
    [ "$(date +%s)" -ge "$deadline" ] && break
    sleep 5
  done
  return 1
}

phase "stop unattended-upgrades (it holds the dpkg lock on fresh runners)"
break_locks
phase "apt update"
timeout 180 sudo -E apt-get update -qq -o Acquire::Retries=2 || echo "WARN: apt update incomplete"
phase "apt install fceux xvfb ffmpeg"
if ! apt_install fceux xvfb ffmpeg; then
  for pkg in ffmpeg xvfb fceux; do apt_install "$pkg" || echo "WARN: $pkg failed"; done
fi

phase "verify"
missing=0
for tool in fceux xvfb-run ffmpeg; do
  if command -v "$tool" > /dev/null 2>&1; then
    echo "  ok   $tool -> $(command -v "$tool")"
  else
    echo "  MISSING $tool"; missing=1
  fi
done
[ "$missing" = 1 ] && { echo "::error::the proof toolchain is incomplete"; exit 1; }

phase "build asm6 from source"
ASM=/opt/asm6/asm6
if [ ! -x "$ASM" ]; then
  WORK=$(mktemp -d)
  ok=0
  for url in \
      https://raw.githubusercontent.com/parasyte/asm6/master/asm6.c \
      https://raw.githubusercontent.com/freem/asm6f/master/asm6f.c ; do
    if timeout 120 curl -fsSL --retry 3 -o "$WORK/asm6.c" "$url"; then ok=1; break; fi
    echo "  (could not fetch $url)"
  done
  [ "$ok" = 1 ] || { echo "::error::cannot fetch the assembler source"; exit 1; }
  gcc -O2 -w -o "$WORK/asm6" "$WORK/asm6.c"
  sudo install -d -m 0755 /opt/asm6
  sudo install -m 0755 "$WORK/asm6" "$ASM"
  rm -rf "$WORK"
fi
"$ASM" 2>&1 | head -1 || true
phase "toolchain ready"
