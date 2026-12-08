-- probe 2: capability matrix of the headless FCEUX harness
local function say(s) print("PROBE " .. s) end
local function try(name, fn)
  local ok, res = pcall(fn)
  say(name .. " ok=" .. tostring(ok) .. " val=" .. tostring(res))
  return ok, res
end

say("start framecount=" .. tostring(emu and emu.framecount and emu.framecount()))
emu.frameadvance(); emu.frameadvance(); emu.frameadvance()
try("memory.readbyte", function() return memory.readbyte(0x0000) end)
try("emu.framecount", function() return emu.framecount() end)
try("memory.getregister", function() return memory.getregister("x") end)
try("joypad.set", function() joypad.set(1, {A=true}); return "set" end)
try("speedmode.normal", function() speedmode.normal(); return "ok" end)
try("sound.getregister", function() return sound.getregister(0x4000) end)
try("gd screenshot", function() local g = gui.gdscreenshot(); return type(g) .. ":" .. #g end)
try("save screenshot A", function() local ok = gui.savescreenshotas("/tmp/probe_shots/p1.png"); return tostring(ok) end)
try("emu.getscreenpixel", function() local r, g, b, p = emu.getscreenpixel(120, 100, true); return tostring(r) .. "," .. tostring(g) .. "," .. tostring(b) end)
try("io open", function() local f = io.open("/tmp/probe_out.txt","wb"); f:write("ok\n"); f:close(); return "written" end)
try("os.time", function() return os.time() end)
try("emu.registerbefore", function() emu.registerbefore(function() end); return "reg" end)
-- verify the ROM is actually executing: write a byte from Lua, read it back next frame
memory.writebyte(0x0010, 0)
for i = 1, 30 do emu.frameadvance() end
try("ram watch 0x0000 (INC loop)", function() return memory.readbyte(0x0000) end)
say("done shots=" .. tostring(io.open("/tmp/probe_shots/p1.png","rb") and "file-present" or "missing"))
os.exit(0)
