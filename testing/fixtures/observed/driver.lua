-- driver.lua — a stubbed client for Sections/Observed.lua.
--
-- Loads the REAL addon files (Compat, Items, Sections/Loot, Sections/XpGains,
-- Sections/Observed) under a minimal ns shim, fires the session's events in
-- order, and prints one OBSERVED_JSON line: the observed section, the id
-- queries the addon made, and the C_Timer.After calls it scheduled.
--
-- Globals injected by testing/observed_capture_gate.py:
--   NOTTHOTT_ADDON_DIR   path to Notthott/
--   NOTTHOTT_FIXTURE     Lua literal of the session JSON
--   NOTTHOTT_IDS         Lua table of operator ids, or nil (no id file)

local addon = assert(NOTTHOTT_ADDON_DIR, "NOTTHOTT_ADDON_DIR missing")
local fx = assert(NOTTHOTT_FIXTURE, "NOTTHOTT_FIXTURE missing")
local st = fx.state0 or {}
local clock = fx.clock or 1796271377
local idQueries, timers, timerLog = {}, {}, {}

-- The client's wall clock: the addon sections call time() directly.
function time() return clock end

-- ------------------------------------------------------------- stubbed client
local function itemInfo(arg)
    -- GetItemInfo(id) on an id the server has never sent is a query. A call
    -- with an item LINK (Loot.itemQuality) reads the cache and is not one.
    if type(arg) == "number" then
        idQueries[#idQueries + 1] = { id = arg, at = clock }
        return "Item " .. arg
    end
    return nil
end
C_Item = { GetItemInfo = itemInfo, IsItemDataCachedByID = function() return false end }
GetItemInfo = itemInfo

C_Timer = { After = function(seconds, fn)
    timers[#timers + 1] = { at = clock + seconds, delay = seconds, fn = fn }
end }

local groupReader = fx.groupReader or "GetNumGroupMembers"
_G[groupReader] = function() return st.group end
function UnitLevel(unit)
    if unit == "player" then return st.playerLevel end
    if unit == "target" then return st.targetLevel end
    return nil
end
function GetRealZoneText() return st.zone end
function GetSubZoneText() return st.subzone end
function UnitClassification(unit) return st.classification end
function UnitGUID(unit) return st.guid end
function UnitCanAttack(a, b) return st.canAttack and true or false end
function GetInstanceInfo()
    -- name, type, difficultyID, difficultyName, maxPlayers, dynamicDifficulty,
    -- isDynamic, instanceID (the map id), instanceGroupSize, lfgDungeonID
    return st.zone, st.instanceType, 1, "Normal", 5, 0, false, st.instanceID, 5, nil
end

-- The client's own chat format strings, so XpGains.parse and Loot.parseOwn
-- exercise their real pattern compiler rather than the English fallback.
_G["COMBATLOG_XPGAIN_FIRSTPERSON"] = "%s dies, you gain %d experience."
_G["COMBATLOG_XPGAIN_FIRSTPERSON_UNNAMED"] = "You gain %d experience."
_G["LOOT_ITEM_SELF"] = "You receive loot: %s."
_G["LOOT_ITEM_SELF_MULTIPLE"] = "You receive loot: %sx%d."

if NOTTHOTT_IDS ~= nil then NOTTHOTT_OBSERVED_IDS = NOTTHOTT_IDS end

-- ------------------------------------------------------------------ ns shim
local saved = {}
local handlers = {}
local ns = {
    Snapshot = {
        current = function() return saved end,
        addWindowSection = function() end,
        addSection = function() end,
        whenEnabled = function(_, handler) return handler end,
        isDisabled = function() return false end,
    },
    Events = {
        on = function(event, handler)
            if not handlers[event] then handlers[event] = {} end
            local list = handlers[event]
            list[#list + 1] = handler
        end,
    },
    Periods = { start = function() return clock end },
}
NotthottDB = { characters = { ["Elan-6796"] = saved } }

local function load(rel)
    local chunk = assert(loadfile(addon .. "/" .. rel), "cannot load " .. rel)
    chunk("Notthott", ns)
end
load("Compat.lua")
load("Items.lua")
load("Sections/Loot.lua")
load("Sections/XpGains.lua")
load("ObservedQuestXp.lua")
load("ObservedXp.lua")
load("Sections/Observed.lua")

local function fire(name, args)
    for _, handler in ipairs(handlers[name] or {}) do
        handler(unpack(args or {}))
    end
end

for _, step in ipairs(fx.events or {}) do
    if step.state then
        for key, value in pairs(step.state) do st[key] = value end
    end
    clock = clock + (step.advance or 1)
    if step.event then fire(step.event, step.args) end
end

-- Drive the timers the one-query path scheduled, earliest first. The log proves
-- the pacing; no timer is ever run twice.
local guard = 0
while #timers > 0 and guard < 200 do
    guard = guard + 1
    local pick = 1
    for i = 2, #timers do
        if timers[i].at < timers[pick].at then pick = i end
    end
    local t = table.remove(timers, pick)
    clock = t.at
    timerLog[#timerLog + 1] = { at = t.at, delay = t.delay }
    t.fn()
end

-- ------------------------------------------------------------------ JSON out
local function quote(s)
    return '"' .. s:gsub('\\', '\\\\'):gsub('"', '\\"')
        :gsub('\n', '\\n'):gsub('\r', '\\r'):gsub('\t', '\\t') .. '"'
end
local function isArray(t)
    local n = 0
    for key in pairs(t) do
        if type(key) ~= "number" then return false end
        n = n + 1
    end
    for i = 1, n do if t[i] == nil then return false end end
    return n
end
local function encode(value)
    local kind = type(value)
    if value == nil then return "null" end
    if kind == "string" then return quote(value) end
    if kind == "number" then
        if value == math.floor(value) then return string.format("%d", value) end
        return tostring(value)
    end
    if kind == "boolean" then return value and "true" or "false" end
    if kind ~= "table" then return "null" end
    local n = isArray(value)
    local parts = {}
    if n then
        for i = 1, n do parts[#parts + 1] = encode(value[i]) end
        return "[" .. table.concat(parts, ",") .. "]"
    end
    local keys = {}
    for key in pairs(value) do keys[#keys + 1] = key end
    table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
    for _, key in ipairs(keys) do
        parts[#parts + 1] = quote(tostring(key)) .. ":" .. encode(value[key])
    end
    return "{" .. table.concat(parts, ",") .. "}"
end

print("OBSERVED_JSON " .. encode({
    observed = saved.observed,
    idQueries = idQueries,
    timerLog = timerLog,
    clock = clock,
}))
