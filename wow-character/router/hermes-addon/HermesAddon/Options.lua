-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Options page in the game menu (Interface / AddOns). It lists the same
-- switches as the /notthott commands and calls the same setting functions
-- (Snapshot.setEnabled, MinimapButton.setEnabled, Panel.setCompact,
-- AuctionTooltip.setEnabled, Played.setTracking), so the page and the
-- commands cannot disagree. It never saves a dump and never does anything in
-- the game: a checkbox only changes a setting.
--
-- Drawn as a real page in the client's chrome: parchment ground, header
-- plate, a section heading over each group, a checkbox with one line of
-- description per row, a footer counting the enabled sections and a Reset to
-- defaults button. The rows sit in a UIPanelScrollFrameTemplate child, so the
-- page scrolls instead of growing. Both the modern API
-- (Settings.RegisterCanvasLayoutCategory) and the old one
-- (InterfaceOptions_AddCategory) are supported, and every call is guarded: a
-- client with neither API, or without the scroll template, still has a page
-- or simply no page, and /notthott works.

local _, ns = ...
local Snapshot, chat, Theme = ns.Snapshot, ns.chat, ns.Theme

local Options = {}
ns.Options = Options

local PAGE_NAME = "Notthott.bot"

-- Row grid: one checkbox line, one description line under it, then air.
local ROW_HEIGHT = 24
local DESC_HEIGHT = 12
local ROW_ADVANCE = ROW_HEIGHT + DESC_HEIGHT + Theme.pad
local HEADING_ADVANCE = 26
local CONTENT_WIDTH = 370

local panel          -- the frame registered in the options (nil: not registered)
local category       -- category object of the modern API
local attempted = false
local populated = false
local scroll         -- the scroll frame, once the page is drawn
local content        -- its child: every row lives here
local footer         -- "n of N sections"
local checkboxes = {} -- { box = frame, switch = switch }

local function sectionSwitch(name)
    return {
        label = name,
        desc = "Collect this section with every dump.",
        hint = "Unchecked: the " .. name .. " section is not collected and leaves the dump (/notthott off " .. name .. ").",
        section = true,
        default = true,
        get = function() return not Snapshot.isDisabled(name) end,
        set = function(enabled)
            Snapshot.setEnabled(name, enabled)
            ns.Panel.refresh()
        end,
    }
end

-- The switches of the page: the general ones, then one per section that can
-- be disabled. Data only (no frames), so the list is the same however the
-- page is drawn.
function Options.generalSwitches()
    return {
        {
            label = "Minimap button",
            desc = "Left click opens the panel; drag moves the button.",
            hint = "The minimap button; left click shows the panel (/notthott minimap). On by default.",
            default = true,
            get = ns.MinimapButton.isEnabled,
            set = function(enabled) ns.MinimapButton.setEnabled(enabled) end,
        },
        {
            label = "Compact panel",
            desc = "One line: dump age and the Save button.",
            hint = "One-line panel: dump age and the Save button (/notthott compact). Off by default.",
            default = false,
            get = ns.Panel.isCompact,
            set = function(enabled) ns.Panel.setCompact(enabled) end,
        },
        {
            label = "Auction house price in item tooltips",
            desc = "Show the last known price when you hover an item.",
            hint = "Shows the last known auction house price in item tooltips (/notthott ahtip). On by default.",
            default = true,
            get = ns.AuctionTooltip.isEnabled,
            set = function(enabled) ns.AuctionTooltip.setEnabled(enabled) end,
        },
        {
            label = "Save on loading screens",
            desc = "Flush the dump when a loading screen ends.",
            hint = "Flush the dump to disk when the loading screen finishes, without /reload (/notthott autosave). On by default.",
            default = true,
            get = ns.AutoSave.isEnabled,
            set = function(enabled) ns.AutoSave.setEnabled(enabled) end,
        },
        {
            label = "Request played time after login",
            desc = "Used by the progress statistics.",
            hint = "Used by the progress statistics (/notthott played). On by default.",
            default = true,
            get = ns.Played.isTracking,
            set = function(enabled) ns.Played.setTracking(enabled) end,
        },
    }
end

function Options.sectionSwitches()
    local switches = {}
    for _, name in ipairs(Snapshot.sectionNames()) do
        if Snapshot.canDisable(name) then switches[#switches + 1] = sectionSwitch(name) end
    end
    return switches
end

-- The chrome, in the client's own art: the parchment tile under the page and
-- the header plate on its top edge. No BackdropTemplate, no atlas call.
local function drawChrome(frame)
    local ground = frame:CreateTexture(nil, "BACKGROUND")
    ground:SetTexture(Theme.chrome.background)
    ground:SetPoint("TOPLEFT", frame, "TOPLEFT", Theme.inset, -Theme.inset)
    ground:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -Theme.inset, Theme.inset)

    local header = frame:CreateTexture(nil, "ARTWORK")
    header:SetTexture(Theme.chrome.header)
    header:SetSize(Theme.chrome.headerSize[1], Theme.chrome.headerSize[2])
    header:SetPoint("TOP", frame, "TOP", 0, 12)

    local title = frame:CreateFontString(nil, "OVERLAY", Theme.font.title)
    title:SetPoint("TOP", header, "TOP", 0, -14)
    title:SetText(PAGE_NAME)
end

-- The scroll child, or a plain frame when the client has no scroll template.
-- Either way it is the one child the page has.
local function createScroll(frame)
    local ok, created = pcall(CreateFrame, "ScrollFrame", "NotthottOptionsScroll", frame, "UIPanelScrollFrameTemplate")
    if not ok or not created then
        created = CreateFrame("Frame", "NotthottOptionsScroll", frame)
        created.scrollable = false
    else
        created.scrollable = true
    end
    created:SetPoint("TOPLEFT", frame, "TOPLEFT", Theme.inset, -50)
    created:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -Theme.inset, 40)
    if created.scrollable then
        -- The template's own bar is named after the frame; a client that
        -- names it differently simply has no wheel handler below.
        created:EnableMouseWheel(true)
        created:SetScript("OnMouseWheel", function(self, delta)
            local bar = _G[self:GetName() .. "ScrollBar"]
            if bar and bar.SetValue then
                bar:SetValue((bar:GetValue() or 0) - (delta or 0) * ROW_ADVANCE)
            end
        end)
    end
    return created
end

-- One layout cursor per page: rows ask it for the next slot instead of
-- counting pixels by hand. `add` returns the y the row starts on.
local function newCursor()
    return { y = -Theme.pad, x = 8, advance = ROW_ADVANCE }
end

local function addHeading(cursor, text)
    local heading = content:CreateFontString(nil, "ARTWORK", Theme.font.label)
    heading:SetPoint("TOPLEFT", content, "TOPLEFT", cursor.x, cursor.y)
    heading:SetTextColor(1, 0.82, 0)
    heading:SetText(text)
    cursor.y = cursor.y - HEADING_ADVANCE
end

local function addSwitch(cursor, switch)
    local box = CreateFrame("CheckButton", nil, content, "UICheckButtonTemplate")
    box:SetSize(ROW_HEIGHT, ROW_HEIGHT)
    box:SetPoint("TOPLEFT", content, "TOPLEFT", cursor.x, cursor.y)

    local label = content:CreateFontString(nil, "ARTWORK", Theme.font.body)
    label:SetPoint("LEFT", box, "RIGHT", Theme.pad, 2)
    label:SetText(switch.label)

    local desc = content:CreateFontString(nil, "ARTWORK", Theme.font.muted)
    desc:SetPoint("TOPLEFT", content, "TOPLEFT", cursor.x + ROW_HEIGHT + Theme.pad, cursor.y - DESC_HEIGHT)
    desc:SetWidth(CONTENT_WIDTH - ROW_HEIGHT - Theme.pad)
    desc:SetJustifyH("LEFT")
    desc:SetText(switch.desc)

    box:SetScript("OnClick", function(self)
        pcall(switch.set, self:GetChecked() and true or false)
        Options.refreshFooter()
    end)
    box:SetScript("OnEnter", function(self)
        if not GameTooltip then return end
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText(switch.hint, 1, 1, 1, 1, true)
        GameTooltip:Show()
    end)
    box:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
    checkboxes[#checkboxes + 1] = { box = box, switch = switch }
    cursor.y = cursor.y - cursor.advance
end

-- Draws the page (once, when it is first shown).
local function populate(frame)
    frame:SetSize(Theme.size.options[1], Theme.size.options[2])
    drawChrome(frame)

    scroll = createScroll(frame)
    content = CreateFrame("Frame", nil, scroll)
    content:SetWidth(CONTENT_WIDTH)
    if scroll.SetScrollChild then
        scroll:SetScrollChild(content)
    else
        -- No scroll template: still draw the rows, anchored at the page's top.
        content:SetPoint("TOPLEFT", scroll, "TOPLEFT", 0, 0)
    end

    local cursor = newCursor()
    addHeading(cursor, "General")
    for _, switch in ipairs(Options.generalSwitches()) do addSwitch(cursor, switch) end

    cursor.y = cursor.y - Theme.gap
    addHeading(cursor, "Sections in the dump")
    for _, switch in ipairs(Options.sectionSwitches()) do addSwitch(cursor, switch) end
    content:SetHeight(-cursor.y + Theme.inset)

    if scroll.UpdateScrollChildRect then pcall(scroll.UpdateScrollChildRect, scroll) end

    footer = frame:CreateFontString(nil, "OVERLAY", Theme.font.label)
    footer:SetPoint("BOTTOMLEFT", frame, "BOTTOMLEFT", Theme.inset + Theme.pad, 14)

    local reset = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    reset:SetSize(130, Theme.button[2])
    reset:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -Theme.inset, 12)
    reset:SetText("Reset to defaults")
    reset:SetScript("OnClick", function()
        for _, entry in ipairs(checkboxes) do
            local on = entry.switch.default ~= false
            pcall(entry.switch.set, on)
            entry.box:SetChecked(on)
        end
        Options.refreshFooter()
        ns.Panel.refresh()
    end)
end

-- "n of N sections": what the dump will carry, out of what it could.
function Options.refreshFooter()
    if not footer then return end
    local enabled, total = 0, 0
    for _, entry in ipairs(checkboxes) do
        local switch = entry.switch
        if switch.section then
            total = total + 1
            local ok, value = pcall(switch.get)
            if ok and value then enabled = enabled + 1 end
        end
    end
    footer:SetText(enabled .. " of " .. total .. " sections")
end

-- Sets every checkbox from the current settings (the player may have used
-- /notthott in the meantime).
local function refreshBoxes()
    for _, entry in ipairs(checkboxes) do
        local ok, value = pcall(entry.switch.get)
        if ok then entry.box:SetChecked(value and true or false) end
    end
    Options.refreshFooter()
end

local function onShow()
    if not populated then
        populated = true
        pcall(populate, panel)
    end
    pcall(refreshBoxes)
end

local function hasModernApi()
    return type(Settings) == "table" and type(Settings.RegisterCanvasLayoutCategory) == "function"
        and type(Settings.RegisterAddOnCategory) == "function"
end

local function hasLegacyApi()
    return type(InterfaceOptions_AddCategory) == "function"
end

local function createPanel()
    if not (hasModernApi() or hasLegacyApi()) or type(CreateFrame) ~= "function" then return nil end
    local frame = CreateFrame("Frame", "NotthottOptionsPanel", UIParent)
    frame.name = PAGE_NAME
    frame:SetScript("OnShow", onShow)
    if hasModernApi() then
        category = Settings.RegisterCanvasLayoutCategory(frame, PAGE_NAME)
        Settings.RegisterAddOnCategory(category)
    else
        InterfaceOptions_AddCategory(frame)
    end
    return frame
end

-- Creates and registers the page (once). Returns whether the page exists. Never raises an error.
function Options.register()
    if panel then return true end
    if attempted then return false end
    attempted = true
    local ok, frame = pcall(createPanel)
    if ok and frame then panel = frame end
    return panel ~= nil
end

local function openModern()
    local id = category.GetID and category:GetID() or category.ID
    Settings.OpenToCategory(id)
end

local function openLegacy()
    -- The first call of the old function only opens the menu in some clients, so it is called twice.
    InterfaceOptionsFrame_OpenToCategory(panel)
    InterfaceOptionsFrame_OpenToCategory(panel)
end

function Options.open()
    if not Options.register() then
        chat("This client has no options page for addons. The /notthott commands work: /notthott help")
        return false
    end
    local opener = (category and Settings and Settings.OpenToCategory) and openModern
        or (type(InterfaceOptionsFrame_OpenToCategory) == "function" and openLegacy) or nil
    if not opener or not pcall(opener) then
        chat("Could not open the options page. Open the game menu, Options, AddOns, Notthott.bot.")
        return false
    end
    return true
end
