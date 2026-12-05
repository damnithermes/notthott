-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- addon_spawn_pins.lua: the spawn pin layer against a stubbed client, without the game.
--
-- addon_release.py runs this before it will build a zip. The client is not here, so this file
-- supplies the four things SpawnPins reads — WorldMapFrame with a canvas, C_Map.GetMapInfo,
-- C_Map.GetMapRectOnMap and C_Map.OpenWorldMap — and then loads the shipped SpawnData.lua and
-- SpawnPins.lua unmodified.
--
-- The rectangles are the client's own, read once from UiMapAssignment of build 1.60.1.71139:
-- the child's picture inside its parent, in the parent's fractions. They are literals here on
-- purpose: a test that recomputed them with the same arithmetic as the generator would agree
-- with the generator even when both are wrong.
--
-- It proves: a creature's points land on the map it was recorded on; the same points follow the
-- map to an ancestor (the zone onto the continent, the continent onto the world); a point keyed
-- to a city draws on the zone beside it; a creature with no recorded spawn draws nothing and
-- opens nothing; clearing hides every pin; and a known NPC lands where the game itself puts it
-- (Marshal Dughan in Goldshire, 42/66 of Elwynn), which is what catches a transposed projection.
--
--     lua5.1 testing/addon_spawn_pins.lua [addon dir]

local dir = arg[1] or "wow-character/router/hermes-addon/HermesAddon"

local failures = 0
local function fail(message)
    failures = failures + 1
    print("FAIL " .. message)
end

local function near(actual, expected, tolerance)
    if type(actual) ~= "number" then return false end
    return math.abs(actual - expected) <= (tolerance or 1e-6)
end

-- ----------------------------------------------------------------- the client

local CANVAS_WIDTH, CANVAS_HEIGHT = 1002, 668

local function newRegion()
    local region = { shown = true, width = 0, height = 0, level = 1, parent = nil, point = nil }
    function region:SetSize(w, h) self.width, self.height = w, h end
    function region:GetWidth() return self.width end
    function region:GetHeight() return self.height end
    function region:SetParent(p) self.parent = p end
    function region:GetParent() return self.parent end
    function region:Show() self.shown = true end
    function region:Hide() self.shown = false end
    function region:IsShown() return self.shown end
    function region:SetFrameLevel(n) self.level = n end
    function region:GetFrameLevel() return self.level end
    function region:SetScript(name, fn) self[name] = fn end
    function region:GetScript(name) return self[name] end
    function region:CreateTexture() return newRegion() end
    function region:SetAllPoints() end
    function region:SetColorTexture() end
    function region:ClearAllPoints() self.point = nil end
    function region:SetPoint(point, relativeTo, relativePoint, x, y)
        self.point = { point = point, relativeTo = relativeTo, relativePoint = relativePoint,
                       x = x, y = y }
    end
    return region
end

local created = {}
function CreateFrame()
    local frame = newRegion()
    created[#created + 1] = frame
    return frame
end

local map = newRegion()
map.shown = false
map.mapID = 1429
map.ScrollContainer = newRegion()
map.ScrollContainer.Child = newRegion()
map.ScrollContainer.Child:SetSize(CANVAS_WIDTH, CANVAS_HEIGHT)
function map:IsShown() return self.shown end
function map:GetMapID() return self.mapID end
WorldMapFrame = map

-- uiMapID -> parent, and the parent's name, for the maps the tests walk.
local PARENT = {
    [1429] = 1415, [1436] = 1415, [1431] = 1415, [1453] = 1415,
    [1454] = 1414, [1411] = 1414,
    [1415] = 947, [1414] = 947,
    [947] = 0,
}

-- { child, parent, minX, maxX, minY, maxY } — the child's picture on its parent.
local RECTS = {
    { 1429, 1415, 0.410927, 0.509530, 0.656515, 0.755148 },  -- Elwynn on Eastern Kingdoms
    { 1453, 1415, 0.405600, 0.454961, 0.658912, 0.708273 },  -- Stormwind on Eastern Kingdoms
    { 1436, 1415, 0.368846, 0.468278, 0.718749, 0.818181 },  -- Westfall on Eastern Kingdoms
    { 1454, 1414, 0.563786, 0.601900, 0.429052, 0.467181 },  -- Orgrimmar on Kalimdor
    { 1411, 1414, 0.517098, 0.660781, 0.448028, 0.591711 },  -- Durotar on Kalimdor
    { 1415, 947,  0.550500, 0.896600, 0.099400, 0.869100 },  -- Eastern Kingdoms on Azeroth
    { 1414, 947,  0.039900, 0.408300, 0.085500, 0.923400 },  -- Kalimdor on Azeroth
}
local RECT = {}
for _, row in ipairs(RECTS) do RECT[row[1] * 10000 + row[2]] = row end

local opened
C_Map = {
    OpenWorldMap = function(id) opened = id end,
    GetBestMapForUnit = function() return map.mapID end,
    GetMapInfo = function(id)
        if not PARENT[id] then return nil end
        return { mapID = id, parentMapID = PARENT[id], name = "map " .. id, mapType = 3 }
    end,
    GetMapRectOnMap = function(child, ancestor)
        local row = RECT[child * 10000 + ancestor]
        if not row then return nil end
        return row[3], row[4], row[5], row[6]
    end,
}

-- -------------------------------------------------------------------- the addon

local Compat = { plain = function(v) return v end }
local ns = { Compat = Compat }

local function load(path)
    local chunk, err = loadfile(path)
    if not chunk then
        print("FAIL cannot load " .. path .. ": " .. tostring(err))
        os.exit(1)
    end
    setfenv(chunk, setmetatable({}, { __index = _G }))
    chunk("Notthott", ns)
end

load(dir .. "/SpawnData.lua")
load(dir .. "/SpawnPins.lua")

local Pins, Data = ns.SpawnPins, ns.SpawnData
if not Pins then print("FAIL SpawnPins is not in the namespace") os.exit(1) end
if not Data then print("FAIL SpawnData is not in the namespace") os.exit(1) end

-- --------------------------------------------------------------------- helpers

local function visiblePins()
    local count = 0
    for _, frame in ipairs(created) do
        if frame.shown and frame.parent == map.ScrollContainer.Child then count = count + 1 end
    end
    return count
end

local function pins()
    local list = {}
    for _, frame in ipairs(created) do
        if frame.shown and frame.parent == map.ScrollContainer.Child and frame.point then
            list[#list + 1] = frame
        end
    end
    return list
end

-- The packed points of one creature on one map, decoded independently of SpawnPins.
local function stored(npc, uiMapID)
    local packed = Data.points[npc] and Data.points[npc][uiMapID]
    if not packed then return nil end
    local out = {}
    for i = 1, #packed - 7, 8 do
        out[#out + 1] = { tonumber(packed:sub(i, i + 3)), tonumber(packed:sub(i + 4, i + 7)) }
    end
    return out
end

local function insideCanvas(frame)
    local x, y = frame.point.x / CANVAS_WIDTH, -frame.point.y / CANVAS_HEIGHT
    return x >= -0.001 and x <= 1.001 and y >= -0.001 and y <= 1.001
end

-- ---------------------------------------------------------------- the tests

map.shown = true

-- Every expected position must have a pin within a pixel, and no pin beyond the set.
local function expectPinsAndPlaces(expected, label)
    local drew = pins()
    if #drew ~= #expected then
        fail(string.format("%s: %d pins, expected %d", label, #drew, #expected))
        return
    end
    local used = {}
    local matched = 0
    for _, want in ipairs(expected) do
        for index, frame in ipairs(drew) do
            if not used[index] and near(frame.point.x, want[1], 0.75) and near(-frame.point.y, want[2], 0.75) then
                used[index] = true
                matched = matched + 1
                break
            end
        end
    end
    if matched ~= #expected then
        fail(string.format("%s: %d of %d pins are where the rectangles put them", label, matched, #expected))
    end
end

-- 1. The zone the creature was recorded on: one pin per stored point, at the stored fraction.
map.mapID, opened = 1429, nil
local ok = Pins.show(6)
if not ok then fail("creature 6 (Kobold Vermin) has no pins") end
if opened ~= 1429 then fail("show(6) opened map " .. tostring(opened) .. ", expected 1429") end
local points = stored(6, 1429)
if not points then
    fail("SpawnData holds no points for creature 6 on Elwynn")
else
    if visiblePins() ~= #points then
        fail(string.format("creature 6 drew %d pins, expected %d", visiblePins(), #points))
    end
    local drew = pins()
    local wanted = {}
    for _, point in ipairs(points) do wanted[point[1] .. ":" .. point[2]] = true end
    local matched = 0
    for _, frame in ipairs(drew) do
        local u = frame.point.x / CANVAS_WIDTH * 9999
        local v = -frame.point.y / CANVAS_HEIGHT * 9999
        if wanted[math.floor(u + 0.5) .. ":" .. math.floor(v + 0.5)] then matched = matched + 1 end
        if not insideCanvas(frame) then fail("a pin of creature 6 is off the map") end
    end
    if matched ~= #points then
        fail(string.format("%d of creature 6's pins sit where the data says, expected %d", matched, #points))
    end
end

-- 2. The same points on the continent: composed through the client's own rectangle.
map.mapID = 1415
Pins.draw()
local first = points and points[1]
if first and visiblePins() ~= #points then
    fail("creature 6 did not follow the map to Eastern Kingdoms")
end
if first then
    local expectedX = (0.410927 + first[1] / 9999 * (0.509530 - 0.410927)) * CANVAS_WIDTH
    local expectedY = (0.656515 + first[2] / 9999 * (0.755148 - 0.656515)) * CANVAS_HEIGHT
    local drew = pins()
    local best
    for _, frame in ipairs(drew) do
        if not best or math.abs(frame.point.x - expectedX) < math.abs(best.point.x - expectedX) then
            best = frame
        end
    end
    if not (best and near(best.point.x, expectedX, 0.75) and near(-best.point.y, expectedY, 0.75)) then
        fail(string.format("Elwynn on Eastern Kingdoms: nearest pin at %s, expected %.1f,%.1f",
            best and string.format("%.1f,%.1f", best.point.x, -best.point.y) or "none",
            expectedX, expectedY))
    end
end

-- 3. Two levels up: the world map.
map.mapID = 947
Pins.draw()
if first then
    local onEkX = 0.410927 + first[1] / 9999 * (0.509530 - 0.410927)
    local onEkY = 0.656515 + first[2] / 9999 * (0.755148 - 0.656515)
    local expectedX = (0.550500 + onEkX * (0.896600 - 0.550500)) * CANVAS_WIDTH
    local expectedY = (0.099400 + onEkY * (0.869100 - 0.099400)) * CANVAS_HEIGHT
    local best
    for _, frame in ipairs(pins()) do
        if not best or math.abs(frame.point.x - expectedX) < math.abs(best.point.x - expectedX) then
            best = frame
        end
    end
    if not (best and near(best.point.x, expectedX, 0.75) and near(-best.point.y, expectedY, 0.75)) then
        fail("Elwynn on the world map is not where Eastern Kingdoms puts it")
    end
end

-- 4. A map the client cannot place: nothing is drawn rather than something guessed.
map.mapID = 1431
Pins.draw()
if visiblePins() ~= 0 then
    fail("creature 6 drew " .. visiblePins() .. " pins on a map the fixture cannot place")
end

-- 5. A city beside the zone: Stormwind's guard on the Elwynn map. Stormwind and Elwynn are
--    siblings under Eastern Kingdoms, so this only draws through their common ancestor.
map.mapID = 1429
ok = Pins.show(68)
if not ok then fail("creature 68 (Stormwind City Guard) has no pins") end
local city = stored(68, 1453) or {}
local inside = {}
for _, point in ipairs(city) do
    local u, v = point[1] / 9999, point[2] / 9999
    local cx = 0.405600 + u * (0.454961 - 0.405600)   -- Stormwind on Eastern Kingdoms
    local cy = 0.658912 + v * (0.708273 - 0.658912)
    local du = (cx - 0.410927) / (0.509530 - 0.410927)  -- Eastern Kingdoms into Elwynn
    local dv = (cy - 0.656515) / (0.755148 - 0.656515)
    if du >= 0 and du <= 1 and dv >= 0 and dv <= 1 then
        inside[#inside + 1] = { du * CANVAS_WIDTH, dv * CANVAS_HEIGHT }
    end
end
if #inside == 0 then
    fail("the fixture has no Stormwind point inside Elwynn, so the sibling case proves nothing")
else
    expectPinsAndPlaces(inside, "Stormwind on the Elwynn map")
end

-- 6. Two zones, one continent: both families draw on the continent.
map.mapID = 1415
ok = Pins.show(36)
local total = (stored(36, 1429) and #stored(36, 1429) or 0) + (stored(36, 1436) and #stored(36, 1436) or 0)
if not ok then fail("creature 36 (Harvest Golem) has no pins") end
local expected = {}
for _, pair in ipairs({ { 1429, 0.410927, 0.509530, 0.656515, 0.755148 },
                        { 1436, 0.368846, 0.468278, 0.718749, 0.818181 } }) do
    for _, point in ipairs(stored(36, pair[1]) or {}) do
        expected[#expected + 1] = {
            (pair[2] + point[1] / 9999 * (pair[3] - pair[2])) * CANVAS_WIDTH,
            (pair[4] + point[2] / 9999 * (pair[5] - pair[4])) * CANVAS_HEIGHT,
        }
    end
end
if visiblePins() ~= total then
    fail(string.format("creature 36 (Harvest Golem) drew %d pins on Eastern Kingdoms, expected %d",
        visiblePins(), total))
else
    expectPinsAndPlaces(expected, "Harvest Golem on Eastern Kingdoms")
end

-- 7. Nothing recorded: no pin, no map opened, and the previous selection is gone.
opened = nil
map.mapID = 1429
local shown, uiMapID, drawn = Pins.show(19)
if shown then fail("creature 19 has a recorded spawn, which it does not") end
if uiMapID ~= nil or drawn ~= 0 then fail("show(19) returned a map for a creature with no spawn") end
if opened ~= nil then fail("show(19) opened map " .. tostring(opened)) end
if visiblePins() ~= 0 then fail("creature 19 left " .. visiblePins() .. " pins on the map") end
if Pins.zoneText(19) and Pins.zoneText(19) ~= "" then
    fail("creature 19 carries a zone label for a spawn it does not have")
end

-- 8. Clearing.
Pins.show(6)
Pins.hide()
if visiblePins() ~= 0 then fail("hide() left " .. visiblePins() .. " pins") end

-- 9. The zone label is the knowledge base's text, not a map name.
if Pins.zoneText(6) ~= "Elwynn Forest" then
    fail("creature 6's zone label is " .. tostring(Pins.zoneText(6)) .. ", expected Elwynn Forest")
end

-- 10. A landmark the game itself places: Marshal Dughan stands in Goldshire, which the
--     world map puts at 42 / 66 of Elwynn Forest. The expected percentages are hard-coded
--     here on purpose: recomputing them with the generator's arithmetic would agree with
--     the generator even if its axes were transposed. This is the case that goes red when
--     world x and y are swapped, which is what this client's zone maps do.
map.mapID = 1429
Pins.show(240)
local landmark = pins()
local nearest, bestX, bestY
for _, frame in ipairs(landmark) do
    local x, y = frame.point.x / CANVAS_WIDTH, -frame.point.y / CANVAS_HEIGHT
    local d = math.sqrt((x - 0.42) ^ 2 + (y - 0.66) ^ 2)
    if not nearest or d < nearest then
        nearest, bestX, bestY = d, x, y
    end
end
if not nearest then
    fail("creature 240 (Marshal Dughan) drew no pin on the Elwynn map")
elseif nearest > 0.02 then
    fail(string.format("Marshal Dughan draws at %.0f,%.0f of Elwynn; Goldshire is 42,66",
        bestX * 100, bestY * 100))
end

if failures > 0 then
    print(string.format("%d failure(s) in the spawn pin layer", failures))
    os.exit(1)
end
print("spawn pins: 10 cases pass (zone, continent, world map, unplaceable map, city beside zone,"
    .. " two zones, no recorded spawn, clear, zone label, Goldshire landmark)")
