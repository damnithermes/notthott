-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Section observed: what the client is told while playing and otherwise throws away.
--
-- Three passive captures, all event listeners, zero requests to the server:
--   * xp[]    one row per CHAT_MSG_COMBAT_XP_GAIN line (kill or quest turn-in),
--             with the player's level, zone, subzone, group size and the level of
--             the hostile buffered at target time. This is the oracle for the dungeon model's
--             group XP rate, decay and quest XP share.
--   * units[] one row per hostile guid targeted inside one of the five instance
--             maps, once per session: level, classification and elite.
--   * drops[] one row per own CHAT_MSG_LOOT item, with the npc id of the last
--             hostile creature the client named.
--
-- Read-only client APIs only. No function replacement, no automation of play, no
-- id enumeration, no loot automation. Buffers are bounded; when a buffer fills the
-- oldest row falls off and dropped[] counts it, so nothing disappears silently.
-- Absent is never zero: a field the client did not answer is the string
-- "absent (api)" (or the api[] table names the missing reader), never 0 or false.
--
-- The one query: GetItemInfo on ids from a file the operator supplies (the three
-- Forever-custom ids are 287025, 274641, 275042). Nothing runs without that file,
-- at most ten per session, at least two seconds apart, never in a loop over a range.

local _, ns = ...
local plain, firstValue, callFirst = ns.Compat.plain, ns.Compat.firstValue, ns.Compat.callFirst
local resolve = ns.Compat.resolve

local Observed = {}
ns.Observed = Observed

Observed.ABSENT = "absent (api)"
Observed.MAX_XP = 4000
Observed.MAX_UNITS = 500
Observed.MAX_DROPS = 500
Observed.MAX_QUERIES = 10
Observed.QUERY_GAP = 2
Observed.TURN_IN_WINDOW = 3

-- The five instance maps of the dungeon model, keyed by the eighth return of
-- GetInstanceInfo (the instance's map id): 230/229/289/329/429, the maps behind
-- the 3,490 spawn rows named in wow-leveling/router/dungeon-plan/README.md.
-- A unit row carries mapID even when the set needs correcting on a newer build,
-- and mapsSeen[] names every instance in which a target was considered, so a
-- wrong set is visible rather than silent.
Observed.INSTANCE_MAPS = { [229] = true, [230] = true, [289] = true, [329] = true, [429] = true }

local GROUP_READERS = { "GetNumGroupMembers", "GetNumRaidMembers",
                        "GetNumSubgroupMembers", "GetNumPartyMembers" }
local READERS = {
    groupSize = GROUP_READERS,
    level = { "UnitLevel" }, zone = { "GetRealZoneText" }, subzone = { "GetSubZoneText" },
    classification = { "UnitClassification" }, guid = { "UnitGUID" },
    hostile = { "UnitCanAttack" }, instance = { "GetInstanceInfo" },
}

-- Session-only state: never saved, never carried across a /reload.
local unitSeen = {}
local seenMaps = {}
local lastNpcId -- loot provenance only; never used for XP
local hostileTarget -- one slot, read at target time; survives target disappearing
local pendingTurnIn
local queryCount, queryRunning = 0, false

local function orAbsent(value)
    if type(value) == "number" or type(value) == "string" or type(value) == "boolean" then return value end
    return Observed.ABSENT
end

local function section()
    local current = ns.Snapshot.current()
    if type(current.observed) ~= "table" then current.observed = {} end
    local s = current.observed
    if type(s.xp) ~= "table" then s.xp = {} end
    if type(s.units) ~= "table" then s.units = {} end
    if type(s.drops) ~= "table" then s.drops = {} end
    if type(s.api) ~= "table" then s.api = {} end
    if type(s.queries) ~= "table" then s.queries = { requested = 0, results = {} } end
    if type(s.queries.results) ~= "table" then s.queries.results = {} end
    if type(s.dropped) ~= "table" then s.dropped = { xp = 0, units = 0, drops = 0 } end
    if type(s.messages) ~= "table" then
        s.messages = { xpSeen = 0, xpParsed = 0, xpSecret = 0,
                       lootSeen = 0, lootParsed = 0, lootSecret = 0 }
    end
    if type(s.mapsSeen) ~= "table" then s.mapsSeen = {} end
    -- Caps are written on every pass so an older dump gains them on the next read.
    s.caps = { xp = Observed.MAX_XP, units = Observed.MAX_UNITS, drops = Observed.MAX_DROPS }
    return s
end

local function bump(s, field)
    s.messages[field] = (type(s.messages[field]) == "number" and s.messages[field] or 0) + 1
end

-- Cap and summarise: the oldest row falls off and dropped[name] counts it.
local function append(s, name, row)
    local list, cap = s[name], s.caps[name]
    if #list >= cap then
        table.remove(list, 1)
        s.dropped[name] = (type(s.dropped[name]) == "number" and s.dropped[name] or 0) + 1
    end
    list[#list + 1] = row
end

-- A reader that is missing on this build is named once and the path stops: no
-- fallback value is invented for it.
local function probeApi()
    local s = section()
    for name, paths in pairs(READERS) do
        local found = false
        for _, path in ipairs(paths) do
            if resolve(path) then found = true break end
        end
        if not found then s.api[name] = Observed.ABSENT end
    end
    if not resolve("C_Timer.After") then s.api.queryTimer = Observed.ABSENT end
    -- The loot-slot readers are not in the 70862 index; the loot window is never
    -- enumerated, so drops come only from the chat message the client shows.
    if not (resolve("GetNumLootItems") and resolve("GetLootSlotLink")) then
        s.api.lootSlots = Observed.ABSENT
    end
    return s
end

local function zoneText()
    return orAbsent(firstValue({ "GetRealZoneText" }))
end

local function subzoneText()
    return orAbsent(firstValue({ "GetSubZoneText" }))
end

-- Normalise reader semantics once; retain both other members and raw count.
-- partyMembers excludes self, groupSize always includes self (solo = 1).
local function groupSize()
    if not resolve(GROUP_READERS[1]) and not resolve(GROUP_READERS[2])
        and not resolve(GROUP_READERS[3]) and not resolve(GROUP_READERS[4]) then
        return Observed.ABSENT, nil
    end
    local r, path = callFirst(GROUP_READERS)
    local n = r and plain(r[1])
    if type(n) ~= "number" or n < 0 then return Observed.ABSENT, nil, Observed.ABSENT end
    -- Group/raid readers include self when grouped, party/subgroup readers do
    -- not. All readers return zero solo. Preserve the raw answer separately.
    local members = n
    if path == "GetNumGroupMembers" or path == "GetNumRaidMembers" then
        members = math.max(0, n - 1)
    end
    return members + 1, path, members, n
end

local function targetLevel()
    if not resolve("UnitLevel") then return Observed.ABSENT end
    return orAbsent(plain(firstValue({ "UnitLevel" }, "target")))
end

local function playerLevel()
    if not resolve("UnitLevel") then return Observed.ABSENT end
    return orAbsent(plain(firstValue({ "UnitLevel" }, "player")))
end

-- Modern GUID: Creature-<server>-<instance>-<zone>-<id>-<spawn>. The sixth field
-- is the creature id. Any other shape is not a creature id we can name: absent,
-- never a guess.
local function npcIdFromGuid(guid)
    if type(guid) ~= "string" then return Observed.ABSENT end
    local parts = {}
    for part in guid:gmatch("[^%-]+") do parts[#parts + 1] = part end
    if parts[1] == "Creature" and tonumber(parts[6]) then return tonumber(parts[6]) end
    return Observed.ABSENT
end

-- GetInstanceInfo's eighth return is the instance's map id, its second the type.
local function instance()
    local r = callFirst({ "GetInstanceInfo" })
    if not r then return Observed.ABSENT, Observed.ABSENT end
    return orAbsent(plain(r[8])), orAbsent(plain(r[2]))
end

-- ------------------------------------------------------------------ XP lines
local function onXpMessage(message)
    local s = section()
    bump(s, "xpSeen")
    local text = plain(message)
    if message ~= nil and text == nil then
        bump(s, "xpSecret")
        return
    end
    local kind, amount = ns.XpGains.parse(text)
    if type(amount) ~= "number" then return end
    bump(s, "xpParsed")
    local size, source, partyMembers, rawCount = groupSize()
    local now = time()
    local questId
    -- CHAT_MSG_COMBAT_XP_GAIN also fires on a quest turn-in. QUEST_TURNED_IN
    -- names the amount first or last; a matching nameless line is the same payout.
    if kind ~= "kill" and pendingTurnIn and pendingTurnIn.xp == amount
        and now - pendingTurnIn.at <= Observed.TURN_IN_WINDOW then
        kind = "quest"
        questId = pendingTurnIn.questId
        pendingTurnIn = nil
    end
    local mob = kind == "kill" and hostileTarget or nil
    local level = playerLevel()
    append(s, "xp", {
        time = now, amount = amount, level = level,
        zone = zoneText(), subzone = subzoneText(),
        groupSize = size, groupSizeSource = source,
        partyMembers = partyMembers or Observed.ABSENT, groupCountRaw = rawCount,
        targetLevel = mob and mob.level or Observed.ABSENT,
        mobLevel = mob and mob.level or Observed.ABSENT,
        npcId = mob and mob.npcId or Observed.ABSENT,
        entryGUID = mob and mob.entryGUID or Observed.ABSENT,
        classification = mob and mob.classification or Observed.ABSENT,
        elite = mob and mob.elite, -- false is a measured non-elite, not absence
        kind = kind, questId = questId, multiplier = Observed.ABSENT,
    })
    local row = s.xp[#s.xp]
    if row.elite == nil then row.elite = Observed.ABSENT end
    -- expected/multiplier are diagnostics against the pinned baseline, never a
    -- correction to captured XP or a learned change to the leveling model.
    local expected, baseline = ns.ObservedXp.expected(kind, level, mob, row.questId)
    row.expected = expected or Observed.ABSENT
    row.expectedSource = baseline or Observed.ABSENT
    if type(expected) == "number" and expected > 0 then row.multiplier = amount / expected end
end

local function onQuestTurnedIn(questId, xp)
    questId, xp = plain(questId), plain(xp)
    if type(xp) ~= "number" or xp <= 0 then return end
    local now = time()
    local rows = section().xp
    local row = rows[#rows]
    -- The client may deliver XP chat before QUEST_TURNED_IN. Only the latest
    -- unmatched nameless payout inside the short window can be the same reward.
    if row and row.kind == "other" and row.amount == xp
        and now - row.time <= Observed.TURN_IN_WINDOW then
        row.kind, row.questId = "quest", questId
        local expected, source = ns.ObservedXp.expected("quest", row.level, nil, questId)
        row.expected, row.expectedSource = expected or Observed.ABSENT, source or Observed.ABSENT
        row.multiplier = type(expected) == "number" and expected > 0 and xp / expected or Observed.ABSENT
        pendingTurnIn = nil
    else
        pendingTurnIn = { questId = questId, xp = xp, at = now }
    end
end

-- ------------------------------------------------------ units inside instances
local function onTargetChanged()
    local s = section()
    -- Snapshot before the instance/dedup filters: world kills and retargets need
    -- the same identity, even when no units[] row is emitted. Empty target events
    -- after death must not overwrite the last readable hostile.
    if resolve("UnitCanAttack") and plain(firstValue({ "UnitCanAttack" }, "player", "target")) then
        local guid = plain(firstValue({ "UnitGUID" }, "target"))
        local level = targetLevel()
        local classification = plain(firstValue({ "UnitClassification" }, "target"))
        local elite = Observed.ABSENT
        if type(classification) == "string" then
            elite = classification == "elite" or classification == "rareelite" or classification == "worldboss"
        end
        hostileTarget = { entryGUID = orAbsent(guid), npcId = npcIdFromGuid(guid),
            level = type(level) == "number" and level > 0 and level or Observed.ABSENT,
            classification = orAbsent(classification), elite = elite }
    end
    local mapID, instanceType = instance()
    if type(mapID) == "number" then
        seenMaps[mapID] = true
        s.mapsSeen[tostring(mapID)] = (s.mapsSeen[tostring(mapID)] or 0) + 1
    end
    if type(mapID) ~= "number" or not Observed.INSTANCE_MAPS[mapID] then return end
    if instanceType ~= "party" and instanceType ~= "raid" then return end
    if not resolve("UnitCanAttack") or not UnitCanAttack("player", "target") then return end
    local guid = plain(firstValue({ "UnitGUID" }, "target"))
    if type(guid) ~= "string" or unitSeen[guid] then return end
    local classification = plain(firstValue({ "UnitClassification" }, "target"))
    local elite = Observed.ABSENT
    if type(classification) == "string" then
        elite = classification == "elite" or classification == "rareelite" or classification == "worldboss"
    end
    local npcId = npcIdFromGuid(guid)
    unitSeen[guid] = true
    lastNpcId = npcId
    append(s, "units", {
        entryGUID = guid, npcId = npcId,
        level = targetLevel(), classification = orAbsent(classification),
        elite = elite, mapID = mapID, zone = zoneText(),
    })
end

-- -------------------------------------------------------------- observed drops
local function onLootMessage(message)
    local s = section()
    bump(s, "lootSeen")
    local text = plain(message)
    if message ~= nil and text == nil then
        bump(s, "lootSecret")
        return
    end
    local link, count = ns.Loot.parseOwn(text)
    if not link then return end
    local itemId = ns.Items.idFromLink(link)
    if type(itemId) ~= "number" then return end
    bump(s, "lootParsed")
    append(s, "drops", {
        npcId = lastNpcId or Observed.ABSENT, itemId = itemId,
        count = type(count) == "number" and count or 1, time = time(),
    })
end

-- The loot window is used only to refresh which creature the client last named.
-- No slot is read, no loot is taken, no request is sent.
local function onLootWindow()
    if not resolve("UnitGUID") then return end
    local guid = plain(firstValue({ "UnitGUID" }, "target"))
    if type(guid) == "string" then lastNpcId = npcIdFromGuid(guid) end
end

-- ------------------------------------------------------------- the one query
-- The operator's file defines NOTTHOTT_OBSERVED_IDS as an explicit list of known
-- ids. With no file the global is nil and this path does nothing at all: zero
-- requests. Ids are never generated, ranged or enumerated.
function Observed.queryIds()
    local ids = _G.NOTTHOTT_OBSERVED_IDS
    if type(ids) ~= "table" or queryRunning then return 0 end
    local s = section()
    if s.api.queryTimer == Observed.ABSENT then return 0 end
    local list, seen = {}, {}
    for _, id in ipairs(ids) do
        if type(id) == "number" and id > 0 and not seen[id] and #list < Observed.MAX_QUERIES then
            seen[id] = true
            list[#list + 1] = id
        end
    end
    if #list == 0 then return 0 end
    queryRunning = true
    local function one(index)
        local id = list[index]
        if not id or queryCount >= Observed.MAX_QUERIES or index > #list then
            queryRunning = false
            return
        end
        local r = callFirst({ "C_Item.GetItemInfo", "GetItemInfo" }, id)
        queryCount = queryCount + 1
        local current = section()
        current.queries.requested = queryCount
        current.queries.results[#current.queries.results + 1] = {
            id = id, at = time(), name = r and orAbsent(plain(r[1])) or Observed.ABSENT,
        }
        if index < #list then
            C_Timer.After(Observed.QUERY_GAP, function() one(index + 1) end)
        else
            queryRunning = false
        end
    end
    C_Timer.After(Observed.QUERY_GAP, function() one(1) end)
    return #list
end

local function guarded(handler)
    return ns.Snapshot.whenEnabled("observed", function(...) pcall(handler, ...) end)
end

ns.Snapshot.addWindowSection("observed", nil, nil, { quiet = true })
ns.Events.on("PLAYER_LOGIN", function()
    pcall(probeApi)
    pcall(Observed.queryIds)
end)
ns.Events.on("CHAT_MSG_COMBAT_XP_GAIN", guarded(onXpMessage))
ns.Events.on("QUEST_TURNED_IN", guarded(onQuestTurnedIn))
ns.Events.on("PLAYER_TARGET_CHANGED", guarded(onTargetChanged))
ns.Events.on("CHAT_MSG_LOOT", guarded(onLootMessage))
ns.Events.on("LOOT_READY", guarded(onLootWindow))
ns.Events.on("LOOT_OPENED", guarded(onLootWindow))
