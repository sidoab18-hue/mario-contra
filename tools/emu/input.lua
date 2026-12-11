-- ============================================================================
-- input.lua - the ONLY place that knows how to press a button.
--
-- This was the bug that invalidated every earlier proof run: FCEUX's joypad.set
-- takes these exact key names, and they are almost all lowercase:
--
--     up  down  left  right  start  select  A  B
--
-- Upper-case "Start"/"Select"/"Right"/"B" are accepted by the API and silently
-- do nothing, so a run could press "Start" for 200 frames while the console sat
-- on the title screen and the harness would happily report success. Always build
-- pads through this module, and check pad_selftest() before trusting a run.
-- ============================================================================
local M = {}

M.NAMES = { "up", "down", "left", "right", "start", "select", "A", "B" }

-- Each button's bit in the cartridge's own $06FC pad byte.
M.BITS = {
  right = 0x01, left = 0x02, down = 0x04, up = 0x08,
  start = 0x10, select = 0x20, B = 0x40, A = 0x80,
}

--- Build the table joypad.set wants from a compact flag table.
function M.pad(t)
  local out = {}
  for k, v in pairs(t or {}) do
    if v then out[k] = true end
  end
  return out
end

--- The numeric bitmask, for logging.
function M.mask(t)
  local v = 0
  for k, bit in pairs(M.BITS) do
    if t and t[k] then v = v + bit end
  end
  return v
end

--- Press a set of buttons for this frame.
function M.set(t)
  joypad.set(1, M.pad(t))
  return M.mask(t)
end

--- Release everything.
function M.release()
  joypad.set(1, {})
end

return M
