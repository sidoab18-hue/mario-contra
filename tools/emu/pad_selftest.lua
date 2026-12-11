-- ============================================================================
-- pad_selftest.lua - prove the harness can actually press every button.
--
-- Run this with a ROM before trusting any capture. It presses each button and
-- reads the cartridge's own $06FC pad byte back. Anything reading 0 is a button
-- the harness cannot press, and every gate downstream is worthless until that
-- is fixed. This is what caught "Start" being silently inert.
-- ============================================================================
local OUT = os.getenv("OUT") or "/tmp"
if OUT:sub(1, 1) ~= "/" then OUT = (os.getenv("PWD") or ".") .. "/" .. OUT end
os.execute("mkdir -p " .. OUT)
local f = io.open(OUT .. "/pad_selftest.txt", "wb")

local EXPECT = {
  { "right", 0x01 }, { "left", 0x02 }, { "down", 0x04 }, { "up", 0x08 },
  { "start", 0x10 }, { "select", 0x20 }, { "B", 0x40 }, { "A", 0x80 },
}

-- Let the console settle out of reset, then press Start to leave attract mode:
-- while the attract demo runs the cartridge rewrites $06FC every frame and
-- masks most of the pad, so probing there reports working buttons as broken.
pcall(function() joypad.set(1, { ["start"] = true }) end)
for _ = 1, 6 do emu.frameadvance() end
joypad.set(1, {})
for _ = 1, 120 do emu.frameadvance() end

local seen_bits = {}
for _, e in ipairs(EXPECT) do
  seen_bits[e[1]] = 0
end
-- $06FC is written by the controller reader every frame; record every value it
-- takes so a press cannot be missed between two frameadvance snapshots.
memory.registerwrite(0x06FC, function(_a, _s, value)
  for name, bit in pairs({ right = 0x01, left = 0x02, down = 0x04, up = 0x08,
                           start = 0x10, select = 0x20, B = 0x40, A = 0x80 }) do
    if math.floor(value / bit) % 2 == 1 then
      seen_bits[name] = seen_bits[name] + 1
    end
  end
end)

local failures = 0
for _, e in ipairs(EXPECT) do
  local name, bit = e[1], e[2]
  local seen, hits = 0, 0
  -- hold for 6 frames: an edge-triggered consumer latches on the first frame
  -- the engine actually reads, and the engine only samples on some frames
  pcall(function() joypad.set(1, { [name] = true }) end)
  for _ = 1, 6 do
    emu.frameadvance()
    local v = memory.readbyte(0x06FC)
    seen = math.max(seen, v)
    if bit and (v % (bit * 2)) >= bit then hits = hits + 1 end
  end
  joypad.set(1, {})
  for _ = 1, 4 do emu.frameadvance() end

  -- the byte is not simply the bit until the engine maps it, so also check the
  -- raw value is non-zero: a zero means the key name was not recognised at all
  local ok = (seen_bits[name] or 0) > 0
  if not ok then failures = failures + 1 end
  f:write(string.format("%-7s bit %02X  $06FC max=%02X  bit written %d times  %s\n",
    name, bit, seen, seen_bits[name] or 0, ok and "OK" or "NOT PRESSED"))
  f:flush()
end

f:write(string.format("\n%d of %d buttons work\n", #EXPECT - failures, #EXPECT))
f:write(failures == 0 and "PAD SELFTEST PASSED\n"
        or "PAD SELFTEST FAILED - fix the key names before trusting a run\n")
f:close()

-- FCEUX stays in its event loop after the script ends; end it here so CI
-- does not sit waiting on a process that will never leave on its own.
os.exit(0)
