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

-- Button names FCEUX actually accepts. Upper-case Start/Select/Right/B are
-- silently ignored, which is how an earlier run sat on the title screen for 420
-- frames and reported success. tools/emu/pad_selftest.lua proves these work.
local PAD = {
  right = 0x01, left = 0x02, down = 0x04, up = 0x08,
  start = 0x10, select = 0x20, B = 0x40, A = 0x80,
}
local function pad(t)
  local v = 0
  for k, bit in pairs(PAD) do if t[k] then v = v + bit end end
  return v
end

-- Start the game, wait out the level card, walk, then three SELECT presses each
-- followed by fire, so the weapon has something to act on.
local script = {
  {    1,  40, {} },
  {   41,  52, { start = true } },                     -- leave the title screen
  {   53, 150, {} },                                   -- level card
  {  151, 260, { right = true } },                     -- walk into 1-1
  {  261, 274, { right = true, select = true } },      -- SELECT 1
  {  275, 320, { right = true } },
  {  321, 340, { right = true, B = true } },           -- fire
  {  341, 354, { right = true, select = true } },      -- SELECT 2
  {  355, 400, { right = true } },
  {  401, 420, { right = true, B = true } },           -- fire
  {  421, 434, { right = true, select = true } },      -- SELECT 3
  {  435, 560, { right = true } },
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
local level_started = false
for f = 1, TOTAL do
  local tab = input_for(f)
  pcall(function() joypad.set(1, tab) end)
  emu.frameadvance()

  -- the honest signal that 1-1 is running: the area parser has finished
  -- ($0E the engine subroutine is non-zero) and the player object has been
  -- placed at a sane X inside the screen ($86). Both are zero on the title
  -- screen and during the level card.
  local eng = memory.readbyte(0x000E)
  local px = memory.readbyte(0x0086)
  if not level_started and eng ~= 0 and px >= 8 and px <= 240 then
    level_started = true
    log:write(string.format("level started at frame %d\n", f))
    log:flush()
  end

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
log:write(TAG .. " done, " .. TOTAL .. " frames, level_started="
          .. tostring(level_started) .. "\n")
log:close(); trace:close(); evts:close()

-- FCEUX stays in its event loop after the script ends; end it here so CI
-- does not sit waiting on a process that will never leave on its own.
os.exit(0)
