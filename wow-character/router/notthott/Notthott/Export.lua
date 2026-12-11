-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Lean export (schema 3): character state only.
--
-- The full dump re-emits static data on every logout — item tooltips, talent
-- node text, spell icons, the activity list — and those strings are rendered
-- with the character's own spell power, transmog and appearance state, so they
-- are views rather than facts. This export keeps the facts: ids, ranks, counts,
-- coordinates. Reference data is joined back from the importer's tables.
--
-- It is written next to the full dump (`NotthottDB.export`) and is additive:
-- nothing reads it yet, so a fault here cannot break a dump.

local addonName, ns = ...
local standalone = type(ns) ~= "table"
if standalone then ns = {} end

local Export = {}
ns.Export = Export
if standalone then _G.HermesExport = Export end

Export.SCHEMA = 3

-- ---------------------------------------------------------------- quest codec
-- Sorted ids, first absolute then deltas, varint, base64. Mirrors
-- wowlab/codec.py; a mismatch is caught by the importer's round-trip check.

local B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

local function base64(bytes)
    local out, n, i = {}, #bytes, 1
    while i <= n do
        local a = bytes:byte(i)
        local b = bytes:byte(i + 1)
        local c = bytes:byte(i + 2)
        local v = a * 65536 + (b or 0) * 256 + (c or 0)
        local c1 = math.floor(v / 262144) % 64
        local c2 = math.floor(v / 4096) % 64
        local c3 = math.floor(v / 64) % 64
        local c4 = v % 64
        out[#out + 1] = B64:sub(c1 + 1, c1 + 1)
        out[#out + 1] = B64:sub(c2 + 1, c2 + 1)
        out[#out + 1] = (i + 1 <= n) and B64:sub(c3 + 1, c3 + 1) or "="
        out[#out + 1] = (i + 2 <= n) and B64:sub(c4 + 1, c4 + 1) or "="
        i = i + 3
    end
    return table.concat(out)
end

local function varint(value, out)
    repeat
        local chunk = value % 128
        value = math.floor(value / 128)
        out[#out + 1] = string.char(value > 0 and chunk + 128 or chunk)
    until value <= 0
end

function Export.encodeIds(ids)
    local sorted = {}
    for _, id in ipairs(ids or {}) do
        if type(id) == "number" and id == math.floor(id) and id > 0 then
            sorted[#sorted + 1] = id
        end
    end
    table.sort(sorted)
    local bytes, prev = {}, nil
    for _, id in ipairs(sorted) do
        if id ~= prev then
            if prev == nil then varint(id, bytes) else varint(id - prev, bytes) end
            prev = id
        end
    end
    if #bytes == 0 then return "" end
    return base64(table.concat(bytes))
end

-- ---------------------------------------------------------------- projection

local function rows(value)
    if type(value) ~= "table" then return {} end
    return value
end

-- Keyed tables, never positional arrays: a nil field would truncate the list on
-- the reading side and silently drop the rest of the row.
local function questsOpen(snapshot)
    local out = {}
    for _, quest in ipairs(rows(snapshot.quests)) do
        if type(quest) == "table" and type(quest.id) == "number" then
            local objectives = {}
            for _, objective in ipairs(rows(quest.objectives)) do
                if type(objective) == "table" then
                    objectives[#objectives + 1] = {
                        have = objective.have, need = objective.need,
                        done = objective.done and true or false,
                    }
                end
            end
            out[#out + 1] = { id = quest.id, complete = quest.complete and true or false,
                              objectives = objectives }
        end
    end
    return out
end

local function equipment(snapshot)
    local out = {}
    for _, item in ipairs(rows(snapshot.equipment)) do
        if type(item) == "table" and type(item.id) == "number" and type(item.slot) == "string" then
            -- Transmog is the one fact hiding inside the tooltip text; lift it out.
            local transmog = nil
            for index, line in ipairs(rows(item.tooltip)) do
                if line == "Transmogrified to:" then transmog = item.tooltip[index + 1] end
            end
            out[#out + 1] = { slot = item.slot, id = item.id, durability = item.durability,
                              maxDurability = item.durabilityMax, transmog = transmog }
        end
    end
    return out
end

local function bags(snapshot)
    local out = {}
    for _, bag in ipairs(rows(snapshot.bags)) do
        if type(bag) == "table" then
            local items = {}
            for _, item in ipairs(rows(bag.items)) do
                if type(item) == "table" and type(item.id) == "number" and type(item.slot) == "number" then
                    items[#items + 1] = { slot = item.slot, id = item.id,
                                          count = item.count or 1 }
                end
            end
            if #items > 0 then out[#out + 1] = { index = bag.index, items = items } end
        end
    end
    return out
end

local function talents(snapshot)
    local talent = snapshot.talents or {}
    local trees = {}
    for _, tree in ipairs(rows(talent.trees)) do
        if type(tree) == "table" then trees[#trees + 1] = { name = tree.name, points = tree.points } end
    end
    local nodes = {}
    for _, node in ipairs(rows(talent.nodes)) do
        if type(node) == "table" and type(node.spellID) == "number" then
            nodes[#nodes + 1] = { spell = node.spellID, rank = node.rank }
        end
    end
    return { spent = talent.spent, unspent = talent.unspent, trees = trees, nodes = nodes }
end

local function legacy(snapshot)
    local out = {}
    for _, config in ipairs(rows((snapshot.legacy or {}).configs)) do
        if type(config) == "table" then
            for _, node in ipairs(rows(config.nodes)) do
                if type(node) == "table" and type(node.nodeID) == "number" then
                    out[#out + 1] = { node = node.nodeID, rank = node.rank }
                end
            end
        end
    end
    return out
end

local function spells(snapshot)
    local seen, out = {}, {}
    for _, spell in ipairs(rows(snapshot.spells)) do
        if type(spell) == "table" and type(spell.id) == "number" and not seen[spell.id] then
            seen[spell.id] = true
            out[#out + 1] = spell.id
        end
    end
    table.sort(out)
    return out
end

local function reputation(snapshot)
    local out = {}
    for _, rep in ipairs(rows(snapshot.reputation)) do
        if type(rep) == "table" and type(rep.name) == "string" then
            out[#out + 1] = { name = rep.name, standing = rep.standing, value = rep.value }
        end
    end
    return out
end

local function professions(snapshot)
    local out = {}
    for _, prof in ipairs(rows(snapshot.professions)) do
        if type(prof) == "table" and type(prof.skillID) == "number" then
            out[#out + 1] = { id = prof.skillID, rank = prof.rank, maxRank = prof.maxRank }
        end
    end
    return out
end

local function guildInfo(snapshot)
    local guild = snapshot.guild or {}
    if not guild.inGuild then return nil end
    local members = {}
    for _, member in ipairs(rows(guild.members)) do
        if type(member) == "table" and type(member.name) == "string" then
            members[#members + 1] = { name = member.name, level = member.level,
                                      class = member.class, rank = member.rankIndex,
                                      online = member.online and true or false }
        end
    end
    return { name = guild.name, rank = guild.rank, rankIndex = guild.rankIndex,
             total = guild.total, online = guild.online, members = members }
end

local function actionBars(snapshot)
    local out = {}
    for _, button in ipairs(rows(snapshot.actionBars)) do
        if type(button) == "table" and type(button.slot) == "number" then
            out[#out + 1] = { bar = button.bar, slot = button.slot, kind = button.kind,
                              id = button.id, name = button.name, key = button.key }
        end
    end
    return out
end

local function auras(snapshot)
    local out = {}
    for _, aura in ipairs(rows(snapshot.auras)) do
        if type(aura) == "table" and type(aura.id) == "number" then
            out[#out + 1] = { id = aura.id, name = aura.name, stacks = aura.stacks,
                              expiresAt = aura.expiresAt, harmful = aura.harmful }
        end
    end
    return out
end

local function cooldowns(snapshot)
    local out = {}
    for _, cd in ipairs(rows(snapshot.cooldowns)) do
        if type(cd) == "table" and type(cd.id) == "number" then
            out[#out + 1] = { kind = cd.kind, id = cd.id, name = cd.name,
                              readyAt = cd.readyAt, remaining = cd.remainingSeconds }
        end
    end
    return out
end

local function currencies(snapshot)
    local out = {}
    for _, cur in ipairs(rows(snapshot.currencies)) do
        if type(cur) == "table" and type(cur.id) == "number" then
            out[#out + 1] = { id = cur.id, name = cur.name, quantity = cur.quantity, group = cur.group }
        end
    end
    return out
end

local function macros(snapshot)
    local out = {}
    for _, macro in ipairs(rows(snapshot.macros)) do
        if type(macro) == "table" and type(macro.name) == "string" then
            out[#out + 1] = { scope = macro.scope, name = macro.name, body = macro.body }
        end
    end
    return out
end

local function friends(snapshot)
    local block = snapshot.friends
    if type(block) ~= "table" then return nil end
    local list = {}
    for _, friend in ipairs(rows(block.friends)) do
        if type(friend) == "table" and type(friend.name) == "string" then
            list[#list + 1] = { name = friend.name, level = friend.level, class = friend.class,
                                zone = friend.zone, online = friend.online and true or false }
        end
    end
    return { total = block.total, online = block.online, capturedAt = block.capturedAt, friends = list }
end

local function loot(snapshot)
    local block = snapshot.loot
    if type(block) ~= "table" then return nil end
    local items = {}
    for _, item in ipairs(rows(block.items)) do
        if type(item) == "table" and type(item.id) == "number" then
            items[#items + 1] = { id = item.id, count = item.count, name = item.name }
        end
    end
    return { items = items, messagesSeen = block.messagesSeen, messagesParsed = block.messagesParsed,
             messagesSecret = block.messagesSecret, since = block.since }
end

function Export.fromSnapshot(snapshot)
    if type(snapshot) ~= "table" then return nil end
    local ch = snapshot.character or {}
    return {
        schema = Export.SCHEMA,
        addonVersion = snapshot.addonVersion,
        clientBuild = ch.clientBuild,
        capturedAt = snapshot.dumpedAt,
        character = {
            name = ch.name, nameFull = ch.nameFull, level = ch.level, class = ch.class,
            classToken = ch.classToken, race = ch.race, raceToken = ch.raceToken,
            faction = ch.faction, zone = ch.zone, subZone = ch.subZone, mapID = ch.mapID,
            x = ch.x, y = ch.y, bindLocation = ch.bindLocation,
            moneyCopper = ch.moneyCopper, xp = ch.xp, xpMax = ch.xpMax,
            restedXp = ch.restedXp, maxQuests = ch.maxQuests,
        },
        questsCompleted = Export.encodeIds(snapshot.completedQuests),
        questsOpen = questsOpen(snapshot),
        equipment = equipment(snapshot),
        bags = bags(snapshot),
        talents = talents(snapshot),
        legacy = legacy(snapshot),
        spells = spells(snapshot),
        reputation = reputation(snapshot),
        professions = professions(snapshot),
        stats = snapshot.stats,
        pvp = snapshot.pvp,
        played = snapshot.played,
        guild = guildInfo(snapshot),
        actionBars = actionBars(snapshot),
        auras = auras(snapshot),
        cooldowns = cooldowns(snapshot),
        currencies = currencies(snapshot),
        macros = macros(snapshot),
        friends = friends(snapshot),
        loot = loot(snapshot),
        xpGains = snapshot.xpGains,
        observed = snapshot.observed,
        pet = snapshot.pet,
        equipmentSets = snapshot.equipmentSets,
        -- auctions is deliberately absent: auction-house captures belong to the
        -- market engine, and one character's bids were 441 KB of a 558 KB export.
        eventLog = snapshot.eventLog and snapshot.eventLog.entries or nil,
    }
end

-- Harness entry point (lua_export_check.py): same projection as remember(), but
-- nested under `characters` so the production parser can read the output as a dump.
function Export.build(characters)
    local out = { schema = Export.SCHEMA, characters = {} }
    for key, snapshot in pairs(characters or {}) do
        if type(key) == "string" and type(snapshot) == "table" then
            out.characters[key] = Export.fromSnapshot(snapshot)
        end
    end
    return out
end

-- Called from Snapshot.dump once the full dump is stored, so both shapes always
-- describe the same capture.
function Export.remember(key, snapshot)
    if type(NotthottDB) ~= "table" or type(key) ~= "string" then return end
    local lean = Export.fromSnapshot(snapshot)
    if lean == nil then return end
    if type(NotthottDB.export) ~= "table" then NotthottDB.export = {} end
    NotthottDB.export[key] = lean
    NotthottDB.export.schema = Export.SCHEMA
end

-- ---------------------------------------------------------------- Lua writer
-- Only used by the offline harness (lua_export_check.py); the client never
-- calls it. Emits a deterministic literal so two runs can be diffed.

local function quote(value)
    return string.format("%q", value):gsub("\\\n", "\\n")
end

local function serialize(value, indent)
    local pad = string.rep("  ", indent)
    local kind = type(value)
    if kind == "table" then
        local keys, sparse = {}, false
        for key in pairs(value) do
            keys[#keys + 1] = key
            if type(key) ~= "number" then sparse = true end
        end
        table.sort(keys, function(a, b)
            if type(a) == type(b) then return a < b end
            return type(a) == "number"
        end)
        local parts = {}
        for _, key in ipairs(keys) do
            local entry
            if type(key) == "number" then
                entry = serialize(value[key], indent + 1)
            else
                entry = "[" .. quote(tostring(key)) .. "] = " .. serialize(value[key], indent + 1)
            end
            parts[#parts + 1] = pad .. "  " .. entry
        end
        if #parts == 0 then return "{}" end
        return "{\n" .. table.concat(parts, ",\n") .. "\n" .. pad .. "}"
    elseif kind == "string" then
        return quote(value)
    elseif kind == "number" then
        return tostring(value)
    elseif kind == "boolean" then
        return tostring(value)
    end
    return "nil"
end

function Export.toLua(value)
    return serialize(value, 0)
end
