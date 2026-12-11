-- ============================================================================
-- capture_trace.lua - record the APU register writes and PNG frames of a run.
--
-- Used twice with the same scripted input, once per ROM, so the two traces can
-- be diffed (tools/checks/check_audio_diff.py). It writes:
--   apu.csv     frame,reg,val  - every write to $4000-$4017
--   frames/     a PNG every other frame
--   events.txt  the weapon counter changing
--   log.txt
--
-- env: OUT=<dir> TAG=<name> FRAMES=<n>
-- ============================================================================
local OUT   = os.getenv("OUT") or "/tmp/capture"
-- FCEUX changes its working directory before the script runs, so a relative
-- OUT would resolve somewhere else and the first io.open would return nil.
if OUT:sub(1, 1) ~= "/" then
  local pwd = os.getenv("PWD") or "."
  OUT = pwd .. "/" .. OUT
end
local TAG   = os.getenv("TAG") or "run"
local TOTAL = tonumber(os.getenv("FRAMES") or "420")
os.execute("mkdir -p " .. OUT .. "/frames")

local log   = io.open(OUT .. "/log.txt", "wb")
local trace = io.open(OUT .. "/apu.csv", "wb")
local evts  = io.open(OUT .. "/events.txt", "wb")
trace:write("frame,reg,val\n")

-- pad bits are the console's own: right=1 left=2 down=4 up=8 start=16 select=32 B=64 A=128
local PAD = { right=1, left=2, down=4, up=8, start=16, select=32, b=64, a=128 }
local function pad(t)
  local v = 0
  for k, bit in pairs(PAD) do if t[k] then v = v + bit end end
  return v
end

-- start the game, walk in, then press SELECT three separate times
local script = {
  {   1, 120, {} },
  { 121, 200, { start = true } },
  { 201, 260, {} },
  { 261, 470, { right = true } },
  { 301, 316, { right = true, select = true } },
  { 341, 356, { right = true, select = true } },
  { 381, 396, { right = true, select = true } },
  { 401, 470, { right = true, b = true } },
}
local function input_for(f)
  local t = {}
  for _, s in ipairs(script) do
    if f >= s[1] and f <= s[2] then
      for k, v in pairs(s[3]) do t[k] = v end
    end
  end
  return t, pad(t)
end

for _, reg in ipairs({0x4000,0x4001,0x4002,0x4003,0x4004,0x4005,0x4006,0x4007,
                      0x4008,0x4009,0x400A,0x400B,0x400C,0x400D,0x400E,0x400F,
                      0x4010,0x4011,0x4012,0x4013,0x4015,0x4017}) do
  memory.registerwrite(reg, function(addr, _size, value)
    trace:write(string.format("%d,%04X,%d\n", emu.framecount(), addr, value))
  end)
end

pcall(function() emu.speedmode("normal") end)

local prev = 0
for f = 1, TOTAL do
  local tab = input_for(f)
  pcall(function() joypad.set(1, tab) end)
  emu.frameadvance()

  local w = memory.readbyte(0x47)
  if w ~= prev then
    evts:write(string.format("frame %d: weapon %d -> %d\n", f, prev, w))
    evts:flush()
    prev = w
  end
  if f % 2 == 0 then
    pcall(function()
      gui.savescreenshotas(string.format("%s/frames/f%04d.png", OUT, f))
    end)
  end
end
log:write(TAG .. " done, " .. TOTAL .. " frames\n")
log:close(); trace:close(); evts:close()
