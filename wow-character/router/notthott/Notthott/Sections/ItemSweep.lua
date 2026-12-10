-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Item sweep: resolve specific item IDs the client has not seen, and record what the server sends.
--
-- It only ever asks for IDs that were named. /notthott want <id> queues one; the sweep loads it
-- with Item:CreateFromItemID + ContinueOnItemLoad, the documented asynchronous path, and records
-- the result. No ranges, no enumeration, and a dump sends nothing unless the queue has IDs.
--
-- /notthott want <id> [<id> ...] - add IDs to the queue (idempotent)
-- /notthott sweep [limit] - resolve the queued IDs, resumable, about 2.5 a second
-- /notthott sweep status - queue, cursor, counts
-- /notthott sweep stop - stop at the next ID boundary
-- /notthott sweep clear - forget the queue and the records
--
-- Each lookup goes through the API's own load callback. A timeout, or a callback that never
-- fires, counts as one miss. With a named queue, five consecutive misses is a finding about those
-- IDs - the item does not exist or the server will not return it - not a sign that a range was off.

local _, ns = ...

local plain = ns.Compat.plain
local Items = ns.Items

local Sweep = {}
ns.ItemSweep = Sweep

local PER_ID_SECONDS = 0.4     -- pacing between lookups
local RESOLVE_SECONDS = 2.0    -- how long one ID may take before we call it unresolved
local MISS_LIMIT = 5           -- consecutive unresolved IDs before we stop and report
local DUMP_RECORDS = 2000      -- records carried in the dump; the rest stay in the saved variables
local DEFAULT_LIMIT = 200
local PER_DUMP_IDS = 15        -- how many IDs one dump is allowed to resolve

local pending, misses, budget = nil, 0, 0
local step                    -- forward declaration: advance calls it

local function store()
    if type(NotthottDB.itemSweep) ~= "table" then NotthottDB.itemSweep = {} end
    local s = NotthottDB.itemSweep
    if type(s.data) ~= "table" then s.data = {} end
    if type(s.queue) ~= "table" then s.queue = {} end
    return s
end

local function saved()
    local s = store()
    s.cursor = s.cursor or 0
    s.stored = s.stored or 0
    s.misses = s.misses or 0
    s.running = s.running or false
    return s
end

-- What a record holds: everything the scorer needs, minus the raw tooltip text.
local function record(item, id)
    return {
        id = id,
        name = item.name,
        ilvl = item.itemLevel,
        quality = item.quality,
        req = item.requiredLevel,
        equipLoc = item.equipLoc,
        classID = item.classID,
        subclassID = item.subclassID,
        statTokens = item.statTokens,
        dps = item.dps,
        via = "sweep",
        at = time(),
    }
end

local function publish(id, item)
    local s = store()
    s.data[id] = record(item, id)
    s.stored = s.stored + 1
    misses = 0
end

function Sweep.status()
    local s = saved()
    return {
        running = s.running and true or false,
        cursor = s.cursor,
        queued = #s.queue,
        stored = s.stored,
        misses = s.misses,
        limit = s.limit,
        next = s.queue[s.cursor + 1],
    }
end

-- The dump carries a bounded view so a long sweep never turns a dump into an unreadable blob;
-- the saved variables carry all of it.
function Sweep.summary()
    local s = saved()
    local ids = {}
    for id in pairs(s.data) do ids[#ids + 1] = id end
    table.sort(ids)
    local total, shown = #ids, math.min(#ids, DUMP_RECORDS)
    local records = {}
    for i = total - shown + 1, total do
        local r = s.data[ids[i]]
        if r then
            records[#records + 1] = {
                id = r.id, name = r.name, ilvl = r.ilvl, quality = r.quality, req = r.req,
                equipLoc = r.equipLoc, classID = r.classID, subclassID = r.subclassID,
                statTokens = r.statTokens, dps = r.dps, via = r.via,
            }
        end
    end
    return {
        stored = total,
        carriedInDump = shown,
        truncated = total > shown,
        queued = #s.queue,
        cursor = s.cursor,
        running = s.running and true or false,
        misses = s.misses,
        records = records,
    }
end

function Sweep.clear()
    local s = store()
    s.data, s.queue = {}, {}
    s.cursor, s.stored, s.misses, s.limit = 0, 0, 0, nil
    budget, misses, pending = 0, 0, nil
    s.running = false
end

-- Add named IDs. Nothing else ever adds to this queue.
function Sweep.want(...)
    local s = store()
    local added = 0
    for i = 1, select("#", ...) do
        local id = tonumber((select(i, ...)))
        if id and id > 0 and not s.data[id] then
            local known = false
            for _, queued in ipairs(s.queue) do
                if queued == id then known = true break end
            end
            if not known then
                s.queue[#s.queue + 1] = id
                added = added + 1
            end
        end
    end
    return added
end

local function finish(message)
    local s = store()
    s.running = false
    if message then chat(message) end
end

local function advance()
    local s = store()
    pending = nil
    s.cursor = s.cursor + 1
    if s.cursor >= #s.queue or (s.limit and s.stored >= s.limit) then
        return finish(("Sweep finished: %d item(s) resolved from %d queued."):format(s.stored, #s.queue))
    end
    if misses >= MISS_LIMIT then
        return finish(("Sweep stopped after %d IDs that would not resolve (next: %s). " ..
            "Named IDs that fail usually do not exist or the server will not return them.")
            :format(misses, tostring(s.queue[s.cursor + 1])))
    end
    C_Timer.After(PER_ID_SECONDS, step)
end

-- The documented path: ask for this one ID, call back when the client has it.
local function load(id, done)
    if Items.isDataCached(id) then
        local item = { id = id }
        pcall(Items.describe, item, "item:" .. id)
        return done(item.name ~= nil, item)
    end
    local mixin = Item:CreateFromItemID(id)
    if not mixin then return done(false, nil) end
    local fired = false
    local function settle(ok, resolved)
        if fired then return end
        fired = true
        done(ok and resolved ~= nil and resolved.name ~= nil, resolved)
    end
    local ok = pcall(function()
        mixin:ContinueOnItemLoad(function(resolved)
            settle(true, resolved or mixin)
        end)
    end)
    if not ok then return settle(false, nil) end
    C_Timer.After(RESOLVE_SECONDS, function() settle(false, nil) end)
end

function step()
    local s = store()
    if not s.running then return end
    local id = s.queue[s.cursor + 1]
    if not id then return finish("Sweep queue empty.") end
    if s.data[id] then
        s.cursor = s.cursor + 1
        return C_Timer.After(PER_ID_SECONDS, step)
    end
    if budget <= 0 then
        s.running = false
        chat(("Sweep paused after %d IDs this pass. The next dump resumes from %d."):format(PER_DUMP_IDS, s.cursor))
        return
    end
    budget = budget - 1
    pending = id
    load(id, function(ok, item)
        if pending ~= id then return end
        pending = nil
        if ok then publish(id, item) else misses = misses + 1 end
        advance()
    end)
end

-- A dump can pick up a named queue, but with an empty one it sends nothing, so the reload path
-- stays on without turning the addon into a scanner. Never at logout: that may be the last
-- capture, and a half-resolved ID would read as missing data.
function Sweep.maybeSeed(reason)
    if type(reason) == "string" and reason:find("logout") then return false end
    local s = store()
    if s.running then return false end
    if #s.queue == 0 then return false end
    if ns.Snapshot.isDisabled("ItemSweep") then return false end
    if not pcall(IsInWorld) or not IsInWorld() then return false end
    budget = PER_DUMP_IDS
    s.running = true
    step()
    return true
end

local function split(rest)
    local out = {}
    for token in tostring(rest or ""):gmatch("%S+") do out[#out + 1] = token end
    return out
end

function Sweep.command(rest)
    local t = split(rest)
    local first = plain(t[1] or ""):lower()
    if first == "" or first == "status" then
        local s = Sweep.status()
        chat(("Sweep %s: %d queued, cursor %d, %d recorded, %d missed, next %s"):format(
            s.running and "running" or "stopped", s.queued, s.cursor, s.stored, s.misses,
            tostring(s.next)))
        return
    elseif first == "stop" then
        return Sweep.stop()
    elseif first == "clear" then
        Sweep.clear()
        chat("Sweep queue and records cleared.")
        return
    elseif first == "want" then
        local added = 0
        for i = 2, #t do added = added + (Sweep.want(tonumber(t[i])) or 0) end
        chat(("Queued %d new ID(s), %d in queue."):format(added, #store().queue))
        return
    elseif first == "sweep" or first == "start" then
        local limit = tonumber(t[2])
        local s = store()
        s.limit = limit or DEFAULT_LIMIT
        if not s.running then
            s.running = true
            budget = math.max(PER_DUMP_IDS, s.limit)
            chat(("Sweep: %d queued, resolving from %d."):format(#s.queue, s.cursor + 1))
            C_Timer.After(0, step)
        end
        return
    end
    chat("Usage: /notthott want <id> [<id> ...] | /notthott sweep [limit] | status | stop | clear")
end

ns.Snapshot.addSection("ItemSweep", function() return Sweep.summary() end)
