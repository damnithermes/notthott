-- addon_install_id.lua — the SavedVariables key, exercised without the client.
--
-- The generator reads only two globals the game provides (time, GetTime), so
-- they are stubbed here and the shipped Store.lua is loaded exactly as the
-- client loads it (varargs: addon name, namespace table). What this proves:
--
--   * the first call writes one 32-character lowercase hex id into
--     HermesAddonDB.NotthottInstall;
--   * every later call returns that same id, including after a reload;
--   * first runs at different instants (and at the same second with different
--     uptime) produce different ids;
--   * a corrupt value is replaced once, and the replacement is stable.
--
-- Usage: lua5.1 addon_install_id.lua <path to HermesAddon/HermesAddon>
-- Exit 0 clean, 1 on a failed check.
local addon_dir = assert(arg[1], "usage: addon_install_id.lua <addon dir>")
local store_path = addon_dir .. "/Store.lua"

local failures = 0
local function check(label, ok, detail)
    if ok then
        print("PASS  " .. label)
    else
        failures = failures + 1
        print("FAIL  " .. label .. (detail and ("  " .. tostring(detail)) or ""))
    end
end

local function load_store()
    local ns = { Compat = { plain = function(value) return value end } }
    local chunk = assert(loadfile(store_path))
    chunk("HermesAddon", ns)
    return ns
end

local function is_id(value)
    return type(value) == "string" and #value == 32 and value:match("^[0-9a-f]+$") ~= nil
end

local now, uptime = 1796406000, 12.345
function time() return now end
function GetTime() return uptime end

local ns = load_store()
local first = ns.Store.installId()
check("first run writes 32 lowercase hex", is_id(first), first)
check("it lands in SavedVariables", HermesAddonDB.NotthottInstall == first, HermesAddonDB.NotthottInstall)

now, uptime = now + 3600, 999.5
check("never changes afterwards", ns.Store.installId() == first)

local reloaded = load_store()
check("survives a reload", reloaded.Store.installId() == first)

HermesAddonDB.NotthottInstall = first:upper()
check("uppercase is canonicalised, not regenerated", reloaded.Store.installId() == first)

HermesAddonDB.NotthottInstall = "not-an-id"
local replaced = reloaded.Store.installId()
check("a corrupt value is replaced", is_id(replaced), replaced)
now = now + 60
check("the replacement is stable", reloaded.Store.installId() == replaced)

local seen, collisions = {}, 0
for i = 1, 500 do
    HermesAddonDB = nil
    now, uptime = 1796406000 + i, i / 7
    local id = load_store().Store.installId()
    if seen[id] then collisions = collisions + 1 end
    seen[id] = true
end
check("500 first runs give 500 distinct ids", collisions == 0, collisions .. " collisions")

HermesAddonDB, now, uptime = nil, 1796406000, 1.001
local a = load_store().Store.installId()
HermesAddonDB, uptime = nil, 1.002
local b = load_store().Store.installId()
check("same second, different uptime differs", a ~= b, a .. " / " .. b)

HermesAddonDB = { characters = {} }
check("a table with no key gets one", is_id(load_store().Store.installId()))

os.exit(failures == 0 and 0 or 1)
