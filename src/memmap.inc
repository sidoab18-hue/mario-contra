; ============================================================
; mario-contra - hardware / memory map (single source of truth)
; Consumed by src/*.asm and parsed by tools/emu/*.lua (constants
; are NOT duplicated in the harness: it reads this file).
; ============================================================

; ---- registers ----
PPUCTRL   = $2000
PPUMASK   = $2001
PPUSTATUS = $2002
OAMADDR   = $2003
OAMDATA   = $2004
OAMDMA    = $4014
PPUSCROLL = $2005
PPUADDR   = $2006
PPUDATA   = $2007
APU_STATUS= $4015
JOY1      = $4016
JOY2      = $4017

; ---- buttons ----
BTN_A      = %10000000
BTN_B      = %01000000
BTN_SELECT = %00100000
BTN_START  = %00010000
BTN_UP     = %00001000
BTN_DOWN   = %00000100
BTN_LEFT   = %00000010
BTN_RIGHT  = %00000001

FLAG_GROUND = %00000001
FLAG_LEFT   = %00000010
FLAG_JUMPH  = %00000100

; ---- zero page ----
frame_count   = $10
nmi_ready     = $11
ppu_ctrl_sh   = $12
scroll_x      = $13
pad_cur       = $14
pad_new       = $15
pad_prev      = $16
tmp0          = $17
tmp1          = $18
tmp2          = $19
tmp3          = $1A
tmp4          = $ED           ; legal again: the vblank queue moved to $0300
tmp5          = $EE
ppu_lo        = $1B
ppu_hi        = $1C
wrk_lo        = $1D
wrk_hi        = $1E
nt_ptr        = $E6           ; 16-bit pointer (nt_ptr+1 is its high byte):
nt_ptr_hi     = $E7           ; two consecutive free bytes, proven by validate_data.py
line_mark     = $E9           ; scratch (moved off $F8 to free a pair for nt_ptr)
line_count    = $EA           ; scratch: sprites seen on that scanline
level_idx     = $EB           ; scratch: level upload cursor (0..959)
level_pages   = $EC           ; scratch: level upload page counter

; ---- performance counters (free zero-page bytes; see validate_data.py, which
;      now fails the build if any symbol here overlaps another one) ----
loop_passes    = $FC          ; 16-bit: main-loop passes completed (work done)
loop_passes_hi = $FD
vblank_ticks   = $FE          ; NMI ticks since reset (frames rendered)
vblank_win     = $FF          ; 1 while inside the NMI/vblank service, else 0

; ---- player (16-bit 8.8 fixed point world position) ----
p_x_lo        = $20
p_x_hi        = $21
p_y_lo        = $22
p_y_hi        = $23
p_vx_lo       = $24
p_vx_hi       = $25
p_vy_lo       = $26
p_vy_hi       = $27
p_flags       = $28
p_anim        = $29
p_anim_frame  = $2A
p_shoot_cd    = $2B
p_recoil      = $2C
p_kick        = $2D
p_hit_flash   = $2E
p_health      = $2F

; ---- weapon system ----
cur_weapon    = $30
wpn_timer     = $31
select_latch  = $32
wpn_ammo_pump = $33
wpn_ammo_ak   = $34
wpn_ammo_smg  = $35
muzzle_timer  = $36
hits_total    = $38
shots_total   = $39
dry_clicks    = $3A
arm_y_off     = $3B

; ---- bullets: 12 slots, parallel arrays ----
BL_MAX        = 12
BL_X_LO       = $40           ; 12 bytes : fract part of 8.8 world x
BL_X_HI       = $4C           ; 12 bytes : pixel part
BL_Y          = $58           ; 12 bytes
BL_VX         = $64           ; 12 bytes : speed px/frame (magnitude)
BL_DIR        = $70           ; 12 bytes : 0 = right, 1 = left
BL_TTL        = $7C           ; 12 bytes
BL_KIND       = $88           ; 12 bytes : 0 pump, 1 ak, 2 smg
BL_ACTIVE     = $94           ; 12 bytes
BL_INDEX      = $A0           ; scratch

; ---- targets (3 practice dummies, 16x16) ----
TG_MAX        = 3
TG_X          = $A1           ; 3 bytes
TG_Y          = $A4           ; 3 bytes
TG_HP         = $A7           ; 3 bytes
TG_FLASH      = $AA           ; 3 bytes
TG_ALIVE      = $AD           ; 3 bytes
TG_INDEX      = $F4           ; scratch: dummy under test

; ---- PPU write queue (written during vblank only) ----
; 32 entries * [hi, lo, tile] = 96 bytes. It lives at $0300, directly above the
; OAM shadow page: at $B0 it ran straight through the stack page at $0100 and
; collided with tmp4/tmp5. validate_data.py now proves the placement.
VBLANK_QUEUE  = $0300
QUEUE_BYTES   = 96
hud_qidx      = $F0           ; queue write cursor
hud_col       = $F1           ; HUD column cursor
hud_dirty     = $F2           ; 1 = weapon line needs a redraw
VBLANK_QUEUE_END = $0360       ; one past the last queue byte


; ---- OAM shadow page (standard, DMA'd every frame) ----
OAM_SHADOW    = $0200
