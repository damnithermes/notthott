-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Loading screens are already a natural save point: the client is about to
-- replace most of the game state, so a dump taken here is worth keeping.
-- C_AddOns.SaveAddOns flushes it without a second loading screen from /reload.
-- The flush is deferred a couple of seconds: calling it from
-- PLAYER_ENTERING_WORLD, or 0.25 s later, is ignored while the client is
-- still finishing the zone load.

local _, ns = ...
local Events, Snapshot, Store = ns.Events, ns.Snapshot, ns.Store
local AutoSave = {}
ns.AutoSave = AutoSave

local function debug()
    local settings = Store.settings()
    if type(settings.autosaveDebug) ~= "table" then settings.autosaveDebug = {} end
    return settings.autosaveDebug
end

local function enabled()
    -- An unset setting means on; existing characters keep working after an update.
    return Store.settings().autosaveOnLoad ~= false
end

function AutoSave.isEnabled()
    return enabled()
end

function AutoSave.setEnabled(value)
    Store.settings().autosaveOnLoad = value and true or false
end

local function flush(save, d)
    -- x and nil or y always evaluates to y in Lua; use explicit branches so
    -- a successful call clears the error instead of recording tostring(nil).
    local dumpResult = { pcall(Snapshot.dump, "loadingScreen") }
    d.dumpOk = dumpResult[1] == true
    if d.dumpOk then
        d.dumpError = nil
    else
        d.dumpError = tostring(dumpResult[2])
    end
    local okFlush, flushErr = pcall(save)
    d.flushOk = okFlush and true or false
    if d.flushOk then
        d.flushError = nil
    else
        d.flushError = tostring(flushErr)
    end
    d.flushAt = time()
    d.flushes = (d.flushes or 0) + 1
end

-- A character with no block on disk (or whose only block was captured from an empty client) has nothing for
-- the logout guard to keep. A logout from a rested area is instant: no PLAYER_CAMPING, so the only save left
-- is PLAYER_LOGOUT, which arrives after the client emptied the character. Seed a real block at login; it
-- reaches the disk with the next SavedVariables write, which is that same logout.
local function seedBlock()
    local key = Store.characterKey()
    if type(key) ~= "string" then return end
    local saved = Store.openCharacters()[key]
    if type(saved) == "table" and type(saved.dumpedAt) == "number" and not ns.LogoutGuard.looksHollow(saved) then
        return
    end
    pcall(Snapshot.dump, "login")
end

local function onEnteringWorld(isInitialLogin, isReloadingUi)
    local d = debug()
    d.events = (d.events or 0) + 1
    d.lastEventAt = time()
    d.lastArgs = "login=" .. tostring(isInitialLogin) .. ", reload=" .. tostring(isReloadingUi)

    if isInitialLogin then
        seedBlock()
        -- The character data is usually ready here; when it is not, the seed refused to save and this retry is
        -- the last chance before the player can log out.
        local schedule = C_Timer and C_Timer.After
        if type(schedule) == "function" then pcall(schedule, 3, seedBlock) end
    end

    if isInitialLogin or isReloadingUi or not enabled() then return end

    -- Older clients have no such API; the dump still goes to SavedVariables in memory.
    local save = C_AddOns and C_AddOns.SaveAddOns
    d.api = type(C_AddOns) .. "/" .. type(save)
    if type(save) ~= "function" then return end

    local schedule = C_Timer and C_Timer.After
    if type(schedule) == "function" then
        d.deferred = true
        pcall(schedule, 2, function() flush(save, d) end)
    else
        d.deferred = false
        flush(save, d)
    end
end

Events.on("PLAYER_ENTERING_WORLD", onEnteringWorld)
