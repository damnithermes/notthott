-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Addon lifecycle: what we do after login and before logout.

local _, ns = ...
local Snapshot, Panel, Played, Store = ns.Snapshot, ns.Panel, ns.Played, ns.Store

local function onLogin()
    pcall(Store.adoptRealmlessDump)
    -- One per installation, written once and never changed: the importer records it so the site can tell
    -- the folders this installation's own dump wrote from everybody else's.
    pcall(Store.installId)
    if not Store.settings().panelHidden then pcall(Panel.create) end
    pcall(ns.MinimapButton.create)
    pcall(Played.request)
    pcall(ns.Options.register)
end

-- Also fires on /reload, right before SavedVariables are written.
local function onLogout()
    pcall(Snapshot.dump, "logout")
    pcall(Snapshot.sanitizeCurrent) -- also when the dump itself failed
end

-- The logout timer started or the player chose Exit: unlike at PLAYER_LOGOUT the character is still loaded,
-- so this dump is the one a plain logout leaves on disk. It only reads; nothing is reloaded.
local function onLogoutStart()
    pcall(Snapshot.dump, "logoutStart")
end

ns.Events.on("PLAYER_CAMPING", onLogoutStart)
ns.Events.on("PLAYER_QUITING", onLogoutStart)
ns.Events.on("PLAYER_LOGOUT", onLogout)
ns.Events.on("PLAYER_LOGIN", onLogin)
