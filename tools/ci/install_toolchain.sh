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

APT_OPTS="-y -qq -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold
          -o DPkg::Lock::Timeout=420 -o Acquire::Retries=3"

apt_install() {
  # shellcheck disable=SC2086
  sudo -E apt-get install $APT_OPTS "$@" > /dev/null 2>&1
}

phase "stop unattended-upgrades (it holds the dpkg lock on fresh runners)"
sudo systemctl stop unattended-upgrades 2>/dev/null || true
sudo systemctl stop apt-daily.service apt-daily-upgrade.service 2>/dev/null || true

phase "apt update"
sudo -E apt-get update -qq -o DPkg::Lock::Timeout=420 -o Acquire::Retries=3 \
  || echo "WARN: apt update did not complete cleanly"

phase "apt install fceux xvfb ffmpeg jq"
installed=0
for attempt in 1 2 3; do
  if apt_install fceux xvfb ffmpeg jq; then installed=1; break; fi
  echo "attempt $attempt failed (lock or mirror); retrying in 15s"
  sleep 15
done
if [ "$installed" != "1" ]; then
  echo "retrying with the lock-holder killed"
  sudo fuser -k /var/lib/dpkg/lock-frontend 2>/dev/null || true
  sudo dpkg --configure -a > /dev/null 2>&1 || true
  apt_install fceux xvfb ffmpeg jq || true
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
