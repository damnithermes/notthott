-- probe.lua — the stubbed-client driver for testing/addon_harness.py.
--
-- Python writes a Lua literal for one JSON fixture into NOTTHOTT_FIXTURE, sets
-- NOTTHOTT_ADDON_DIR, and runs `lua -` with this file appended. Nothing here
-- touches the client, the network, or the filesystem: it installs stub globals
-- from the fixture, loads the real addon files under a minimal ns shim, runs
-- the legacy section, and prints one PROBE_JSON line.
--
-- The arithmetic under test is the arithmetic the two in-game probes would do:
-- the Legacy balance/spent/earned rollup over C_Traits answers, and the
-- GetExploredMapTextures rectangle -> WorldMapOverlay area-id join. Python
-- computes the same answers independently from the same fixture and compares.

local FIXTURE = NOTTHOTT_FIXTURE
local ADDON = NOTTHOTT_ADDON_DIR

-- ---------------------------------------------------------------- stub globals
-- Which argument selects the canned answer for a stub API function. 0 means the
-- answer is not keyed by argument at all.
local KEY_ARG = {
    GetConfigsByType = 1, GetConfigInfo = 1, GetTreeNodes = 1, GetNodeInfo = 2,
    GetTreeCurrencyInfo = 2, GetTreeInfo = 2, GetEntryInfo = 2, GetDefinitionInfo = 1,
    GetTraitDescription = 1, GetGroupDisplayInfoByTreeID = 1, GetTraitCurrencyInfo = 1,
    GetMaxAvailableTraitCurrency = 1, GetConditionInfo = 2,
    GetExploredMapTextures = 1, GetExploredAreaIDsAtPosition = 1,
    GetActiveConfigID = 0, GetCurrencyInfo = 1,
}
local API_GLOBALS = {
    C_Traits = true, C_MapExplorationInfo = true, C_Map = true, C_CurrencyInfo = true,
    C_ClassTalents = true, C_TooltipInfo = true,
}

-- Each method's canned answers are keyed by tostring(keyArg), or returned whole.
local function api_from(spec)
    local api = {}
    for method, responses in pairs(spec) do
        local keyArg = KEY_ARG[method] or 1
        api[method] = function(...)
            if keyArg == 0 then return responses end
            local key = tostring((select(keyArg, ...)))
            if type(responses) == "table" and responses[key] ~= nil then
                return responses[key]
            end
            return nil
        end
    end
    return api
end

for name, spec in pairs(FIXTURE.globals or {}) do
    if type(spec) ~= "table" then
        -- no scalar globals in these fixtures; refusing keeps nil out of _G
        error("fixture global " .. tostring(name) .. " must be a table")
    elseif name == "Enum" then
        _G[name] = spec
    elseif name == "UnitName" then
        local answer = spec.returns
        _G[name] = function() return answer end
    elseif spec.GetObjectType then
        -- A Legacy frame: LegacyDiscovery.isFrame needs GetObjectType, and
        -- frameInfo reads IsShown and the plain fields (e.g. configID).
        local objectType, shown = spec.GetObjectType, spec.IsShown == true
        local frame = {}
        for key, value in pairs(spec) do
            if key ~= "GetObjectType" and key ~= "IsShown" then frame[key] = value end
        end
        frame.GetObjectType = function() return objectType end
        frame.IsShown = function() return shown end
        _G[name] = frame
    elseif API_GLOBALS[name] then
        _G[name] = api_from(spec)
    else
        _G[name] = spec
    end
end

-- ------------------------------------------------------ minimal ns shim + addon
local ns, sections = {}, {}
ns.Events = { on = function() end }
ns.Snapshot = { addSection = function(name, fn) sections[name] = fn end }
ns.TalentGrid = { place = function() end }

local function load_addon(rel)
    local chunk = assert(loadfile(ADDON .. "/" .. rel), rel)
    chunk("Notthott", ns)   -- exactly as the client's loader calls a TOC file
end
load_addon("Compat.lua")              -- real plain/pick/firstValue/callFirst
load_addon("TraitTree.lua")           -- real currencies(), nodeEntry(), rankOf()
load_addon("LegacyDiscovery.lua")     -- real _G scan of enums, globals and frames
load_addon("Sections/Legacy.lua")    -- real collectLegacy()

local legacy = sections.legacy()

-- -------------------------------------------------------------- probe output
local function plain(value)
    local t = type(value)
    if t == "string" or t == "number" or t == "boolean" then return value end
    return nil
end
local function num(value)
    if type(value) == "number" then return value end
    return nil
end

-- A projection of the real addon output: only the arithmetic fields are
-- compared, so a claim here is a claim about arithmetic, never about the UI.
local function config_projection(config)
    local out = {
        configID = plain(config.configID), type = plain(config.type),
        typeName = plain(config.typeName), name = plain(config.name),
        trees = {}, currencies = {}, nodes = {},
    }
    for _, tree in ipairs(config.trees or {}) do
        out.trees[#out.trees + 1] = {
            name = plain(tree.name), treeID = plain(tree.treeID),
            points = plain(tree.points), nodes = plain(tree.nodes),
        }
    end
    for _, currency in ipairs(config.currencies or {}) do
        out.currencies[#out.currencies + 1] = {
            currencyID = plain(currency.currencyID), treeID = plain(currency.treeID),
            available = plain(currency.available), spent = plain(currency.spent),
            max = plain(currency.max),
        }
    end
    for _, node in ipairs(config.nodes or {}) do
        out.nodes[#out.nodes + 1] = {
            nodeID = plain(node.nodeID), rank = plain(node.rank),
            maxRank = plain(node.maxRank), tree = plain(node.tree),
        }
    end
    return out
end

local configs = {}
for _, config in ipairs(legacy.configs or {}) do
    configs[#configs + 1] = config_projection(config)
end

-- Every Legacy rank costs 1 point, so the client's spent counter can be
-- reconstructed exactly from the ranks the addon read (DUMP-FORMAT.md).
local function ranks_for(treeID)
    local name = "tree " .. tostring(treeID)
    local total, seen = 0, false
    for _, config in ipairs(configs) do
        for _, node in ipairs(config.nodes) do
            if node.tree == name then
                seen = true
                total = total + (num(node.rank) or 0)
            end
        end
    end
    if not seen then return nil end
    return total
end

-- balance is direct, spent is direct-or-derived, earned is derived. A missing
-- input leaves the field absent: absent is not zero (DUMP-FORMAT.md).
local function rollup()
    local currencies = {}
    for _, config in ipairs(configs) do
        for _, currency in ipairs(config.currencies) do
            currencies[#currencies + 1] = currency
        end
    end
    if #currencies == 0 then return nil end
    local balance = num(currencies[1].available)
    local byTree, total, known = {}, 0, true
    for _, currency in ipairs(currencies) do
        local spent, source = num(currency.spent), "client"
        if spent == nil then
            spent = ranks_for(currency.treeID)
            if spent ~= nil then source = "nodes" end
        end
        if spent ~= nil then total = total + spent else known = false end
        byTree[#byTree + 1] = { treeID = plain(currency.treeID), spent = spent, source = source }
    end
    local spentTotal = known and total or nil
    local earned = (balance ~= nil and spentTotal ~= nil) and (balance + spentTotal) or nil
    return {
        currencyID = plain(currencies[1].currencyID), balance = balance,
        spent = spentTotal, earned = earned, balanceSource = "client",
        earnedSource = "derived", spentByTree = byTree,
    }
end

local function rect_key(w, h, x, y)
    return string.format("%s|%s|%s|%s", tostring(w), tostring(h), tostring(x), tostring(y))
end
local function sorted_keys(set)
    local out = {}
    for key in pairs(set) do out[#out + 1] = key end
    table.sort(out)
    return out
end

-- The rectangle-to-area join: an explored rectangle's geometry names a
-- WorldMapOverlay row, whose AreaID_0..3 name the explored subzones. The rest
-- of the zone's area ids are what is left. No grid scan is involved.
local function exploration()
    local api = _G.C_MapExplorationInfo
    if type(api) ~= "table" or type(api.GetExploredMapTextures) ~= "function" then return nil end
    local overlay, mapIDs, zones = FIXTURE.overlay or {}, {}, {}
    for id in pairs(overlay) do mapIDs[#mapIDs + 1] = id end
    table.sort(mapIDs, function(a, b) return tonumber(a) < tonumber(b) end)
    for _, id in ipairs(mapIDs) do
        local rows, allAreas, byGeom, exploredAreas = overlay[id], {}, {}, {}
        for _, row in ipairs(rows) do
            byGeom[rect_key(row.w, row.h, row.x, row.y)] = row.areas or {}
            for _, area in ipairs(row.areas or {}) do allAreas[area] = true end
        end
        local rects, unmatched = api.GetExploredMapTextures(tonumber(id)) or {}, 0
        for _, rect in ipairs(rects) do
            local key = rect_key(rect.textureWidth, rect.textureHeight, rect.offsetX, rect.offsetY)
            local areas = byGeom[key]
            if areas then
                for _, area in ipairs(areas) do exploredAreas[area] = true end
            else
                unmatched = unmatched + 1
            end
        end
        local missing = {}
        for _, area in ipairs(sorted_keys(allAreas)) do
            if not exploredAreas[area] then missing[#missing + 1] = area end
        end
        zones[#zones + 1] = {
            uiMapID = tonumber(id), rectsTotal = #rows, rectsExplored = #rects,
            exploredAreas = sorted_keys(exploredAreas), missingAreas = missing,
            unmatched = unmatched,
        }
    end
    local grid = FIXTURE.grid or {}
    local resolution = num(grid.resolution)
    return {
        zones = zones, textureCalls = #zones,
        gridCalls = resolution and (resolution * resolution * #zones) or nil,
    }
end

local extraConfigIDs = {}
local discovery = ns.LegacyDiscovery.discover(extraConfigIDs)
local frames, enums, frameConfigIDs = {}, {}, {}
for _, frame in ipairs(discovery.frames or {}) do
    local fields = {}
    for key, value in pairs(frame.fields or {}) do fields[key] = plain(value) end
    frames[#frames + 1] = { name = plain(frame.name), shown = plain(frame.shown), fields = fields }
end
table.sort(frames, function(a, b) return tostring(a.name) < tostring(b.name) end)
for _, entry in ipairs(discovery.enums or {}) do enums[#enums + 1] = plain(entry) end
table.sort(enums)
for _, id in ipairs(extraConfigIDs) do frameConfigIDs[#frameConfigIDs + 1] = plain(id) end
table.sort(frameConfigIDs)

local result = {
    case = plain(FIXTURE.case),
    unitName = type(_G.UnitName) == "function" and plain(_G.UnitName("player")) or nil,
    legacy = { source = plain(legacy.source), configs = configs },
    discovery = { enums = enums, frames = frames, frameConfigIDs = frameConfigIDs },
}
result.legacy.points = rollup()      -- nil leaves the field out of the JSON
result.exploration = exploration()   -- nil means the API was absent, not zero

-- ------------------------------------------------------------- JSON encoder
local ESCAPES = { ["\\"] = "\\\\", ['"'] = '\\"', ["\n"] = "\\n", ["\r"] = "\\r", ["\t"] = "\\t" }
local function quote(s)
    return '"' .. s:gsub('[%z\1-\31\\"]', function(c)
        return ESCAPES[c] or string.format("\\%03d", c:byte())
    end) .. '"'
end
local function encode(value, out)
    local t = type(value)
    if value == nil then
        out[#out + 1] = "null"
    elseif t == "boolean" then
        out[#out + 1] = value and "true" or "false"
    elseif t == "number" then
        out[#out + 1] = string.format("%.14g", value)
    elseif t == "string" then
        out[#out + 1] = quote(value)
    elseif t == "table" then
        local count = 0
        for _ in pairs(value) do count = count + 1 end
        local isList = true
        if count > 0 then
            for key in pairs(value) do
                if type(key) ~= "number" or key < 1 or key % 1 ~= 0 or key > count then isList = false end
            end
            if isList then
                for i = 1, count do if value[i] == nil then isList = false end end
            end
        end
        if isList then
            out[#out + 1] = "["
            for i = 1, count do
                if i > 1 then out[#out + 1] = "," end
                encode(value[i], out)
            end
            out[#out + 1] = "]"
        else
            local keys = {}
            for key in pairs(value) do keys[#keys + 1] = key end
            table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
            out[#out + 1] = "{"
            for i, key in ipairs(keys) do
                if i > 1 then out[#out + 1] = "," end
                out[#out + 1] = quote(tostring(key))
                out[#out + 1] = ":"
                encode(value[key], out)
            end
            out[#out + 1] = "}"
        end
    else
        error("probe: cannot encode " .. t)
    end
end
local encoded = {}
encode(result, encoded)
print("PROBE_JSON " .. table.concat(encoded))
