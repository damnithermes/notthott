-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.
-- Local patch: frame-free auction refresh (no auction window needed).

local _, ns = ...
local plain, callFirst, firstValue = ns.Compat.plain, ns.Compat.callFirst, ns.Compat.firstValue
local Items = ns.Items
local SOLD = 1 -- Enum.AuctionStatus.Sold

local function ensureSection()
    local current = ns.Snapshot.current()
    if type(current.auctions) ~= "table" then current.auctions = {} end
    return current.auctions
end

local function itemName(info)
    local link = plain(info and info.itemLink)
    return (link and Items.nameFromLink and Items.nameFromLink(link)) or nil
end

local function ownedAuctions()
    local rows = firstValue({ "C_AuctionHouse.GetOwnedAuctions" })
    if type(rows) ~= "table" then return nil end
    local owned = {}
    for _, info in pairs(rows) do
        if type(info) == "table" then
            local key = type(info.itemKey) == "table" and info.itemKey or {}
            owned[#owned + 1] = {
                name = itemName(info), id = plain(key.itemID),
                count = plain(info.quantity), buyout = plain(info.buyoutAmount), bid = plain(info.bidAmount),
                sold = (plain(info.status) == SOLD) or nil,
                timeLeftSeconds = plain(info.timeLeftSeconds), auctionID = plain(info.auctionID),
            }
        end
    end
    return owned
end

local function bids()
    local rows = firstValue({ "C_AuctionHouse.GetBids" })
    if type(rows) ~= "table" then
        local count = firstValue({ "C_AuctionHouse.GetNumBids" })
        if type(count) ~= "number" then return nil end
        rows = {}
        for index = 1, count do
            local result = callFirst({ "C_AuctionHouse.GetBidInfo" }, index)
            rows[#rows + 1] = result and result[1]
        end
    end
    local out = {}
    for _, info in pairs(rows) do
        if type(info) == "table" then
            local key = type(info.itemKey) == "table" and info.itemKey or {}
            out[#out + 1] = {
                name = itemName(info), id = plain(key.itemID),
                minBid = plain(info.minBid), bid = plain(info.bidAmount), buyout = plain(info.buyoutAmount),
                auctionID = plain(info.auctionID),
            }
        end
    end
    return out
end

-- Keep prices, visits and npc from window captures; only refresh owned auctions and bids.
ns.Snapshot.refreshOnDump("auctions", function(previous)
    local section = type(previous) == "table" and previous or ensureSection()
    local changed = false
    local owned = ownedAuctions()
    if owned then section.owned, section.ownedAt, changed = owned, time(), true end
    local active = bids()
    if active then section.bids, section.bidsAt, changed = active, time(), true end
    if changed then ns.Snapshot.windowCaptured("auctions") end
    return changed and section or previous
end)
