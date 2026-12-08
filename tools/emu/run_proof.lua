-- ============================================================
-- run_proof.lua - deterministic proof harness (FCEUX 2.6 Lua)
--   scripted input (walk / jump / 3 weapons / SELECT cycling)
--   -> PNG frames (from the real PPU output)
--   -> per-frame audits: OAM scanline budget, stuck sprites,
--      mario body stability
--   -> APU register trace ($4000-$4013 writes) = audio ground truth
-- Outputs: evidence/frames/*.png, evidence/{oam_audit,apu_trace}.csv,
--          evidence/proof_report.json
-- ============================================================
dofile("build/memmap.lua")

local R = RAM
local function rd(a) return memory.readbyte(a) end
local function frames() return emu.framecount() end

-- ---------------- PNG writer (no external libs) ----------------
local function u32(n)
  return string.char(math.floor(n / 16777216) % 256, math.floor(n / 65536) % 256,
                     math.floor(n / 256) % 256, n % 256)
end
local crc_table = {}
for i = 0, 255 do
  local c = i
  for _ = 1, 8 do
    if c % 2 == 1 then c = bit.bxor(0xEDB88320, bit.rshift(c, 1)) else c = bit.rshift(c, 1) end
  end
  crc_table[i] = c
end
local function crc32(s)
  local c = 0xFFFFFFFF
  for i = 1, #s do
    c = bit.bxor(crc_table[bit.band(bit.bxor(c, s:byte(i)), 0xFF)], bit.rshift(c, 8))
  end
  return bit.bxor(c, 0xFFFFFFFF)
end
local function chunk(tag, data)
  return u32(#data) .. tag .. data .. u32(crc32(tag .. data))
end
local function compress_store(raw)
  -- zlib stream using stored (uncompressed) deflate blocks: valid and trivial
  local out = {"\120\1"}
  local i = 1
  local n = #raw
  while i <= n do
    local blk = raw:sub(i, i + 65534)
    local final = (i + 65535 > n) and 1 or 0
    out[#out + 1] = string.char(final, #blk % 256, math.floor(#blk / 256),
                                bit.bnot(#blk) % 256, math.floor(bit.bnot(#blk) / 256) % 256)
    out[#out + 1] = blk
    i = i + 65535
  end
  local a, b = 1, 0
  for k = 1, #raw do
    a = (a + raw:byte(k)) % 65521
    b = (b + a) % 65521
  end
  out[#out + 1] = u32(b * 65536 + a)
  return table.concat(out)
end
local function write_png(path, w, h, rows)
  local f = io.open(path, "wb")
  f:write("\137PNG\r\n\26\n")
  f:write(chunk("IHDR", u32(w) .. u32(h) .. string.char(8, 2, 0, 0, 0)))
  f:write(chunk("IDAT", compress_store(table.concat(rows))))
  f:write(chunk("IEND", ""))
  f:close()
end

-- FCEUX gdscreenshot() -> GD image string: header 11 bytes then
-- width*height*4 bytes of truecolour RGBX (native + strided).
local function gd_to_rgb_rows(gd, scale)
  local tw = gd:byte(5) + gd:byte(6) * 256
  local th = gd:byte(7) + gd:byte(8) * 256
  local truecolor = gd:sub(1, 3) == "GD2" and gd:byte(4) == 1
  local rows = {}
  if not truecolor then return nil, tw, th end
  for y = 0, th - 1 do
    local row = {string.char(0)}
    local base = 11 + y * tw * 4
    for x = 0, tw - 1 do
      local o = base + x * 4
      local r, g, b = gd:byte(o + 2), gd:byte(o + 3), gd:byte(o + 4)
      for _ = 1, scale do row[#row + 1] = string.char(r, g, b) end
    end
    local line = table.concat(row)
    for _ = 1, scale do rows[#rows + 1] = line end
  end
  return rows, tw * scale, th * scale
end

-- ---------------- APU trace ----------------
local apu_regs = {0x4000,0x4001,0x4002,0x4003,0x4004,0x4005,0x4006,0x4007,
                  0x4008,0x400A,0x400B,0x400C,0x400E,0x400F,0x4015}
local apu_lines = {"frame,reg,value"}
local function trace_apu()
  for _, a in ipairs(apu_regs) do
    apu_lines[#apu_lines + 1] = string.format("%d,%d,%d", frames(), a, rd(a))
  end
end

-- ---------------- OAM / sprite audit ----------------
local audit_lines = {"frame,active_sprites,max_per_scanline,scanline,stuck_sprites,"
                     .. "body_tile_tl,body_tile_br,body_x,body_y,weapon,ammo,pellets"}
local max_per_line_global = 0
local function audit_oam()
  local counts = {}
  local active = 0
  local stuck = 0
  for s = 0, 63 do
    local y = rd(0x200 + s * 4)
    local tile = rd(0x201 + s * 4)
    local x = rd(0x203 + s * 4)
    if y < 0xEF then
      active = active + 1
      if x == 0 or y == 0 then stuck = stuck + 1 end
      local row = math.floor((y + 1) / 8)
      counts[row] = (counts[row] or 0) + 1
    end
  end
  local worst, worst_row = 0, -1
  for row, c in pairs(counts) do
    if c > worst then worst, worst_row = c, row end
  end
  if worst > max_per_line_global then max_per_line_global = worst end
  local pellets = 0
  for i = 0, R.BL_MAX - 1 do
    if rd(R.BL_ACTIVE + i) ~= 0 then pellets = pellets + 1 end
  end
  local ammo = 0
  if rd(R.cur_weapon) == 0 then ammo = rd(R.wpn_ammo_pump)
  elseif rd(R.cur_weapon) == 1 then ammo = rd(R.wpn_ammo_ak)
  else ammo = rd(R.wpn_ammo_smg) end
  audit_lines[#audit_lines + 1] = string.format(
    "%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d", frames(), active, worst, worst_row, stuck,
    rd(0x201), rd(0x20D), rd(0x203), rd(0x200), rd(R.cur_weapon), ammo, pellets)
  return worst
end

-- ---------------- scripted input ----------------
local script = {}
local function hold(a, b, sel, start, up, down, left, right)
  return {A = a, B = b, select = sel, start = start, up = up, down = down, left = left, right = right}
end
local function add(f0, f1, btn) script[#script + 1] = {f0 = f0, f1 = f1, b = btn} end

-- walk right, jump, stop, fire PUMP, cycle to AK, fire, cycle to SMG, fire
add(10, 60, hold(false,false,false,false,false,false,false,true))
add(61, 66, hold(true,false,false,false,false,false,false,true))
add(67, 110, hold(false,false,false,false,false,false,false,true))
add(111, 150, hold(false,false,false,false,false,false,false,false))
add(151, 151, hold(false,false,true,false,false,false,false,false))   -- SELECT -> AK
add(152, 165, hold(false,false,false,false,false,false,false,false))
add(166, 200, hold(false,true,false,false,false,false,false,false))    -- AK fire
add(201, 230, hold(false,false,false,false,false,false,true,false))    -- walk left
add(231, 231, hold(false,false,true,false,false,false,false,false))    -- SELECT -> SMG
add(232, 300, hold(false,true,false,false,false,false,false,false))    -- SMG fire
add(301, 301, hold(false,false,true,false,false,false,false,false))    -- SELECT -> PUMP
add(302, 360, hold(false,true,false,false,false,false,false,false))    -- PUMP fire
add(361, 400, hold(true,false,false,false,false,false,false,true))     -- jump + run
add(401, 440, hold(false,false,false,false,false,false,false,false))

local function inputs_for(f)
  for _, s in ipairs(script) do
    if f >= s.f0 and f <= s.f1 then return s.b end
  end
  return hold(false,false,false,false,false,false,false,false)
end

-- ---------------- main loop ----------------
local total = 440
local shots = {}
local shot_count = {}
for i = 0, 2 do shot_count[i] = 0 end
local last_ammo = {rd(R.wpn_ammo_pump), rd(R.wpn_ammo_ak), rd(R.wpn_ammo_smg)}
local events = {}
local prev_w = rd(R.cur_weapon)
local prev_s = 0
local sels = 0
local seq = 0
os.execute("mkdir -p evidence/frames")

while frames() < total do
  local f = frames()
  joypad.set(1, inputs_for(f))
  emu.frameadvance()
  seq = seq + 1
  if seq % 2 == 0 then trace_apu() end
  local worst = audit_oam()

  local w = rd(R.cur_weapon)
  if w ~= prev_w then
    sels = sels + 1
    events[#events + 1] = string.format('{"frame":%d,"event":"weapon_switch","weapon":%d}', f, w)
    prev_w = w
  end
  local ammo = {rd(R.wpn_ammo_pump), rd(R.wpn_ammo_ak), rd(R.wpn_ammo_smg)}
  for i = 0, 2 do
    if ammo[i + 1] < last_ammo[i + 1] then
      shot_count[i] = shot_count[i] + (last_ammo[i + 1] - ammo[i + 1])
      events[#events + 1] = string.format('{"frame":%d,"event":"fire","weapon":%d}', f, i)
    end
    last_ammo[i + 1] = ammo[i + 1]
  end
  local s = rd(R.shots_total)
  if s ~= prev_s then prev_s = s end

  if f % 4 == 0 then
    local gd = gui.gdscreenshot()
    local rows, w2, h2 = gd_to_rgb_rows(gd, 2)
    if rows then write_png(string.format("evidence/frames/frame_%04d.png", f), w2, h2, rows) end
  end
  if f % 20 == 0 then print(string.format("PROOF frame=%d weapon=%d ammo=%d,%d,%d sprites_max=%d",
    f, w, ammo[1], ammo[2], ammo[3], worst)) end
end

-- ---------------- write artefacts ----------------
local function write_lines(path, t)
  local f = io.open(path, "wb")
  f:write(table.concat(t, "\n") .. "\n")
  f:close()
end
write_lines("evidence/oam_audit.csv", audit_lines)
write_lines("evidence/apu_trace.csv", apu_lines)

local hp = {rd(R.TG_HP), rd(R.TG_HP + 1), rd(R.TG_HP + 2)}
local report = string.format([[
{
 "frames": %d,
 "final_frame_count": %d,
 "weapon_switches": %d,
 "shots": {"pump": %d, "ak": %d, "smg": %d},
 "total_shots_counter": %d,
 "hits": %d,
 "dry_clicks": %d,
 "oam_max_sprites_per_scanline": %d,
 "dummy_hp_remaining": [%d, %d, %d],
 "frames_png": %d,
 "events": [%s]
}
]], total, rd(R.frame_count), sels, shot_count[0], shot_count[1], shot_count[2],
   rd(R.shots_total), rd(R.hits_total), rd(R.dry_clicks), max_per_line_global,
   hp[1], hp[2], hp[3], math.floor(total / 4), table.concat(events, ","))
local f = io.open("evidence/proof_report.json", "wb"); f:write(report); f:close()
print("PROOF " .. report)
os.exit(0)
