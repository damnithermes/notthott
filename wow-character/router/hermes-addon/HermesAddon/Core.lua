-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Notthott.bot Addon: dumps character state to SavedVariables.
--
-- The addon ONLY reads data through the official API and writes it to the file
-- WTF/Account/<account>/SavedVariables/HermesAddon.lua. It clicks nothing,
-- sends nothing and automates nothing. The game writes SavedVariables to disk on
-- /reload and on logout, so the data is as fresh as the last /reload.
--
-- The SavedVariables root keeps its fork-time name, HermesAddonDB, on purpose:
-- the importer and every capture already taken key on it. See README.md.
--
-- Commands (Commands.lua); /mcp, /wmcp and /hermes answer the same:
--   /notthott          dump state (saved on the next /reload or logout)
--   /notthott reload   dump state and /reload immediately
--   /notthott status   when the last dump was taken and whether there were errors
--   /notthott probe    like reload, but adds a list of client API functions (diagnostics)
--   /notthott panel    shows or hides the panel with the dump age and a "Save" button
--   /notthott note     note for the assistant in the dump (without text: removes the note)
--   /notthott quest    <id or name>: where a quest starts and ends (from the installed Questie database)
--   /notthott ahtip    on|off: auction house price in the item tooltip
--   /notthott minimap on|off: minimap button (left click shows the panel)
--   /notthott compact on|off: one-line panel
--   /notthott off|on   disables or enables a dump section
--
-- The panel and the "Save" button do exactly the same as /notthott reload and work
-- only when the player clicks. Autosave (on by default) dumps and flushes to
-- disk when a loading screen finishes; /notthott autosave off stops it.
--
-- File layout (load order in HermesAddon.toc, dependencies only point down the list):
--   Core, Compat, Maps, QuestDb, Items, QuestRewards, TalentGrid, TraitTree, Store, Events, Timing,
--   LogoutGuard, Snapshot, AutoSave, Periods, LegacyDiscovery - shared foundations
--   Sections/*                                    - one file per dump section;
--                                                   each registers itself in Snapshot
--   Panel, AuctionTooltip, WowMcp (lifecycle), Commands - player UI
--
-- The Forever client (Interface 16001) uses the new API (C_QuestLog, C_Container,
-- C_SpellBook, C_Traits). Each section also tries the older function names and
-- is wrapped in pcall: an error in one section does not break the rest, and its
-- text goes to the "errors" field of the dump.

local _, ns = ...

ns.ADDON_VERSION = "0.27.0"
ns.SCHEMA_VERSION = 2

function ns.chat(text)
    DEFAULT_CHAT_FRAME:AddMessage("|cff66ccff[Notthott.bot]|r " .. tostring(text))
end

function ns.round1(number)
    if type(number) ~= "number" then return nil end
    return math.floor(number * 10 + 0.5) / 10
end
