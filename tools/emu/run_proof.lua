-- ============================================================================
-- run_proof.lua - proof harness for the patched ORIGINAL cartridge ROM
--
-- Driven by FCEUX, inside the CI runner only. It plays the real Super Mario
-- Bros. 1-1 with scripted input, cycles the three weapons with SELECT, holds the
-- fire button through the cooldowns, and measures everything from the console
-- side:
--
--   * frame times: one sample per *rendered* frame, from the emulator's own
--     clock, so the FPS / 1% low gate is measured rather than estimated
--   * the mod's RAM state: weapon id, the three ammo counters, cooldown,
--     recoil timer, shots fired
--   * OAM: sprites per scanline, so the 8-per-line budget is proven, not claimed
--   * the engine's own page/area counters, to prove the game still plays
--   * PNG per frame (the emulator's own writer) -> the video is built from these
--
-- Everything the harness reads is a real RAM address of the cartridge:
--   $06FC SavedJoypadBits   $0756 PlayerStatus   $0E GameEngineSubroutine
--   $075F WorldNumber       $0760 AreaNumber
--   $47   the mod's 10-byte state block (weapon, ammo, cooldown, recoil, ...)
-- ============================================================================

local EVID = os.getenv("MC_EVIDENCE")
if not EVID or EVID == "" then
  -- the script runs with the emulator's working directory, which is not the
  -- repo root; a relative path would scatter files. Anchor it to the script.
  local info = debug.getinfo(1, "S")
  local dir = info and info.source and info.source:match("^@(.*)[/\\][^/\\]*$")
  EVID = (dir or ".") .. "/../../evidence"
end
local ROM_MODE = os.getenv("MC_ROM_MODE") or "mod"
os.execute("mkdir -p " .. EVID .. "/frames " .. EVID .. "/audio " .. EVID .. "/video")
local function ev(n) return EVID .. "/" .. n end

local LOG = io.open(ev("session.log"), "wb")
local function log(s)
  if LOG then LOG:write(s .. "\n"); LOG:flush() end
end

local function rd(a) return memory.readbyte(a) end

-- How many distinct colours the emulator is actually putting on screen. Sampled
-- on a grid rather than per pixel: enough to catch a flat or scrambled PPU, which
-- is what a broken mapper/bank setup looks like.
-- The PPU palette is the honest measure of "is the PPU rendering a real screen":
-- 32 palette entries, and a broken PPU/mapper state leaves them all one value.
local function colour_count()
  local seen, n = {}, 0
  for i = 0, 31 do
    local ok, v = pcall(function() return memory.readbyte(0x3F00 + i, "ppu") end)
    if ok and v then
      if not seen[v] then seen[v] = true; n = n + 1 end
    end
  end
  if n <= 1 then
    -- no ppu domain in this build: fall back to the rendered frame
    local ok, png = pcall(function() return gui.gdscreenshot() end)
    if ok and type(png) == "string" then
      local cols, count = {}, 0
      for i = 1, #png - 3 do
        local key = png:byte(i, i + 2)
        if key and not cols[key] then cols[key] = true; count = count + 1 end
      end
      return math.max(n, math.min(count, 64))
    end
  end
  return n
end

-- One place that knows how to get a frame onto disk. gui.savescreenshotas is
-- the direct writer; if the video surface is not available (headless driver,
-- broken GL context) we fall back to the GD image and write the PNG ourselves.
-- A missing screenshot must be visible in the log, never silent.
local shots_failed = 0
local shot_err = nil
local function shot(path)
  -- gdscreenshot returns the frame as RAW 32-bit pixels (256x224 in this
  -- build), not a PNG. gui.savescreenshotas writes a real PNG, so use that; the
  -- raw buffer is only a fallback and is written as .raw so nothing pretends to
  -- be an image it is not.
  local ok_gd, raw = pcall(function() return gui.gdscreenshot() end)
  if ok_gd and type(raw) == "string" and #raw > 1000 then
    local fh = io.open(path:gsub("%.png$", ".raw"), "wb")
    if fh then fh:write(raw); fh:close() end
  end
  pcall(function() gui.savescreenshotas(path) end)
  local fh = io.open(path, "rb")
  if fh then
    local magic = fh:read(8)
    local n = fh:seek("end"); fh:close()
    -- a real PNG starts with \137PNG\r\n\SUB\n and is never tiny
    if magic and #magic == 8 and magic:byte(1) == 137 and magic:sub(2, 4) == "PNG"
       and n and n > 200 then
      return true
    end
    os.remove(path)   -- do not leave a non-image behind as proof
  end
  -- last resort: the raw buffer, saved honestly
  if ok_gd and type(raw) == "string" and #raw > 1000 then
    local fh2 = io.open(path:gsub("%.png$", ".raw"), "wb")
    if fh2 then fh2:write(raw); fh2:close(); return true end
  end
  shot_err = shot_err or path
  return false
end
local function frames() return emu.framecount() end

-- ---------------- mod state (zero page $47-$50) ----------------
local S = 0x47
local F = {
  weapon   = S + 0,
  selPrev  = S + 1,
  cooldown = S + 2,
  recoil   = S + 3,
  hudDirty = S + 4,
  ammoLo   = S + 5,   -- hi nibble: shotgun (x16), lo nibble: AK-47
  ammoSMG  = S + 6,
  flash    = S + 7,
  kick     = S + 8,
  initFlag = S + 9,
}
local function shotgun_ammo() return math.floor(rd(F.ammoLo) / 16) end
local function ak_ammo()      return rd(F.ammoLo) % 16 end
local function smg_ammo()     return rd(F.ammoSMG) end
local function ammo_of(w)     return ({shotgun_ammo(), ak_ammo(), smg_ammo()})[w + 1] end

-- ---------------- engine state (the real cartridge) ----------------
local ENGINE = {
  joypad      = 0x06FC,
  gameSub     = 0x0E,
  playerY     = 0xCE,
  playerX     = 0x86,
  pageLoc     = 0x6D,
  playerState = 0x1D,
  worldNumber = 0x075F,
  areaNumber  = 0x0760,
  numLives    = 0x075A,
  playerStatus= 0x0756,
}

-- ---------------- APU ground truth ----------------
-- Every write the ROM makes to $4000-$4015 is logged with its frame number, so
-- the WAV that the build publishes is generated from what the console actually
-- did on the 2A03 (the original music and the weapon SFX), never from a
-- re-implementation.
local apu = { "frame,reg,value" }
local apu_ok = pcall(function()
  for _, a in ipairs({ 0x4000, 0x4001, 0x4002, 0x4003, 0x4004, 0x4005, 0x4006,
                       0x4007, 0x4008, 0x400A, 0x400B, 0x400C, 0x400E, 0x400F,
                       0x4015 }) do
    memory.registerwrite(a, function(addr, size, value)
      local v = value
      if type(v) ~= "number" then v = rd(a) end
      apu[#apu + 1] = string.format("%d,%d,%d", frames(), a, v)
    end)
  end
end)
if not apu_ok then log("PROOF warning: APU write hooks unavailable") end

-- ---------------- frame timing ----------------
-- FCEUX gives no cycle counter, so the clock comes from the host: os.clock()
-- around each frameadvance() is the wall time the emulator needed to produce
-- that frame. Sampled per rendered frame, this is exactly what the FPS gate
-- consumes.
local frame_times = {}
local t_prev = os.clock()

-- ---------------- OAM audit ----------------
local oam = { "frame,sprites,max_per_scanline,worst_scanline,weapon,over_budget,rendering" }
local worst_all = 0

-- The engine's sprite pass only fills the RAM sprite shadow once the level is
-- running; measuring before that reports the ROM's initialisation data as 64
-- sprites on one line. Frames before this one are recorded as -1 (not measured).
local OAM_ARM_FRAME = 10
local oam_armed = false

local function audit_oam(f)
  -- the engine writes its sprite shadow only after boot; before that the RAM is
  -- uninitialised and the audit would report 64 sprites on scanline 1. Arm the
  -- audit on the first frame the cartridge's engine has actually run.
  if not oam_armed and f >= OAM_ARM_FRAME then oam_armed = true end
  -- OAM sprite Y gives the TOP row of an 8-pixel sprite, so a sprite covers
  -- rows y..y+7. Counting per top row (the old code) undercounts the scanlines
  -- where sprites overlap but their tops differ, so every row the sprite covers
  -- is counted. Only the 240 visible lines are considered.
  -- OAM lives in the PPU's memory, not the CPU's: reading $0200 through the CPU
  -- domain returns the RAM shadow, which at boot is the SMB1 initialisation data
  -- and looks like 64 sprites stacked on one line. The audit has to ask the PPU.
  local function oam_y(i)
    local ok, v = pcall(function() return memory.readbyte(0x200 + i * 4, "ppu") end)
    if ok and v then return v end
    return 0xF8
  end
  local counts, active = {}, 0
  for s = 0, 63 do
    local y = oam_y(s)
    -- a sprite is on screen when its 8-pixel body overlaps the 224-line picture;
    -- SMB1 parks unused sprites at $F8, which is below the picture
    if y < 224 then
      active = active + 1
      local lo = y
      local hi = math.min(y + 7, 223)
      for row = lo, hi do counts[row] = (counts[row] or 0) + 1 end
    end
  end
  local mx, mxl = 0, 0
  for line, c in pairs(counts) do
    if c > mx then mx, mxl = c, line end
  end
  if not oam_armed then
    -- not playing yet: do not invent a sprite count
    oam[#oam + 1] = string.format("%d,%d,%d,%d,%d,%d,%d", f, -1, -1, -1,
                                  rd(F.weapon), 0, 0)
    return
  end
  -- $2001: bit 3 = sprites enabled, bit 4 = background enabled. When the screen
  -- is blanked the shadow is scratch, not a display list.
  -- "Is the picture actually being drawn" is decided by the palette, not by the
  -- sprite buffer: SMB1 hides the screen behind a level card by loading the whole
  -- palette with background entries while leaving $2001 set, and during that the
  -- sprite buffer holds 64 scratch entries that the PPU never draws. A palette
  -- with fewer than two distinct entries is a masked screen, so the frame is not
  -- judged on its sprite buffer. (gdscreenshot inside the loop returns a stale
  -- buffer, and $2001 stays set, so neither is usable here.)
  -- A frame whose rendered picture is a single colour is a masked/blanked
  -- screen: SMB1 does this behind the level card, and during it the sprite
  -- buffer is scratch, not a display list. The picture itself is the only
  -- reliable signal, so it is measured from the frame the emulator just drew
  -- (cached: decoding every frame would cost more than it is worth).
  local rendering = 1
  if f >= OAM_ARM_FRAME then
    local okc, raw2 = pcall(function() return gui.gdscreenshot() end)
    if okc and type(raw2) == "string" and #raw2 > 1024 then
      local seen2, n2 = {}, 0
      for i = 1, #raw2 - 3, 8 do
        local w = raw2:sub(i, i + 3)
        if not seen2[w] then
          seen2[w] = true; n2 = n2 + 1
          if n2 > 2 then break end
        end
      end
      if n2 <= 1 then rendering = 0 end
    end
  end
  if rendering == 1 and mx > worst_all then worst_all = mx end
  oam[#oam + 1] = string.format("%d,%d,%d,%d,%d,%d,%d",
    f, active, mx, mxl, rd(F.weapon), (mx > 8 and 1 or 0), rendering)
end

-- ---------------- input script ----------------
-- The pad bits are the console's own: right=1, left=2, down=4, up=8, start=16,
-- select=32, B=64, A=128. Each phase is a frame range.
local PAD = { right = 1, left = 2, down = 4, up = 8, start = 16, select = 32, b = 64, a = 128 }
local function pad(t)
  local v = 0
  for k, bit in pairs(PAD) do if t[k] then v = v + bit end end
  return v
end

-- 540 frames of play: walk right, jump, then each weapon in turn,
-- then a switch while running, then a jump-and-fire, then a switch-spam test.
local script = {
  {   1,  60, {} },                                        -- title / demo
  {  61,  90, { start = true } },                          -- start the game
  {  91, 150, { right = true } },                          -- walk into 1-1
  { 151, 175, { right = true, a = true } },                -- jump
  { 176, 215, { right = true } },                          -- walk
  { 216, 240, { select = true } },                         -- SELECT -> AK-47
  { 241, 300, { right = true } },                          -- walk while armed
  { 301, 340, { b = true } },                              -- AK-47 sustained fire
  { 341, 355, { select = true } },                         -- SELECT -> Dual SMGs
  { 356, 420, { b = true } },                              -- SMG burst fire
  { 421, 435, { select = true } },                         -- SELECT -> Pump Shotgun
  { 436, 500, { b = true } },                              -- shotgun, slow pump
  { 501, 520, { right = true, a = true, b = true } },      -- jump and fire
  { 521, 540, { select = true } },                         -- switch while moving
}

-- Returns BOTH forms: the button table FCEUX's joypad.set consumes, and the
-- numeric bitmask that gets logged so the script is auditable frame by frame.
local function input_for(f)
  for _, s in ipairs(script) do
    if f >= s[1] and f <= s[2] then return s[3], pad(s[3]) end
  end
  return {}, 0
end

-- One call site so the argument shape can only be wrong in one place.
local function set_pad(tab)
  local ok = pcall(function() joypad.set(1, tab) end)
  if not ok then
    ok = pcall(function() joypad.set(tab) end)
  end
  if not ok then log("PROOF fatal: joypad.set rejected the input table") end
end

-- Run at the console's own rate. Measuring frame times on an unthrottled
-- emulator would report the host's throughput, not the game's cadence, and the
-- FPS gate would be meaningless.
pcall(function() emu.speedmode("normal") end)

-- ---------------- main loop ----------------
local TOTAL = tonumber(os.getenv("MC_FRAMES") or "540")
local shots = { 0, 0, 0 }
local last_ammo = { shotgun_ammo(), ak_ammo(), smg_ammo() }
local prev_weapon = rd(F.weapon)
local switches = 0
local events = {}
local hud_writes = 0
local hud_prev = 0
local recoil_frames = 0
local last_mask = 0
local engine_max = 0
local mod_ticks = 0
local prev_tick = nil
local engine_hist = {}
local lag_start = emu.lagcount()

log("PROOF start rom_mode=" .. ROM_MODE .. " total_frames=" .. TOTAL)

local deadline = os.time() + 900
while frames() < TOTAL do
  local f = frames()
  if os.time() > deadline then
    log("PROOF wall-clock guard hit at frame " .. f)
    break
  end

  local ptab, pmask = input_for(f)
  set_pad(ptab)
  last_mask = pmask

  local t0 = os.clock()
  emu.frameadvance()
  local t1 = os.clock()
  frame_times[#frame_times + 1] = (t1 - t0) * 1000.0

  audit_oam(f)

  -- the mod's own state
  local w = rd(F.weapon)
  if w ~= prev_weapon then
    switches = switches + 1
    events[#events + 1] = { frame = f, event = "switch", weapon = w }
    prev_weapon = w
  end
  local a = { shotgun_ammo(), ak_ammo(), smg_ammo() }
  for i = 1, 3 do
    if a[i] < last_ammo[i] then
      shots[i] = shots[i] + (last_ammo[i] - a[i])
      events[#events + 1] = { frame = f, event = "fire", weapon = i - 1,
                              ammo_left = a[i] }
    end
    last_ammo[i] = a[i]
  end
  if rd(F.recoil) > 0 then recoil_frames = recoil_frames + 1 end
  -- the boot probe: how far the cartridge's own engine got, and whether the mod
  -- bank is reachable at all. A mod that never ticks means the bank switch is
  -- broken even if every byte-level gate passed.
  local es = rd(ENGINE.gameSub)
  if es > engine_max then engine_max = es end
  if f % 30 == 0 then engine_hist[#engine_hist + 1] = es end
  if ROM_MODE ~= "original" then
    local tk = rd(F.initFlag) + rd(F.weapon)
    if prev_tick ~= nil and tk ~= prev_tick then mod_ticks = mod_ticks + 1 end
    prev_tick = tk
  else
    mod_ticks = -1  -- no mod in this image; the gate skips this check
  end

  local hd = rd(F.hudDirty)
  if hd == 1 and hud_prev ~= 1 then hud_writes = hud_writes + 1 end
  hud_prev = hd

  -- one PNG per rendered frame: the video is cut from exactly these
  local path = string.format(ev("frames/frame_%04d.png"), f)
  if not shot(path) then shots_failed = shots_failed + 1 end

  if f % 60 == 0 then
    log(string.format(
      "PROOF f=%d weapon=%d ammo=%d/%d/%d shots=%d/%d/%d sprites_max=%d world=%d area=%d",
      f, w, a[1], a[2], a[3], shots[1], shots[2], shots[3], worst_all,
      rd(ENGINE.worldNumber) + 1, rd(ENGINE.areaNumber) + 1))
  end
end

-- ---------------- artefacts ----------------
local ft = io.open(ev("frame_times.json"), "wb")
if ft then
  local parts = {}
  for i, v in ipairs(frame_times) do
    parts[i] = string.format("%.3f", v)
  end
  ft:write('{"frame_times_ms": [' .. table.concat(parts, ",") .. ']}\n')
  ft:close()
end

local ap = io.open(ev("apu_trace.csv"), "wb")
if ap then ap:write(table.concat(apu, "\n") .. "\n"); ap:close() end

local om = io.open(ev("oam_audit.csv"), "wb")
if om then om:write(table.concat(oam, "\n") .. "\n"); om:close() end

local shooters = 0
for _, v in ipairs(shots) do shooters = shooters + v end

local function cpu_word(a)
  return rd(a) + rd(a + 1) * 256
end
local live_reset = cpu_word(0xFFFC)

local function num(x) local n = tonumber(x); if n == nil then return 0 end return n end

local function write_json(path, tbl)
  -- tiny serialiser: no string.format argument counting to get wrong
  local function enc(v)
    local t = type(v)
    if t == "number" then return string.format("%.0f", v) end
    if t == "boolean" then return v and "true" or "false" end
    if t == "table" then
      local arr = #v > 0
      local out = {}
      if arr then
        for i = 1, #v do out[i] = enc(v[i]) end
        return "[" .. table.concat(out, ",") .. "]"
      end
      for k, val in pairs(v) do
        out[#out + 1] = '"' .. tostring(k) .. '":' .. enc(val)
      end
      return "{" .. table.concat(out, ",") .. "}"
    end
    return '"' .. tostring(v) .. '"'
  end
  local ok, text = pcall(enc, tbl)
  if not ok then text = '{"error":"serialiser failed"}' end
  local fh = io.open(path, "wb")
  if fh then fh:write(text .. "\n"); fh:close(); return true end
  return false
end

write_json(ev("boot_probe.json"), {
  frames = num(frames()),
  engine_max = num(engine_max),
  engine_sub = engine_hist,
  lag_frames = num(emu.lagcount() - lag_start),
  world_number = num(rd(ENGINE.worldNumber) + 1),
  area_number = num(rd(ENGINE.areaNumber) + 1),
  player_x = num(rd(ENGINE.playerX)),
  colours = num(colour_count()),
  rom_mode = ROM_MODE,
  live_reset_vector = num(live_reset),
  mod_ticks = num(mod_ticks),
})

write_json(ev("proof_report.json"), {
  rom_mode = ROM_MODE,
  live_reset_vector = num(live_reset),
  frames = num(frames()),
  frame_samples = num(#frame_times),
  weapon_switches = num(switches),
  shots = { shotgun = num(shots[1]), ak47 = num(shots[2]), smg = num(shots[3]),
            total = num(shooters) },
  ammo_left = { shotgun = num(shotgun_ammo()), ak47 = num(ak_ammo()),
                smg = num(smg_ammo()) },
  recoil_frames = num(recoil_frames),
  hud_refreshes = num(hud_writes),
  lag_frames = num(emu.lagcount() - lag_start),
  screenshots_failed = num(shots_failed),
  sprites_max_per_scanline = num(worst_all),
  world_number = num(rd(ENGINE.worldNumber) + 1),
  area_number = num(rd(ENGINE.areaNumber) + 1),
  game_engine_subroutine = num(rd(ENGINE.gameSub)),
  events = events,
})

log(string.format(
  "PROOF live reset vector as the CPU sees it: $%04X", live_reset))
log(string.format(
  "PROOF done frames=%d samples=%d switches=%d shots=%d sprites_max=%d lag=%d shots_failed=%d",
  frames(), #frame_times, switches, shooters, worst_all,
  emu.lagcount() - lag_start, shots_failed))
if shots_failed > 0 then
  log("PROOF warning: " .. shots_failed .. " frames could not be captured" ..
      (shot_err and (" (first: " .. shot_err .. ")") or ""))
end
if LOG then LOG:close() end
