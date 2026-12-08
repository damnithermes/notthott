-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- The panel in game, drawn in the client's own dialog chrome: parchment tile,
-- the gold 9-slice border and the header plate, over one label/value status
-- block (characters captured, age of the last dump, dump size, sections
-- collected) with Save and Close on one baseline. Save does the same as
-- /notthott reload and works only on a player click: when a window has given
-- new data the panel only highlights Save, it never saves by itself.
-- Hovering the frame shows the last dump's section errors.

local _, ns = ...
local Compat = ns.Compat
local Store, Snapshot, chat, Theme = ns.Store, ns.Snapshot, ns.chat, ns.Theme

local Panel = {}
ns.Panel = Panel

local REFRESH_SECONDS = 5
local panel

-- A dump is a table, not a file we can stat from inside the client: this walks
-- it once per dump and counts the bytes its literal would take. Close enough
-- to tell 40 KB from 4 MB, which is the only question the panel asks.
local DUMP_WALK_DEPTH = 20

local function characterCount()
    local db = NotthottDB or HermesAddonDB
    local characters = db and db.characters
    if type(characters) ~= "table" then return 0 end
    local count = 0
    for _, dump in pairs(characters) do
        if type(dump) == "table" then count = count + 1 end
    end
    return count
end

local function dumpBytes(value, depth, total)
    depth, total = depth or 1, total or 0
    local kind = type(value)
    if kind == "table" then
        if depth > DUMP_WALK_DEPTH then return total end
        for key, item in pairs(value) do
            total = total + 8
            if type(key) == "string" then total = total + #key end
            total = dumpBytes(item, depth + 1, total)
        end
    elseif kind == "string" then
        total = total + #value
    elseif kind == "number" or kind == "boolean" then
        total = total + 8
    end
    return total
end

local function formatBytes(bytes)
    if bytes >= 1024 * 1024 then return string.format("%.1f MB", bytes / (1024 * 1024)) end
    if bytes >= 1024 then return string.format("%.0f KB", bytes / 1024) end
    return bytes .. " B"
end

local function formatAgeShort(seconds)
    local minutes = math.floor(seconds / 60)
    if minutes < 1 then return "just now" end
    if minutes < 60 then return minutes .. " min ago" end
    if minutes < 48 * 60 then return math.floor(minutes / 60) .. " h " .. (minutes % 60) .. " min ago" end
    return math.floor(minutes / 1440) .. " days ago"
end

-- Age colour: fresh up to an hour, warning up to two, then red (the data is stale).
local function ageColor(seconds)
    if seconds >= 7200 then return Theme.ALERT end
    if seconds >= 3600 then return Theme.WARN end
    return Theme.OK
end

-- Recomputed only when the dump changes, so the walk never runs on the timer.
local sizeCache = { at = nil, text = "none" }

local function dumpSizeText(snapshot)
    local at = type(snapshot) == "table" and snapshot.dumpedAt
    if type(at) ~= "number" then return "none" end
    if sizeCache.at ~= at then
        sizeCache.at = at
        sizeCache.text = formatBytes(dumpBytes(snapshot))
    end
    return sizeCache.text
end

local function sectionsText(snapshot)
    local collected, total = 0, 0
    for _, name in ipairs(Snapshot.sectionNames()) do
        if not Snapshot.isDisabled(name) then
            total = total + 1
            if type(snapshot) == "table" and snapshot[name] ~= nil then collected = collected + 1 end
        end
    end
    return collected .. " of " .. total
end

-- Hint shown when a window (trainer, bank, auctions...) has given data that is not on disk yet.
local function saveHint()
    if #Snapshot.pendingWindowSections() == 0 then return "" end
    return Theme.WARN .. "New window data: click Save|r"
end

-- The one status the panel and the minimap tooltip both read. Four
-- label/value pairs; `color` is a chat escape when the fact has a state.
function Panel.status()
    local snapshot = Store.savedCurrentCharacter()
    local seconds = type(snapshot) == "table" and type(snapshot.dumpedAt) == "number"
        and (time() - snapshot.dumpedAt) or nil
    local entries = {
        { label = "Characters", value = characterCount() .. " captured" },
        { label = "Last dump", value = seconds and formatAgeShort(seconds) or "none",
          color = seconds and ageColor(seconds) or Theme.ALERT },
        { label = "Dump size", value = dumpSizeText(snapshot) },
        { label = "Sections", value = sectionsText(snapshot) },
    }
    return entries, saveHint(), Snapshot.isUnsaved()
end

-- The same four facts on one line, for the minimap tooltip.
function Panel.statusLine()
    local entries, hint, unsaved = Panel.status()
    local line = entries[1].value .. ", dump " .. entries[2].value
        .. ", " .. entries[3].value .. ", " .. entries[4].value .. " sections"
    if unsaved then line = line .. " " .. Theme.WARN .. "(unsaved)|r" end
    if hint ~= "" then line = line .. " " .. Theme.WARN .. "new window data|r" end
    return line
end

local function setVisible(region, visible)
    if not region then return end
    if visible then region:Show() else region:Hide() end
end

-- Highlighting the button is only a sign for the player; only the player clicks it.
local function highlightSaveButton(on)
    local button = panel and panel.saveButton
    if not button then return end
    if on then button:LockHighlight() else button:UnlockHighlight() end
end

function Panel.refresh()
    if not panel then return end
    pcall(function()
        local entries, hint = Panel.status()
        if Store.settings().compact then
            local age = (entries[2].color or "") .. entries[2].value .. "|r"
            panel.ageText:SetText(age .. (hint ~= "" and " " .. Theme.WARN .. "*|r" or ""))
        else
            for index = 1, 4 do
                local entry = entries[index]
                panel.statRows[index].label:SetText(entry.label)
                panel.statRows[index].value:SetText(
                    entry.color and (entry.color .. entry.value .. "|r") or entry.value)
            end
            panel.hintText:SetText(hint)
        end
        highlightSaveButton(hint ~= "")
    end)
end

-- Panel tooltip: section errors from the last dump (read-only, changes nothing).
local function showErrorsTooltip(owner)
    if not GameTooltip then return end
    local snapshot = Store.savedCurrentCharacter()
    local errors = snapshot and type(snapshot.errors) == "table" and snapshot.errors or {}
    GameTooltip:SetOwner(owner, "ANCHOR_LEFT")
    if #errors == 0 then
        GameTooltip:SetText("Notthott.bot: no section errors")
    else
        GameTooltip:SetText("Notthott.bot: section errors (" .. #errors .. ")")
        for _, err in ipairs(errors) do GameTooltip:AddLine(tostring(err), 1, 0.4, 0.4, true) end
    end
    GameTooltip:Show()
end

local function hideTooltip()
    if GameTooltip then GameTooltip:Hide() end
end

function Panel.saveAndReload(reason)
    pcall(Snapshot.dump, reason)
    ReloadUI()
end

local function placeFrame(f)
    local p = Store.settings().panelPoint
    if type(p) == "table" and type(p[1]) == "string" then
        f:SetPoint(p[1], UIParent, p[2] or p[1], tonumber(p[3]) or 0, tonumber(p[4]) or 0)
    else
        f:SetPoint("TOPRIGHT", UIParent, "TOPRIGHT", -230, -220)
    end
end

-- The player can drag the panel with the mouse; the position is kept in settings.
local function makeDraggable(f)
    f:SetClampedToScreen(true)
    f:EnableMouse(true)
    f:SetMovable(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", function(self) self:StartMoving() end)
    f:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local point, _, relativePoint, x, y = self:GetPoint()
        if point then Store.settings().panelPoint = { point, relativePoint, x, y } end
    end)
end

-- The client's dialog chrome, drawn piece by piece on the frame itself, so a
-- client without BackdropTemplate is not a different path. The border's
-- corners sit 11 units outside the frame, as the client's own dialog does.
local function drawChrome(f)
    f.background = f:CreateTexture(nil, "BACKGROUND")
    f.background:SetTexture(Theme.chrome.background)
    f.background:SetPoint("TOPLEFT", f, "TOPLEFT", 12, -12)
    f.background:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", -12, 12)

    local piece = Theme.chrome.borderPiece
    local pieces = {}
    for index = 1, 8 do
        local texture = f:CreateTexture(nil, "BORDER")
        texture:SetTexture(Theme.chrome.border)
        texture:SetTexCoord(unpack(Theme.EdgeUV[Theme.EdgeOrder[index]]))
        pieces[index] = texture
    end
    pieces[1]:SetPoint("TOPLEFT", f, "TOPLEFT", -11, 11); pieces[1]:SetSize(piece, piece)
    pieces[2]:SetPoint("TOPRIGHT", f, "TOPRIGHT", 11, 11); pieces[2]:SetSize(piece, piece)
    pieces[3]:SetPoint("BOTTOMLEFT", f, "BOTTOMLEFT", -11, -11); pieces[3]:SetSize(piece, piece)
    pieces[4]:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", 11, -11); pieces[4]:SetSize(piece, piece)
    pieces[5]:SetPoint("TOPLEFT", pieces[1], "TOPRIGHT"); pieces[5]:SetPoint("BOTTOMRIGHT", pieces[2], "BOTTOMLEFT")
    pieces[6]:SetPoint("TOPLEFT", pieces[3], "TOPRIGHT"); pieces[6]:SetPoint("BOTTOMRIGHT", pieces[4], "BOTTOMLEFT")
    pieces[7]:SetPoint("TOPLEFT", pieces[1], "BOTTOMLEFT"); pieces[7]:SetPoint("BOTTOMRIGHT", pieces[3], "TOPRIGHT")
    pieces[8]:SetPoint("TOPLEFT", pieces[2], "BOTTOMLEFT"); pieces[8]:SetPoint("BOTTOMRIGHT", pieces[4], "TOPRIGHT")
    f.borderPieces = pieces

    f.header = f:CreateTexture(nil, "ARTWORK")
    f.header:SetTexture(Theme.chrome.header)
    f.header:SetSize(Theme.chrome.headerSize[1], Theme.chrome.headerSize[2])
    f.header:SetPoint("TOP", f, "TOP", 0, 12)

    f.titleText = f:CreateFontString(nil, "OVERLAY", Theme.font.title)
    f.titleText:SetPoint("TOP", f.header, "TOP", 0, -14)
    f.titleText:SetText("Notthott.bot")
end

-- Four label/value pairs: labels quiet on the left, values right-aligned.
local function addStatusBlock(f)
    f.statRows = {}
    -- 24 clears the 21 units the 9-slice band covers inside the frame.
    local left, right = 24, -24
    for index = 1, 4 do
        local y = -58 - (index - 1) * Theme.row
        local label = f:CreateFontString(nil, "ARTWORK", Theme.font.muted)
        label:SetPoint("TOPLEFT", f, "TOPLEFT", left, y)
        local value = f:CreateFontString(nil, "ARTWORK", Theme.font.value)
        value:SetPoint("TOPRIGHT", f, "TOPRIGHT", right, y)
        value:SetJustifyH("RIGHT")
        f.statRows[index] = { label = label, value = value }
    end
    f.hintText = f:CreateFontString(nil, "ARTWORK", Theme.font.body)
    f.hintText:SetPoint("TOPLEFT", f, "TOPLEFT", left, -126)
    f.hintText:SetJustifyH("LEFT")
end

local function tooltipOnButton(button, text)
    button:SetScript("OnEnter", function(self)
        if not GameTooltip then return end
        GameTooltip:SetOwner(self, "ANCHOR_TOP")
        GameTooltip:SetText(text, 1, 1, 1, 1, true)
        GameTooltip:Show()
    end)
    button:SetScript("OnLeave", hideTooltip)
end

-- Save and Close: one size, one baseline, right-aligned.
local function addButtons(f)
    local close = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    close:SetSize(Theme.button[1], Theme.button[2])
    close:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", -24, 24)
    close:SetText("Close")
    close:SetScript("OnClick", function()
        f:Hide()
        Store.settings().panelHidden = true
        chat("Panel hidden. /notthott panel shows it again.")
    end)
    f.closeButton = close

    local save = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    save:SetSize(Theme.button[1], Theme.button[2])
    save:SetPoint("RIGHT", close, "LEFT", -Theme.gap, 0)
    save:SetText("Save")
    save:SetScript("OnClick", function() Panel.saveAndReload("panel") end)
    tooltipOnButton(save, "Dump character state and /reload\n(same as /notthott reload)")
    f.saveButton = save
end

-- Normal (header, four rows, two buttons) or compact (one line and Save).
local function applyLayout(f)
    local compact = Store.settings().compact and true or false
    for _, region in ipairs({ f.header, f.titleText, f.hintText, f.closeButton }) do
        setVisible(region, not compact)
    end
    for _, row in ipairs(f.statRows) do
        setVisible(row.label, not compact)
        setVisible(row.value, not compact)
    end
    for _, piece in ipairs(f.borderPieces) do setVisible(piece, not compact) end

    f.background:ClearAllPoints()
    f.saveButton:ClearAllPoints()
    f.ageText:ClearAllPoints()
    if compact then
        f:SetSize(Theme.size.compact[1], Theme.size.compact[2])
        f.background:SetPoint("TOPLEFT", f, "TOPLEFT", Theme.pad, -Theme.pad)
        f.background:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", -Theme.pad, Theme.pad)
        f.ageText:SetPoint("LEFT", f, "LEFT", Theme.gap, 0)
        f.saveButton:SetPoint("RIGHT", f, "RIGHT", -Theme.pad, 0)
        setVisible(f.ageText, true)
    else
        f:SetSize(Theme.size.panel[1], Theme.size.panel[2])
        f.background:SetPoint("TOPLEFT", f, "TOPLEFT", Theme.inset, -Theme.inset)
        f.background:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", -Theme.inset, Theme.inset)
        f.saveButton:SetPoint("RIGHT", f.closeButton, "LEFT", -Theme.gap, 0)
        setVisible(f.ageText, false)
    end
end

function Panel.isCompact()
    return Store.settings().compact and true or false
end

-- /notthott compact on|off: remembers the choice and switches the panel (if it already exists).
function Panel.setCompact(enabled)
    Store.settings().compact = Compat.pick(enabled, true, nil)
    if panel then
        pcall(applyLayout, panel)
        Panel.refresh()
    end
end

-- Refreshes the text every few seconds; only reads the time and the saved dump.
local function refreshPeriodically(f)
    local elapsed = 0
    f:SetScript("OnUpdate", function(_, delta)
        elapsed = elapsed + (delta or 0)
        if elapsed >= REFRESH_SECONDS then
            elapsed = 0
            Panel.refresh()
        end
    end)
    f:SetScript("OnShow", Panel.refresh)
end

local function addErrorsTooltip(f)
    f:SetScript("OnEnter", showErrorsTooltip)
    f:SetScript("OnLeave", hideTooltip)
end

-- Creates the panel (once); returns the frame, or nil when the client lacks CreateFrame/UIParent.
function Panel.create()
    if panel then return panel end
    if not (CreateFrame and UIParent) then return nil end
    local f = CreateFrame("Frame", "NotthottPanel", UIParent)
    f:SetSize(Theme.size.panel[1], Theme.size.panel[2])
    placeFrame(f)
    f:SetFrameStrata("MEDIUM")
    makeDraggable(f)
    drawChrome(f)
    addStatusBlock(f)
    f.ageText = f:CreateFontString(nil, "ARTWORK", Theme.font.value)
    f.ageText:SetJustifyH("LEFT")
    addButtons(f)
    applyLayout(f)
    addErrorsTooltip(f)
    refreshPeriodically(f)
    panel = f
    Panel.refresh()
    return f
end

-- New window data refreshes the panel immediately, without waiting for the timer.
Snapshot.onWindowCaptured(Panel.refresh)

function Panel.toggle()
    local ok, f = pcall(Panel.create)
    if not ok or not f then
        chat("Could not create the panel: " .. tostring(f))
        return
    end
    local settings = Store.settings()
    if settings.panelHidden then
        settings.panelHidden = nil
        f:Show()
        chat("Panel visible. You can drag it with the mouse.")
    else
        settings.panelHidden = true
        f:Hide()
        chat("Panel hidden. /notthott panel shows it again.")
    end
end
