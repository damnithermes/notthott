-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Section exploration: the fog rectangles the client has revealed, per world-map zone.
--
-- C_MapExplorationInfo.GetExploredMapTextures returns geometry only — textureWidth,
-- textureHeight, offsetX, offsetY — and no area ids. The import names a rectangle by
-- joining it to the client's WorldMapOverlay table on (UiMapArtID, the same four
-- numbers), so this file captures the art id beside the rectangles and nothing else.
-- It never bundles that table, never scans a grid and never calls per rectangle:
-- one read-only call per zone map at dump time.
--
-- Absent is not zero. A map the client answers with no rectangles carries a reason,
-- a failed call carries its error, and a missing API is recorded once at the top. A
-- reader can tell "no ground revealed yet" from "this capture did not read it".

local _, ns = ...
local plain = ns.Compat.plain

-- The zone maps of the two continents the client's UiMap table holds: 24 in Kalimdor,
-- 26 in the Eastern Kingdoms. Ids only; each map's UiMapArtID is asked of the client.
local KALIMDOR = {
    1411, 1412, 1413, 1438, 1439, 1440, 1441, 1442, 1443, 1444, 1445, 1446,
    1447, 1448, 1449, 1450, 1451, 1452, 1454, 1456, 1457, 2482, 2524, 2652,
}
local EASTERN_KINGDOMS = {
    1416, 1417, 1418, 1419, 1420, 1421, 1422, 1423, 1424, 1425, 1426, 1427,
    1428, 1429, 1430, 1431, 1432, 1433, 1434, 1435, 1436, 1437, 1453, 1455,
    1458, 2548,
}

local function clientBuild()
    if not GetBuildInfo then return nil end
    local _, build = GetBuildInfo()
    return tonumber(plain(build))
end

-- UiMapArtID for a zone map, or nil and why not.
local function artID(uiMapID)
    if not (C_Map and C_Map.GetMapArtID) then
        return nil, "C_Map.GetMapArtID missing"
    end
    local ok, art = pcall(C_Map.GetMapArtID, uiMapID)
    art = ok and tonumber(plain(art)) or nil
    if not art then return nil, "C_Map.GetMapArtID(" .. tostring(uiMapID) .. ") did not answer" end
    return art
end

-- One zone: its art id and one entry per explored rectangle, in the client's order.
-- A rectangle is { textureWidth, textureHeight, offsetX, offsetY }, the same field
-- order the import joins on.
local function readZone(uiMapID)
    local zone = {}
    local art, artError = artID(uiMapID)
    if art then zone.artID = art else zone.artIDError = artError end
    local api = C_MapExplorationInfo
    if not (api and api.GetExploredMapTextures) then
        zone.error = "C_MapExplorationInfo.GetExploredMapTextures missing"
        return zone
    end
    local ok, rects = pcall(api.GetExploredMapTextures, uiMapID)
    if not ok then
        zone.error = "GetExploredMapTextures failed: " .. tostring(rects)
        return zone
    end
    if type(rects) ~= "table" then
        zone.error = "GetExploredMapTextures returned " .. type(rects)
        return zone
    end
    local explored, unreadable = {}, 0
    for _, entry in ipairs(rects) do
        local w = type(entry) == "table" and tonumber(plain(entry.textureWidth)) or nil
        local h = type(entry) == "table" and tonumber(plain(entry.textureHeight)) or nil
        local x = type(entry) == "table" and tonumber(plain(entry.offsetX)) or nil
        local y = type(entry) == "table" and tonumber(plain(entry.offsetY)) or nil
        if w and h and x and y then
            explored[#explored + 1] = { w, h, x, y }
        else
            unreadable = unreadable + 1
        end
    end
    zone.exploredRects = explored
    if unreadable > 0 then zone.unreadableRects = unreadable end
    if #explored == 0 then
        -- The import decides which zero this is: a map with no fog rectangles in the
        -- client table (drawn unfogged) or a zone with fog and nothing revealed yet.
        zone.reason = "the client returned no explored fog rectangles for this map"
    end
    return zone
end

local function collectExploration()
    local exploration = {
        build = clientBuild(),
        zones = {},
    }
    local api = C_MapExplorationInfo
    if not (api and api.GetExploredMapTextures) then
        exploration.available = false
        exploration.reason = "C_MapExplorationInfo.GetExploredMapTextures missing"
        return exploration
    end
    exploration.available = true
    for _, list in ipairs({ KALIMDOR, EASTERN_KINGDOMS }) do
        for _, uiMapID in ipairs(list) do
            local ok, zone = pcall(readZone, uiMapID)
            if ok then
                exploration.zones[tostring(uiMapID)] = zone
            else
                exploration.zones[tostring(uiMapID)] = {
                    error = "exploration read failed: " .. tostring(zone),
                }
            end
        end
    end
    return exploration
end

ns.Snapshot.addSection("exploration", collectExploration)
