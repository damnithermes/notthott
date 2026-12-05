-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- SpawnPins: an NPC's recorded spawn points, drawn on the map the client already has open.
--
-- The points are SpawnData (generated from the server's world dump), stored as fractions of the
-- map each point was recorded on. This file never ships a map: the client's own picture is the
-- background, and a pin is a small square frame placed on it. Nothing is drawn until a player
-- asks for one creature (/notthott map <id>), and then only on the map the world map shows.
--
-- All the geometry comes from the client too. C_Map.GetMapRectOnMap gives a map's rectangle
-- inside any ancestor, so a point keyed to Durotar draws on Kalimdor and on the world map
-- through the same call, and a point keyed to Orgrimmar draws on Durotar even though Orgrimmar
-- and Durotar are siblings under the continent.
--
-- A creature with no recorded spawn gets no pin and no guessed position: show() says so and
-- the map is left alone.

local _, ns = ... 
local plain = ns.Compat.plain

local SpawnPins = {}
ns.SpawnPins = SpawnPins

local PIN_SIZE = 7
local PIN_COLOR = { 1, 0.82, 0.25, 0.95 }
local PIN_EDGE = { 0, 0, 0, 0.85 }
local MAX_PINS = 600
local MAX_DEPTH = 12
local TICK = 0.25

local target          -- the creature id on display, or nil
local pool = {}       -- pin frames, reused between draws
local ticker          -- our frame, which only ticks while a creature is selected
local ticks = 0
local lastSignature

-- ---------------------------------------------------------------- map geometry

local function mapInfo(mapID)
    if not (mapID and C_Map and C_Map.GetMapInfo) then return nil end
    local ok, info = pcall(C_Map.GetMapInfo, mapID)
    return (ok and type(info) == "table") and info or nil
end

-- A map and its parents, nearest first. Stops at a map the client does not know or at the world.
local function lineage(mapID)
    local chain = {}
    local id = mapID
    for _ = 1, MAX_DEPTH do
        if not id or id == 0 then break end
        chain[#chain + 1] = id
        local info = mapInfo(id)
        if not info then break end
        id = plain(info.parentMapID)
    end
    return chain
end

-- The lowest map both are inside of, or nil when they are on different continents.
local function commonAncestor(a, b)
    local seen = {}
    for _, id in ipairs(lineage(a)) do seen[id] = true end
    for _, id in ipairs(lineage(b)) do
        if seen[id] then return id end
    end
    return nil
end

-- The unit square of `child` expressed in `ancestor`'s coordinates, or nil when the client
-- cannot place it. Composed one parent at a time, so an intermediate map without a rectangle
-- makes the whole answer "no" instead of a wrong rectangle.
local function rectIn(child, ancestor)
    local x0, x1, y0, y1 = 0, 1, 0, 1
    local id = child
    for _ = 1, MAX_DEPTH do
        if not id or id == ancestor then return x0, x1, y0, y1 end
        local info = mapInfo(id)
        if not info then return nil end
        local parent = plain(info.parentMapID)
        if not parent or parent == 0 then return nil end
        local ok, minX, maxX, minY, maxY = pcall(C_Map.GetMapRectOnMap, id, parent)
        if not (ok and type(minX) == "number" and type(maxX) == "number"
                and type(minY) == "number" and type(maxY) == "number") then
            return nil
        end
        if maxX == minX or maxY == minY then return nil end
        x0, x1 = minX + x0 * (maxX - minX), minX + x1 * (maxX - minX)
        y0, y1 = minY + y0 * (maxY - minY), minY + y1 * (maxY - minY)
        id = parent
    end
    return nil
end

-- Where a point on `frameMap` lands on `displayMap`, or nil when the two share no ancestor.
-- Returns the two placement functions so a draw computes each pair of maps once.
local function placer(frameMap, displayMap)
    if frameMap == displayMap then
        return function(u, v) return u, v end
    end
    local common = commonAncestor(frameMap, displayMap)
    if not common then return nil end
    local fx0, fx1, fy0, fy1 = rectIn(frameMap, common)
    if not fx0 then return nil end
    if displayMap == common then
        return function(u, v)
            return fx0 + u * (fx1 - fx0), fy0 + v * (fy1 - fy0)
        end
    end
    local dx0, dx1, dy0, dy1 = rectIn(displayMap, common)
    if not dx0 then return nil end
    return function(u, v)
        local x = fx0 + u * (fx1 - fx0)
        local y = fy0 + v * (fy1 - fy0)
        return (x - dx0) / (dx1 - dx0), (y - dy0) / (dy1 - dy0)
    end
end

-- ------------------------------------------------------------------- the frame

-- The frame the client draws the map picture into. Named differently across clients, so try
-- each, and fall back to the world map itself rather than to nothing.
local function canvas()
    local map = _G.WorldMapFrame
    if not map then return nil end
    local scroll = map.ScrollContainer
    if scroll and scroll.Child then return scroll.Child end
    if type(map.GetCanvas) == "function" then
        local ok, region = pcall(map.GetCanvas, map)
        if ok and region then return region end
    end
    return scroll or map
end

local function openMapID()
    local map = _G.WorldMapFrame
    if not map then return nil end
    if type(map.GetMapID) == "function" then
        local ok, id = pcall(map.GetMapID, map)
        if ok then return plain(id) end
    end
    if C_Map and C_Map.GetBestMapForUnit then
        local ok, id = pcall(C_Map.GetBestMapForUnit, "player")
        if ok then return plain(id) end
    end
    return nil
end

local function mapShown()
    local map = _G.WorldMapFrame
    if not map or type(map.IsShown) ~= "function" then return false end
    local ok, shown = pcall(map.IsShown, map)
    return ok and shown and true or false
end

local function pinFrame(index, parent)
    local pin = pool[index]
    if not pin then
        pin = CreateFrame("Frame", nil, parent)
        pin:SetSize(PIN_SIZE, PIN_SIZE)
        local edge = pin:CreateTexture(nil, "BACKGROUND")
        edge:SetPoint("TOPLEFT", pin, "TOPLEFT", -1, 1)
        edge:SetPoint("BOTTOMRIGHT", pin, "BOTTOMRIGHT", 1, -1)
        edge:SetColorTexture(PIN_EDGE[1], PIN_EDGE[2], PIN_EDGE[3], PIN_EDGE[4])
        local fill = pin:CreateTexture(nil, "ARTWORK")
        fill:SetAllPoints(pin)
        fill:SetColorTexture(PIN_COLOR[1], PIN_COLOR[2], PIN_COLOR[3], PIN_COLOR[4])
        pool[index] = pin
    end
    if pin:GetParent() ~= parent then pin:SetParent(parent) end
    return pin
end

local function hidePins()
    for i = 1, #pool do pool[i]:Hide() end
end

-- --------------------------------------------------------------------- drawing

local function signature(npc, mapID, width, height)
    return npc .. ":" .. mapID .. ":" .. width .. "x" .. height
end

-- Points of one creature on one map, as {u, v} pairs.
local function readPoints(packed)
    local points = {}
    for i = 1, #packed - 7, 8 do
        points[#points + 1] = {
            tonumber(packed:sub(i, i + 3)) / 9999,
            tonumber(packed:sub(i + 4, i + 7)) / 9999,
        }
    end
    return points
end

-- Draws the selected creature on the map that is open. Returns how many pins are showing.
function SpawnPins.draw()
    local npc = target
    local data = ns.SpawnData
    if not (npc and data and data.points[npc]) then
        hidePins()
        lastSignature = nil
        return 0
    end
    local parent = canvas()
    if not (parent and mapShown()) then
        hidePins()
        lastSignature = nil
        return 0
    end
    local display = openMapID()
    local width, height = parent:GetWidth(), parent:GetHeight()
    if not (display and width and width > 0 and height and height > 0) then
        hidePins()
        lastSignature = nil
        return 0
    end
    lastSignature = signature(npc, display, width, height)

    local level = parent:GetFrameLevel()
    local count = 0
    for frameMap, packed in pairs(data.points[npc]) do
        local place = placer(plain(frameMap), display)
        if place then
            for _, point in ipairs(readPoints(packed)) do
                if count >= MAX_PINS then break end
                local u, v = place(point[1], point[2])
                if u and v and u >= 0 and u <= 1 and v >= 0 and v <= 1 then
                    count = count + 1
                    local pin = pinFrame(count, parent)
                    pin:SetFrameLevel(level + 8)
                    pin:ClearAllPoints()
                    pin:SetPoint("CENTER", parent, "TOPLEFT", u * width, -v * height)
                    pin:Show()
                end
            end
        end
    end
    for i = count + 1, #pool do pool[i]:Hide() end
    return count
end

local function tick(_, since)
    if not target then return end
    ticks = ticks + (since or 0)
    if ticks < TICK then return end
    ticks = 0
    if not mapShown() then
        if lastSignature then hidePins(); lastSignature = nil end
        return
    end
    local parent = canvas()
    local display = openMapID()
    if parent and display then
        local sig = signature(target, display, parent:GetWidth() or 0, parent:GetHeight() or 0)
        if sig == lastSignature then return end
    end
    SpawnPins.draw()
end

function SpawnPins.watch()
    if ticker then return ticker end
    ticker = CreateFrame("Frame")
    ticker:SetScript("OnUpdate", tick)
    return ticker
end

-- ------------------------------------------------------------------- the answers

-- How many recorded points a creature has, and on which maps (uiMapID -> count).
function SpawnPins.counts(npcID)
    local data = ns.SpawnData
    local points = data and data.points[npcID]
    if not points then return nil end
    local counts, total, main = {}, 0, nil
    for mapID, packed in pairs(points) do
        local count = math.floor(#packed / 8)
        counts[mapID] = count
        total = total + count
        -- The lowest map wins a tie, so two maps with the same number of points open the
        -- same one on every run instead of whichever pairs() happened to visit first.
        if not main or count > counts[main] or (count == counts[main] and mapID < main) then
            main = mapID
        end
    end
    return counts, total, main
end

-- The knowledge base's zone text for a creature, verbatim, or nil when it has none.
function SpawnPins.zoneText(npcID)
    local data = ns.SpawnData
    if not (data and data.zone and data.zones) then return nil end
    local index = data.zone[npcID]
    return index and data.zones[index] or nil
end

function SpawnPins.target()
    return target
end

function SpawnPins.hide()
    target = nil
    lastSignature = nil
    hidePins()
end

-- Select a creature and open the map that holds most of its points. Returns
-- (ok, mapID, count, total); `ok` is false when the creature has no recorded spawn, and then
-- nothing is drawn and no map is opened.
function SpawnPins.show(npcID)
    local counts, total, main = SpawnPins.counts(npcID)
    if not counts then
        SpawnPins.hide()
        return false, nil, 0, 0
    end
    target = npcID
    if main and C_Map and C_Map.OpenWorldMap then
        pcall(C_Map.OpenWorldMap, main)
    end
    SpawnPins.watch()
    local drawn = SpawnPins.draw()
    return true, main, drawn, total
end
