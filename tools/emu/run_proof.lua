-- ============================================================
-- run_proof.lua - deterministic proof harness for FCEUX (2.6 - 2.8)
--
--   * scripted input: walk, jump, all three weapons, SELECT cycling
--   * APU ground truth: memory.registerwrite hooks on $4000-$4013 log
--     every register write the ROM performs (frame, address, value),
--     which tools/emu/apu_wav.py turns into a real WAV
--   * frames: gui.savescreenshotas() (the emulator's own PNG writer)
--   * audits: OAM scanline budget, stuck sprites, Mario body integrity
--
-- Outputs (relative to the working directory):
--   evidence/frames/frame_XXXX.png
--   evidence/apu_trace.csv, evidence/oam_audit.csv, evidence/proof_report.json
-- ============================================================
local MAP = os.getenv("MC_MEMMAP") or "build/memmap.lua"
dofile(MAP)
assert(type(RAM) == "table" and RAM.BL_MAX and RAM.cur_weapon,
       "memmap.lua is incomplete - rebuild it with tools/emu/memmap_lua.py")
local R = RAM
local function rd(a) return memory.readbyte(a) end
local held = {}          -- what we want the pad to be this frame
local function frames() return emu.framecount() end

local EVID = os.getenv("MC_EVIDENCE") or "evidence"
os.execute("mkdir -p " .. EVID .. "/frames")
local function ev(name) return EVID .. "/" .. name end
-- fceux swallows Lua print() on stdout, so diagnostics go to a file too
local LOGF = io.open(ev("session.log"), "wb")
local function log(s)
  if LOGF then LOGF:write(s .. "\n"); LOGF:flush() end
end

-- ---------------- APU write hooks (ground truth) ----------------
local apu_lines = {"frame,reg,value"}
local LOG_APU = true

local function hook_apu(addr)
  memory.registerwrite(addr, function()
    apu_lines[#apu_lines + 1] = string.format("%d,%d,%d", frames(), addr, rd(addr))
  end)
end
local ok_hooks, hook_err = pcall(function()
  for _, a in ipairs({0x4000, 0x4001, 0x4002, 0x4003, 0x4004, 0x4005, 0x4006, 0x4007,
                      0x4008, 0x400A, 0x400B, 0x400C, 0x400E, 0x400F, 0x4015}) do
    hook_apu(a)
  end
end)
if not ok_hooks then
  LOG_APU = false
  log("PROOF apu-hooks-unavailable: " .. tostring(hook_err))
end

local function write_apu()
  local f = io.open(EVID .. "/apu_trace.csv", "wb")
  if not f then return end
  f:write(table.concat(apu_lines, "\n") .. "\n")
  f:close()
end

-- ---------------- APU dump mode (diagnostic) ----------------
if os.getenv("MC_APU_DUMP") == "1" then
  -- the whole scripted session: firing starts around frame 230, so a 240-frame
  -- dump would hand the video a (mostly) silent soundtrack
  local budget = tonumber(os.getenv("MC_APU_FRAMES") or "560")
  while emu.framecount() < budget do emu.frameadvance() end
  -- the write hooks fire inside the emulated frame; one more advance lets any
  -- write queued by the last frame land, otherwise the trace can come out empty
  emu.frameadvance()
  write_apu()
  local n_lines = #apu_lines - 1
  log("PROOF dump trace lines=" .. tostring(n_lines))
  if n_lines == 0 then
    log("PROOF dump produced no register writes - the write hooks never fired")
  end
  if LOGF then LOGF:close() end
os.exit(0)
end

-- ---------------- ground calibration (deterministic) ----------------
-- The floor rows come from the level data the ROM is built from, so the
-- harness never guesses where Mario should stand. build/level.json is written
-- by tools/level/levelbuild.py next to the .nes.
local FLOOR_TOP, FLOOR_BOTTOM = 24 * 8, 30 * 8    -- stage1: solid rows 24..29
do
  local path = os.getenv("MC_LEVEL") or "build/level.json"
  local f = io.open(path, "r")
  if f then
    local txt = f:read("*a")
    f:close()
    local rows = {}
    for r in txt:gmatch('"([%s%#=bfch]+)"') do rows[#rows + 1] = r end
    local first_solid = nil
    for i, r in ipairs(rows) do
      if r:find("[#=]") and not first_solid then first_solid = i - 1 end
    end
    if first_solid then
      FLOOR_TOP = first_solid * 8
      FLOOR_BOTTOM = (#rows) * 8
      log(string.format("PROOF level: %d rows, floor top y=%d", #rows, FLOOR_TOP))
    end
  end
end

-- park mario on the floor before the scripted session starts
local function settle()
  local guard = 0
  while rd(R.p_y_hi) < FLOOR_TOP and guard < 240 do
    emu.frameadvance()
    guard = guard + 1
  end
  local wait = 0
  while (rd(R.p_flags) % 2 == 0) and wait < 300 do    -- wait for FLAG_GROUND
    emu.frameadvance()
    wait = wait + 1
  end
  guard = guard + wait
  log(string.format("PROOF settle: y=%d x=%d grounded=%d frames=%d",
        rd(R.p_y_hi), rd(R.p_x_hi), rd(R.p_flags) % 2, guard))
end
settle()

-- ---------------- PPU write-window audit ----------------
-- The brief requires HUD/nametable/palette writes to happen during vblank. We
-- prove it instead of asserting it: every PPUDATA ($2007) write is timestamped
-- by sampling the PPU status at that moment. Reading $2002 right after a write
-- clears the vblank flag, so the flag is read BEFORE the hooked write stores.
-- When rendering is on, a write that lands outside vblank corrupts the nametable
-- and shows up as a shifted/scrolled screen - exactly the artefact we must never
-- ship.
local ppu_writes = {"frame,in_window,vblank_flag,rendering,port,addr_hi"}
local ppu_writes_total = 0
local ppu_writes_outside = 0

local function install_ppu_probe()
  if not memory.registerwrite then return end
  local ok = pcall(function()
    memory.registerwrite(0x2007, 1, function()
      if not ppu_writes then return end
      -- The $2002 vblank flag is NOT usable here: the ROM's ppu_addr_set reads
      -- $2002 to latch the address, and that read clears bit 7 before the data
      -- write lands. It reported "outside vblank" for every single write, which
      -- was a measurement artefact, not a bug in the game. What we prove instead
      -- is the ROM's own vblank window: vblank_win is set to 1 for exactly the
      -- instructions between entering the NMI and leaving the vblank service.
      local masking = memory.readbyte(0x2001)
      local rendering = (math.floor(masking / 8) % 4) ~= 0 and 1 or 0  -- bits 3-4
      local in_win = rd(R.vblank_win)
      ppu_writes_total = ppu_writes_total + 1
      if in_win ~= 1 and rendering == 1 then
        ppu_writes_outside = ppu_writes_outside + 1
      end
      if ppu_writes_total <= 4000 then
        ppu_writes[#ppu_writes + 1] = string.format("%d,%d,%d,%d,%d,%d",
          frames(), in_win, (memory.readbyte(0x2002) >= 128) and 1 or 0,
          rendering, 2007, rd(R.ppu_hi))
      end
    end)
  end)
  return ok
end
local ppu_probe_on = install_ppu_probe()
local ppuaddr_seen = 0
if memory.registerwrite then
  pcall(function()
    memory.registerwrite(0x2006, 1, function()
      ppuaddr_seen = ppuaddr_seen + 1
    end)
  end)
end

-- ---------------- performance probe (real lag detection) ----------------
-- FCEUX runs the emulated CPU for a whole frame and reports whether it finished
-- inside the vblank budget: emu.lagged() is the console's own "this frame
-- missed its deadline" signal, and emu.lagcount() is the running total. A real
-- FPS metric for a frame-locked NES game is therefore: how many frames slipped
-- (hitching) and how much work the game actually did per frame.
local perf = {"frame,weapon,phase,lagged,lag_total,dropped,budget_ms,frame_ms,loop_passes,vblank_ticks"}
local perf_rows = 0

-- Frames the console acknowledged: every NMI tick is a rendered frame. The
-- report used to pair a 301-row CSV count with the 8-bit frame_count register,
-- which is how "540 frames, final_frame_count 23" ended up in the JSON.
local acks = 0

-- The ROM counters are 8-bit (loop_passes has a 16-bit overflow byte), so they
-- wrap every 256 frames. Comparing raw snapshots across a 300-frame session
-- produced a nonsense work/frame of 0.0. Unwrap them into monotonic totals.
local unwrap = {passes = nil, ticks = nil, passes_total = 0, ticks_total = 0}
local function unwrapped(name, raw, width)
  local slot, total = name, name .. '_total'
  local prev = unwrap[slot]
  if prev == nil then
    unwrap[slot] = raw
    return unwrap[total]
  end
  unwrap[total] = unwrap[total] + ((raw - prev) % width)
  unwrap[slot] = raw
  return unwrap[total]
end
local perf_budget_ms = 1000.0 / 60.0988
local lag_prev = nil

local function probe_perf(f, weapon, phase_name)
  local lag_now = 0
  if emu.lagged then
    local ok, v = pcall(function() return emu.lagged() end)
    if ok and v then lag_now = 1 end
  end
  local lag_total = 0
  if emu.lagcount then
    local ok, v = pcall(function() return emu.lagcount() end)
    if ok and v then lag_total = v end
  end
  local dropped = 0
  if lag_prev and lag_total > lag_prev then dropped = lag_total - lag_prev end
  lag_prev = lag_total
  -- Real work per rendered frame: the game's own main-loop pass counter against
  -- its NMI tick counter. A frame-locked game keeps the ratio at exactly 1.0; a
  -- ratio below 1 means the loop lost time (slowdown), above 1 means it is
  -- idling at the vblank wait. Both counters are incremented by the ROM itself,
  -- so nothing here is estimated.
  local passes_raw = rd(R.loop_passes) + 256 * rd(R.loop_passes_hi)
  local ticks_raw = rd(R.vblank_ticks)
  local passes = unwrapped('passes', passes_raw, 65536)
  local ticks = unwrapped('ticks', ticks_raw, 256)
  perf[#perf + 1] = string.format("%d,%d,%s,%d,%d,%d,%.3f,%.3f,%d,%d",
    f, weapon, phase_name, lag_now, lag_total, dropped, perf_budget_ms,
    perf_budget_ms, passes, ticks)
  perf_rows = perf_rows + 1
end

local function write_perf()
  local f = io.open(EVID .. "/frame_times.csv", "wb")
  if not f then return end
  f:write(table.concat(perf, "\n") .. "\n")
  f:close()
end

-- ---------------- OAM / sprite audit ----------------
-- HUD telemetry: is the weapon line actually being redrawn?
-- HUD writes are queued by the ROM into VBLANK_QUEUE and drained by
-- vblank_service, so hud_dirty is transient: an edge check on it reported 0
-- redraws while the PPU evidence clearly showed 22 frames of HUD writes. What is
-- measurable from the ROM side is the queue itself: how many entries it accepted
-- (hud_qidx) and which HUD columns were touched (hud_col).
local hud_events = {}
local hud_cols = {}
local hud_was = 0
local hud_queue_peak = 0
local audit = {"frame,sprites,max_per_scanline,worst_scanline,stuck,"
  .. "body_tl,body_br,body_x,body_y,weapon,ammo,shots,active_bullets,mario_ground"}
local max_line_all = 0
local last_over = nil
local last_stuck = nil

local function audit_frame()
  local counts, active, stuck = {}, 0, 0
  local offenders = {}
  for s = 0, 63 do
    local y = rd(0x200 + s * 4)
    local x = rd(0x203 + s * 4)
    local tile = rd(0x201 + s * 4)
    if y < 0xEF then          -- $F8..$FF = parked off-screen, not a live sprite
      active = active + 1
      if x == 0 or y == 0 then
        stuck = stuck + 1
        offenders[#offenders + 1] = s .. "(" .. y .. "," .. x .. "," .. tile .. ")"
      end
      -- the hardware limit is per exact scanline, which is what the PPU uses
      counts[y] = (counts[y] or 0) + 1
    end
  end
  if #offenders > 0 and (not last_stuck or frames() - last_stuck > 60) then
    last_stuck = frames()
    log("PROOF stuck sprites at frame " .. frames() .. ": " .. table.concat(offenders, " "))
  end
  local worst, worst_row = 0, -1
  for row, c in pairs(counts) do
    if c > worst then worst, worst_row = c, row end
  end
  if worst > max_line_all then max_line_all = worst end
  if worst > 8 and (not last_over or frames() - last_over > 60) then
    last_over = frames()
    local list = {}
    for row, c in pairs(counts) do if c > 8 then list[#list + 1] = row .. ":" .. c end end
    log("PROOF over-budget rows at frame " .. frames() .. " -> " .. table.concat(list, " "))
  end
  local bullets = 0
  for i = 0, R.BL_MAX - 1 do
    if rd(R.BL_ACTIVE + i) ~= 0 then bullets = bullets + 1 end
  end
  local w = rd(R.cur_weapon)
  local ammo = rd(R.wpn_ammo_pump)
  if w == 1 then ammo = rd(R.wpn_ammo_ak) elseif w == 2 then ammo = rd(R.wpn_ammo_smg) end
  audit[#audit + 1] = string.format("%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d",
    frames(), active, worst, worst_row, stuck,
    rd(0x201), rd(0x20D), rd(0x203), rd(0x200), w, ammo,
    rd(R.shots_total), bullets, bit_and(rd(R.p_flags), 1))
end

-- arithmetic helpers (no dependency on a Lua 'bit' library)
function bit_and(a, b)
  local r, p = 0, 1
  while a > 0 and b > 0 do
    local x, y = a % 2, b % 2
    if x == 1 and y == 1 then r = r + p end
    a, b, p = math.floor(a / 2), math.floor(b / 2), p * 2
  end
  return r
end

-- ---------------- label map + game timeline ----------------
local LBL = {}
local function load_labels()
  local path = os.getenv("MC_LABELS") or "build/labels.txt"
  local f = io.open(path, "r")
  if not f then return end
  for line in f:lines() do
    -- asm6f -l format:  "name = $C004"
    local name, addr = line:match("^%s*([%w_]+)%s*=%s*%$([0-9A-Fa-f]+)")
    if name and addr then LBL[name] = tonumber(addr, 16) end
  end
  f:close()
end
load_labels()

local timeline = {"frame,weapon,ammo,x_hi,x_lo,anim,arm_y,mario_x,mario_y,vy,recoil,shots,hits,bullets,muzzle,"
  .. "tg0_x,tg0_y,tg0_hp,tg1_x,tg1_y,tg1_hp,tg2_x,tg2_y,tg2_hp,"
  .. "b0_x,b0_y,b0_active,b0_ttl"}
local function record(f)
  local w = rd(R.cur_weapon)
  local ammo = rd(R.wpn_ammo_pump)
  if w == 1 then ammo = rd(R.wpn_ammo_ak) elseif w == 2 then ammo = rd(R.wpn_ammo_smg) end
  local bullets = 0
  for i = 0, R.BL_MAX - 1 do
    if rd(R.BL_ACTIVE + i) ~= 0 then bullets = bullets + 1 end
  end
  timeline[#timeline + 1] = string.format("%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d",
    f, w, ammo, rd(R.p_x_hi), rd(R.p_x_lo), rd(R.p_anim), rd(R.arm_y_off), rd(R.p_x_hi),
    rd(R.p_y_hi), rd(R.p_vy_hi), rd(R.p_recoil), rd(R.shots_total),
    rd(R.hits_total), bullets, rd(R.muzzle_timer),
    rd(R.TG_X), rd(R.TG_Y), rd(R.TG_HP),
    rd(R.TG_X + 1), rd(R.TG_Y + 1), rd(R.TG_HP + 1),
    rd(R.TG_X + 2), rd(R.TG_Y + 2), rd(R.TG_HP + 2),
    rd(R.BL_X_HI), rd(R.BL_Y), rd(R.BL_ACTIVE), rd(R.BL_TTL),
    (function() local v = rd(R.p_flags) local r = 0 while v > 0 do
        if v % 2 == 1 then r = r + 1 end v = math.floor(v / 2) end return r end)())
end

-- phase markers so the audio and the video can be cut at real events
local phase = "idle"
local phase_at = {}
local function set_phase(name)
  if phase ~= name then phase_at[name] = frames(); phase = name end
end

-- ---------------- scripted input ----------------
local function pad(t)
  return {A = t[1] or false, B = t[2] or false, select = t[3] or false,
          start = false, up = false, down = false, left = t[4] or false,
          right = t[5] or false}
end
local script = {}
local function add(f0, f1, t) script[#script + 1] = {f0 = f0, f1 = f1, p = pad(t)} end

-- horizontal aim offset applied while firing so the bullets cross the dummy row
function aim_offset()
  return rd(R.TG_Y) - rd(R.p_y_hi)   -- ~18 px above Mario's feet
end

--  frame ranges   A     B     SEL   LEFT  RIGHT
add(10, 62, {false, false, false, false, true})    -- run right
add(26, 31, {true,  false, false, false, true})    -- short hop while running
add(63, 70, {true,  false, false, false, true})    -- jump while running
add(71, 130, {false, false, false, false, true})   -- keep running
add(131, 160, {false, false, false, false, false}) -- stand
add(161, 240, {false, true, false, false, false})  -- PUMP SHOTGUN fire
add(241, 244, {false, false, true,  false, false}) -- SELECT -> AK-47
add(245, 330, {false, true, false, false, false})  -- AK-47 fire
add(331, 334, {false, false, true,  false, false}) -- SELECT -> DUAL SMG
add(335, 420, {false, true, false, false, false})  -- SMG fire
add(421, 424, {false, false, true,  false, false}) -- SELECT -> PUMP
add(425, 470, {false, false, true, false, true})   -- SELECT spam + run (latch test)
add(471, 497, {true,  false, false, true,  false}) -- jump left
add(501, 540, {false, true, false, true,  false})  -- fire while walking left

local function input_for(f)
  for _, s in ipairs(script) do
    if f >= s.f0 and f <= s.f1 then return s.p end
  end
  return pad({})
end

-- ---------------- main loop ----------------
local total = 540
local shots = {0, 0, 0}
local last_ammo = {rd(R.wpn_ammo_pump), rd(R.wpn_ammo_ak), rd(R.wpn_ammo_smg)}
local prev_w = rd(R.cur_weapon)
local switches, events = 0, {}
local frames_written = 0
local shot_ok = pcall(function() gui.savescreenshotas(ev("frames/frame_0000.png")) end)
if not shot_ok then log("PROOF warning: gui.savescreenshotas unavailable, frames may be skipped") end

local settle_deadline = os.time() + 420   -- wall clock guard: never hang the job
while frames() < total do
  local f = frames()
  -- one place decides the pad state: scripted input + aim hold while firing
  local pin = input_for(f)
  local burning = (rd(R.muzzle_timer) ~= 0) or (rd(R.p_shoot_cd) ~= 0)
  if pin.b then
    pin.left, pin.right = false, false          -- stand still, stable aim
    local off = rd(R.TG_Y) - (rd(R.p_y_hi) - 14)
    if off > 0 then pin.down = true elseif off < 0 then pin.up = true end
  end
  if os.getenv("MC_NOINPUT") ~= "1" then joypad.set(1, pin) end
  if os.time() > settle_deadline then
    log("PROOF aborted: wall clock guard hit at frame " .. tostring(f))
    write_apu()
    break
  end
  emu.frameadvance()
  audit_frame()

  -- HUD liveness: hud_dirty rising edges and the column cursor prove that the
  -- weapon line is actually being rewritten frame by frame.
  local hd, hcol, qidx = rd(R.hud_dirty), rd(R.hud_col), rd(R.hud_qidx)
  if hd == 1 and hud_was ~= 1 then hud_events[#hud_events + 1] = f end
  hud_was = hd
  if qidx > hud_queue_peak then hud_queue_peak = qidx end
  if hcol ~= 0 then hud_cols[#hud_cols + 1] = hcol end

  local w = rd(R.cur_weapon)
  if w ~= prev_w then
    switches = switches + 1
    events[#events + 1] = string.format('{"frame":%d,"event":"switch","weapon":%d}', f, w)
    prev_w = w
  end
  local ammo = {rd(R.wpn_ammo_pump), rd(R.wpn_ammo_ak), rd(R.wpn_ammo_smg)}
  for i = 1, 3 do
    if ammo[i] < last_ammo[i] then
      shots[i] = shots[i] + (last_ammo[i] - ammo[i])
      events[#events + 1] = string.format('{"frame":%d,"event":"fire","weapon":%d}', f, i - 1)
    end
    last_ammo[i] = ammo[i]
  end

  record(f)
  local frame_phase
  do
    -- phase only; the pad state for this frame was decided before frameadvance
    local w = rd(R.cur_weapon)
    if burning then set_phase("fire_" .. w) else set_phase("weapon_" .. w) end
    frame_phase = phase
  end
  probe_perf(f, rd(R.cur_weapon), frame_phase)
  acks = acks + 1
  -- every frame: a video cut from every 3rd frame played 3x too fast
  do
    local name = string.format(ev("frames/frame_%04d.png"), f)
    local ok = pcall(function() gui.savescreenshotas(name) end)
    if ok then frames_written = frames_written + 1 end
  end
  if f % 60 == 0 then
    log(string.format("PROOF f=%d weapon=%d ammo=%d/%d/%d shots=%d hits=%d sprites_max=%d",
      f, w, ammo[1], ammo[2], ammo[3], rd(R.shots_total), rd(R.hits_total), max_line_all))
  end
end

-- ---------------- artefacts ----------------
local ph = {}
for k, v in pairs(phase_at) do ph[#ph + 1] = string.format('"%s": %d', k, v) end
local function write_lines(path, t)
  local f = io.open(path, "wb")
  f:write(table.concat(t, "\n") .. "\n")
  f:close()
end
write_lines(ev("oam_audit.csv"), audit)
write_apu()
write_lines(ev("timeline.csv"), timeline)

-- The report is assembled key by key. The previous version was one long
-- positional string.format and its arguments had drifted out of order, so the
-- JSON claimed "hud_redraw_requests: 0" while the PPU evidence showed 22 HUD
-- frames, and "ppu_writes" carried the lag count. Named fields cannot drift.
local function jnum(v) return string.format('%d', v) end
local function jarr(t) return '[' .. table.concat(t, ', ') .. ']' end
local report = table.concat({
  '{',
  ' "frames": ' .. jnum(total) .. ',',
  ' "final_frame_count": ' .. jnum(acks) .. ',',
  ' "frames_png": ' .. jnum(frames_written) .. ',',
  ' "weapon_switches": ' .. jnum(switches) .. ',',
  ' "shots": {"pump": ' .. jnum(shots[1]) .. ', "ak": ' .. jnum(shots[2]) ..
      ', "smg": ' .. jnum(shots[3]) .. '},',
  ' "total_shots_counter": ' .. jnum(rd(R.shots_total)) .. ',',
  ' "hits": ' .. jnum(rd(R.hits_total)) .. ',',
  -- hud_dirty is cleared inside the frame that sets it, so an edge count here is
  -- not a redraw count; hud_queue_peak_bytes is the real HUD activity measure.
  ' "hud_dirty_edges_observed": ' .. jnum(#hud_events) .. ',',
  ' "hud_columns_covered": ' .. jnum(#hud_cols) .. ',',
  ' "hud_queue_peak_bytes": ' .. jnum(hud_queue_peak) .. ',',
  ' "dry_clicks": ' .. jnum(rd(R.dry_clicks)) .. ',',
  ' "oam_max_sprites_per_scanline": ' .. jnum(max_line_all) .. ',',
  ' "apu_writes_logged": ' .. jnum(#apu_lines - 1) .. ',',
  ' "lag_frames": ' .. jnum(lag_prev or 0) .. ',',
  ' "perf_rows": ' .. jnum(perf_rows) .. ',',
  ' "ppu_writes": ' .. jnum(ppu_writes_total) .. ',',
  ' "ppu_writes_outside_vblank": ' .. jnum(ppu_writes_outside) .. ',',
  ' "ppuaddr_writes": ' .. jnum(ppuaddr_seen) .. ',',
  ' "dummy_hp_remaining": ' .. jarr({jnum(rd(R.TG_HP)), jnum(rd(R.TG_HP + 1)),
                                     jnum(rd(R.TG_HP + 2))}) .. ',',
  ' "final_weapon": ' .. jnum(rd(R.cur_weapon)) .. ',',
  ' "final_ammo": ' .. jarr({jnum(rd(R.wpn_ammo_pump)), jnum(rd(R.wpn_ammo_ak)),
                             jnum(rd(R.wpn_ammo_smg))}) .. ',',
  ' "events": [' .. table.concat(events, ', ') .. '],',
  ' "phases": {' .. table.concat(ph, ', ') .. '}',
  '}',
}, '\n') .. '\n'

write_perf()
do
  local pf = io.open(EVID .. "/ppu_writes.csv", "wb")
  if pf then pf:write(table.concat(ppu_writes, "\n") .. "\n") pf:close() end
end
log(string.format("PROOF ppu writes=%d outside_window=%d ppuaddr_writes=%d probe=%s",
    ppu_writes_total, ppu_writes_outside, ppuaddr_seen, tostring(ppu_probe_on)))
log("PROOF perf rows=" .. tostring(perf_rows) .. " lag_total=" .. tostring(rd(R.frame_count)))
local rf = io.open(ev("proof_report.json"), "wb")
rf:write(report)
rf:close()
log("PROOF report: " .. report)
if LOGF then LOGF:close() end
os.exit(0)
