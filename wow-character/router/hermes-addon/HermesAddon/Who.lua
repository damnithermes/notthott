-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- The character's full name, for clients whose characters carry a surname.
--
-- Every self name accessor on Forever 1.60.1 (build 71139) returns the surname
-- as its *second* return value: UnitName, UnitFullName, UnitNameUnmodified and
-- UnitNameFromGUID all answer ("Elan", "Sleazebagano"), and
-- GetPlayerInfoByGUID returns "Elan Sleazebagano" in its name field. The API
-- reference documents the pair as `unitName, unitServer`, which is what sent
-- earlier builds hunting for a separate surname getter and then settling for
-- the who list. The dump's `who.nameProbe` is the evidence, not the reference.
--
-- So the surname is read straight off the unit, and the who list stays as a
-- second opinion when it happens to arrive. Nothing is invented: text that is
-- not our given name followed by more is ignored, and the dump keeps the given
-- name, which the sync script then flags as an incomplete name.


local _, ns = ...

local plain = ns.Compat.plain

-- Lua 5.1 exposes unpack; later versions move it to table.unpack.
local unpackValues = unpack or table.unpack

local Who = { full = nil, candidates = {}, queriedAt = nil, sent = 0, updates = 0 }
ns.Who = Who

local QUERY_INTERVAL_SECONDS = 300
local MAX_WHO_RESULTS = 50
local MAX_CANDIDATES = 10

local function givenName()
    local ok, name = pcall(UnitName, "player")
    if not ok then return nil end
    return plain(name)
end

local function surnameDisplayed()
    if not (C_PlayerInfo and type(C_PlayerInfo.ShouldDisplaySurname) == "function") then return nil end
    local ok, display = pcall(C_PlayerInfo.ShouldDisplaySurname)
    if not ok then return nil end
    return plain(display)
end

local function normalizeName(text)
    if type(text) ~= "string" then return nil end
    text = text:gsub("[^%w' ]+", " "):gsub("%s+", " "):gsub("^ ", ""):gsub(" $", "")
    if text == "" then return nil end
    return text
end

function Who.guid()
    local fn = ns.Compat.resolve("UnitGUID")
    if not fn then return nil end
    local ok, value = pcall(fn, "player")
    if not ok then return nil end
    return plain(value)
end

-- Two-value accessors on Forever: (`unit`) -> unitName, surname.
local SELF_NAME_PATHS = { "UnitName", "UnitFullName", "UnitNameUnmodified", "UnitNameFromGUID" }

local function fullFromPair(fn, argument)
    local ok, name, surname = pcall(fn, argument)
    if not ok then return nil end
    name = normalizeName(plain(name))
    surname = plain(surname)
    if not name then return nil end
    if type(surname) ~= "string" or surname == "" then return nil end
    return normalizeName(name .. " " .. surname)
end

-- The surname is the *second* return value of the name accessors. Every earlier
-- build took only the first one, which is exactly why it kept vanishing.
-- Returns the full name and the accessor that produced it.
function Who.selfFullName()
    local me = givenName()
    if not me then return nil end
    local guid = Who.guid()
    for _, path in ipairs(SELF_NAME_PATHS) do
        local fn = ns.Compat.resolve(path)
        if fn then
            local argument = path == "UnitNameFromGUID" and guid or "player"
            local text = argument and fullFromPair(fn, argument)
            if text and text:sub(1, #me + 1) == me .. " " then return text, path end
        end
    end
    local infoFn = ns.Compat.resolve("GetPlayerInfoByGUID")
    if infoFn and guid then
        -- className, classFile, raceName, raceFile, sex, name, realm, ...
        local ok, _, _, _, _, _, name = pcall(infoFn, guid)
        local text = ok and normalizeName(plain(name)) or nil
        if text and text:sub(1, #me + 1) == me .. " " then
            return text, "GetPlayerInfoByGUID"
        end
    end
    return nil
end

-- Kept for callers that only want the string.
function Who.rawFullName()
    return (Who.selfFullName())
end

-- Every documented way to read a name, called independently with its result
-- recorded. One dump then settles which one carries the surname, instead of the
-- question being re-guessed on each build.
local NAME_PATHS = { "UnitName", "UnitFullName", "UnitNameUnmodified", "UnitNameFromGUID", "GetPlayerInfoByGUID" }

local function callCandidate(path, args)
    local fn = ns.Compat.resolve(path)
    if not fn then return { present = false } end
    local results = { pcall(fn, unpackValues(args)) }
    if not results[1] then return { present = true, ok = false } end
    local values = {}
    for index = 2, #results do
        local value = plain(results[index])
        if value ~= nil then values[#values + 1] = value end
    end
    return { present = true, ok = true, values = values }
end

-- A string that survives the separator swap unchanged carried no surname
-- separator; C_NameUtil exists precisely because the separator is not a space.
local function separatorSwap(text)
    if type(text) ~= "string" or text == "" then return nil end
    if not (C_NameUtil and type(C_NameUtil.ReplaceSurnameSeparatorWithLinkSeparator) == "function") then return nil end
    local ok, out = pcall(C_NameUtil.ReplaceSurnameSeparatorWithLinkSeparator, text)
    if not ok then return nil end
    return plain(out)
end

function Who.nameProbe()
    local guid = Who.guid()
    local probe = { guid = guid, given = givenName(), surnameDisplayed = surnameDisplayed(), candidates = {} }
    local argsFor = {
        UnitName = { "player" },
        UnitFullName = { "player" },
        UnitNameUnmodified = { "player" },
        UnitNameFromGUID = guid and { guid } or nil,
        GetPlayerInfoByGUID = guid and { guid } or nil,
    }
    for _, path in ipairs(NAME_PATHS) do
        local args = argsFor[path]
        if args then
            probe.candidates[path] = callCandidate(path, args)
        else
            probe.candidates[path] = { present = false, note = "noGUID" }
        end
    end
    local selfFull, selfSource = Who.selfFullName()
    probe.selfFull = { text = selfFull, source = selfSource }
    probe.separatorSwapped = separatorSwap(selfFull or probe.given)
    return probe
end

-- WhoInfo.fullName is the documented field: "Given Surname" for Forever characters.
local function scanWhoList()
    Who.updates = Who.updates + 1
    if not (C_FriendList and C_FriendList.GetNumWhoResults and C_FriendList.GetWhoInfo) then return end
    local okCount, count = pcall(C_FriendList.GetNumWhoResults)
    if not okCount or type(plain(count)) ~= "number" then return end
    local me = givenName()
    if not me then return end

    Who.candidates = {}
    for index = 1, math.min(count, MAX_WHO_RESULTS) do
        local ok, info = pcall(C_FriendList.GetWhoInfo, index)
        if ok and type(info) == "table" then
            local fullName = plain(info.fullName)
            if type(fullName) == "string" and fullName ~= "" then
                local text = fullName:gsub("%s+", " "):gsub("^ ", ""):gsub(" $", "")
                if #Who.candidates < MAX_CANDIDATES then
                    Who.candidates[#Who.candidates + 1] = {
                        fullName = text,
                        level = plain(info.level),
                        class = plain(info.classStr),
                    }
                end
                -- Only our own entry counts: same first word and something after it.
                if text:match("^(%S+)") == me and #text > #me then
                    Who.full = text
                end
            end
        end
    end
end

-- One name query per session (and not more often than the interval): /who is a
-- server request, so it is never sent while the full name is already known or
-- when the client does not display surnames at all.
function Who.query(force)
    if Who.full then return end
    -- The surname comes off the unit now; /who is a server request, so it is
    -- only worth sending when the self accessors could not answer.
    if Who.selfFullName() then return end
    if surnameDisplayed() == false then return end
    if not (C_FriendList and C_FriendList.SendWho) then return end
    local me = givenName()
    if not me then return end
    local now = time()
    if not force and Who.queriedAt and (now - Who.queriedAt) < QUERY_INTERVAL_SECONDS then return end
    Who.queriedAt = now
    Who.sent = Who.sent + 1
    -- Keep the results out of the social window; the list itself is still filled.
    pcall(C_FriendList.SetWhoToUi, false)
    pcall(C_FriendList.SendWho, me)
end

function Who.fullName()
    return Who.full
end

-- What /mcp probe shows: whether a query went out and what the who list held.
function Who.diagnostics()
    return {
        full = Who.full,
        queriedAt = Who.queriedAt,
        queriesSent = Who.sent,
        whoUpdates = Who.updates,
        given = givenName(),
        surnameDisplayed = surnameDisplayed(),
        candidates = Who.candidates,
        nameProbe = Who.nameProbe(),
    }
end

ns.Events.on("WHO_LIST_UPDATE", scanWhoList)
ns.Events.on("PLAYER_ENTERING_WORLD", function()
    Who.query(false)
end)

-- The who result is saved as its own section so it lands on disk without waiting
-- for a logout, and so a dump that predates the surname keeps the evidence of
-- what the who list held. It is written even when the list came back empty:
-- "queriesSent: 0" says the query never went out, "whoUpdates: 0" says the client
-- never answered, and either one is what makes the next dump conclusive.
ns.Snapshot.addWindowSection("who", function()
    return Who.diagnostics()
end, { "WHO_LIST_UPDATE", "PLAYER_ENTERING_WORLD", "PLAYER_LOGOUT" }, { quiet = true })
