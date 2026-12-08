# Changelog

## v0.1.0 — first working core
- NROM-128 ROM (16 KiB PRG / 8 KiB CHR) assembled with asm6f, 8x8 2bpp tiles
  generated from text art (`assets/tiles/*.txt` → `assets/chr/*.chr`).
- 16x16 Mario with SMB-style run/jump physics, arms + recoil animation.
- Three data-driven weapons (Pump Shotgun, AK-47, Metal Slug style dual SMG)
  with ammo, cooldown, fan-out spread and per-weapon APU fire sounds.
- `SELECT` cycles the weapons once per press, HUD shows icon + ammo.
- Proof pipeline: headless emulator session → PNG frames → MP4/GIF, APU
  register trace → WAV, OAM/scanline audit report.
