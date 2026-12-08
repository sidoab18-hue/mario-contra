#!/usr/bin/env bash
# Installs the whole proof toolchain INSIDE the CI runner (never on a local
# machine):
#
#   asm6f   6502 assembler, built from freem/asm6f source
#   fceux    NES emulator for the Lua proof harness - taken from the official
#           upstream release as a single-file AppImage and unpacked (no FUSE,
#           no apt round-trip, which stalled the hosted runners)
#   xvfb     virtual X server so FCEUX can open a window headlessly
#   ffmpeg   video/audio post-processing
#   jq       workflow helpers
#
# Every phase is timed and bounded: a stalled download must fail fast instead
# of burning the job timeout.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
phase() { echo "=== $* at $(date -u +%H:%M:%S)"; }

APT_PACKAGES="xvfb ffmpeg jq xz-utils curl ca-certificates"

phase "apt update"
if ! timeout 150 sudo -E apt-get update -qq -o Acquire::Retries=1; then
  echo "WARN: apt update did not finish in 150s (mirror stall) - trying the install anyway"
fi

phase "apt install $APT_PACKAGES"
timeout 240 sudo -E apt-get install -y -qq \
  -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
  -o Acquire::Retries=1 $APT_PACKAGES || echo "WARN: apt install was incomplete"

phase "verify xvfb / ffmpeg"
command -v xvfb-run
command -v ffmpeg && ffmpeg -version | head -1
command -v jq

phase "assemble FCEUX from the official upstream release"
EMU_SRC=/opt/fceux.appimage/fceux
if [ ! -x "$EMU_SRC" ]; then
  TMP=$(mktemp -d)
  URL=$(curl -s --max-time 30 https://api.github.com/repos/TASEmulators/fceux/releases/latest \
        | jq -r '[.assets[] | select(.name | test("Linux.*x86_64.*\\.AppImage"; "i"))][0].browser_download_url // empty')
  echo "asset: ${URL:-none}"
  if [ -z "$URL" ]; then
    URL=$(curl -s --max-time 30 https://api.github.com/repos/TASEmulators/fceux/releases \
          | jq -r '[.assets[]? | select(.name | test("Linux.*x86_64.*\\.AppImage"; "i"))][0].browser_download_url // empty')
  fi
  if [ -n "$URL" ]; then
    curl -fsSL --retry 2 --max-time 240 -o "$TMP/fceux.AppImage" "$URL"
    chmod +x "$TMP/fceux.AppImage"
    ( cd "$TMP" && ./fceux.AppImage --appimage-extract > /dev/null 2>&1 ) || true
    if [ -d "$TMP/squashfs-root" ]; then
      sudo rm -rf /opt/fceux.appimage
      sudo mv "$TMP/squashfs-root" /opt/fceux.appimage
      echo "appimage unpacked to /opt/fceux.appimage"
    fi
    rm -rf "$TMP"
  else
    echo "WARN: no upstream AppImage asset found"
  fi
fi

phase "verify the emulator"
if [ ! -x "$EMU_SRC" ]; then
  # last resort: the distro package (may be absent on this image)
  timeout 120 sudo -E apt-get install -y -qq fceux || true
  if command -v fceux > /dev/null 2>&1; then
    sudo mkdir -p /opt/fceux.appimage
    sudo ln -sf "$(command -v fceux)" /opt/fceux.appimage/fceux
  fi
fi
cat > /opt/fceux.appimage/run.sh <<'SH'
#!/bin/sh
# headless FCEUX wrapper: libraries from the unpacked AppImage, X through Xvfb
HERE=/opt/fceux.appimage
export LD_LIBRARY_PATH="$HERE/lib:$HERE/usr/lib:$HERE/usr/lib/x86_64-linux-gnu:$HERE/usr/lib/x86_64-linux-gnu/pulseaudio:${LD_LIBRARY_PATH:-}"
if [ -x "$HERE/AppRun" ]; then exec "$HERE/AppRun" "$@"; fi
exec "$HERE/usr/bin/fceux" "$@"
SH
sudo chmod +x /opt/fceux.appimage/run.sh
/opt/fceux.appimage/run.sh --help 2>&1 | head -3 || echo "WARN: fceux --help failed"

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
