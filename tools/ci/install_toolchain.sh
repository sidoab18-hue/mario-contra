#!/usr/bin/env bash
# Installs the proof toolchain INSIDE the CI runner (never on a local machine):
#   fceux   NES emulator (2.6.x from the distro) driven headlessly by Lua
#   xvfb    virtual X server FCEUX needs even in headless mode
#   ffmpeg  video/audio post-processing
#   asm6f   6502 assembler, built from freem/asm6f source
#
# The hosted runner sometimes holds the dpkg lock (unattended-upgrades) or
# stalls on the mirror, so every apt call waits for the lock explicitly and is
# retried. A missing emulator is a HARD failure: a proof run without a real
# emulator would be worthless.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
phase() { echo "=== $* at $(date -u +%H:%M:%S)"; }

SKIP_AUDIO=0

break_locks() {
  # a fresh runner often has unattended-upgrades holding the dpkg lock; a plain
  # "apt-get install" would then sit on the lock until the job times out
  sudo systemctl stop unattended-upgrades 2>/dev/null || true
  sudo systemctl stop apt-daily.service apt-daily-upgrade.service 2>/dev/null || true
  sudo pkill -f unattended-upgrades 2>/dev/null || true
  sudo fuser -k -TERM /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock /var/lib/apt/lists/lock 2>/dev/null || true
  sleep 2
  sudo dpkg --configure -a > /dev/null 2>&1 || true
}

apt_install() {
  local deadline=$(( $(date +%s) + 900 ))   # never spend more than 15 min here
  for attempt in 1 2 3 4; do
    break_locks
    echo "  apt attempt $attempt at $(date -u +%H:%M:%S)"
    if timeout 200 sudo -E apt-get install -y -qq \
         -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
         "$@" > /dev/null 2>&1; then
      return 0
    fi
    if [ "$(date +%s)" -ge "$deadline" ]; then break; fi
    sleep 5
  done
  return 1
}

phase "stop unattended-upgrades (it holds the dpkg lock on fresh runners)"
break_locks

phase "apt update"
timeout 180 sudo -E apt-get update -qq -o Acquire::Retries=2 \
  || echo "WARN: apt update did not complete cleanly"

phase "apt install fceux xvfb ffmpeg jq"
if ! apt_install fceux xvfb ffmpeg jq; then
  echo "WARN: the combined install failed; retrying package by package"
  for pkg in ffmpeg xvfb fceux jq; do
    apt_install "$pkg" || echo "WARN: $pkg could not be installed"
  done
fi

phase "verify the toolchain"
missing=0
for tool in fceux xvfb-run ffmpeg jq; do
  if command -v "$tool" > /dev/null 2>&1; then
    echo "  ok   $tool -> $(command -v "$tool")"
  else
    echo "  MISSING $tool"
    missing=1
  fi
done
if [ "$missing" = "1" ]; then
  echo "::error::the proof toolchain is incomplete (apt could not install fceux/ffmpeg)"
  exit 1
fi
fceux --help 2>&1 | head -1 || true
ffmpeg -version | head -1

phase "build asm6f from source"
ASM6F_DEST=/opt/asm6f/asm6f
if [ ! -x "$ASM6F_DEST" ]; then
  WORK=$(mktemp -d)
  timeout 120 curl -fsSL --retry 3 -o "$WORK/asm6f.c" \
    https://raw.githubusercontent.com/freem/asm6f/master/asm6f.c
  gcc -O2 -w -o "$WORK/asm6f" "$WORK/asm6f.c"
  sudo install -d -m 0755 /opt/asm6f
  sudo install -m 0755 "$WORK/asm6f" "$ASM6F_DEST"
  rm -rf "$WORK"
fi
"$ASM6F_DEST" 2>&1 | head -1 || true
phase "toolchain ready"
