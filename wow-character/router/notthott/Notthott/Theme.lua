-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- One place for the look: the client fonts by role, the gold accent, the
-- panel sizes, the four spacing numbers and the dialog chrome's texture
-- paths. The panel, the options page and the minimap button read this, so no
-- surface hardcodes a gold or a size of its own. Data only: no frames, no
-- widgets, no layout.

local _, ns = ...

local Theme = {}
ns.Theme = Theme

-- The gold the client paints its own dialog titles and buttons in.
Theme.ACCENT = "|cffffd100"
Theme.MUTED = "|cff9d9d9d"      -- labels: present, deliberately quiet
Theme.WARN = "|cffffcc00"       -- a dump that is getting old, or pending data
Theme.ALERT = "|cffff5555"      -- stale, or missing
Theme.OK = "|cff55ff55"         -- fresh

-- Client font objects by role. A label never picks a template by feel.
Theme.font = {
    title = "GameFontNormalLarge",
    label = "GameFontNormalSmall",
    body = "GameFontHighlightSmall",
    muted = "GameFontDisableSmall",
    value = "GameFontHighlight",
}

-- The dialog chrome, drawn from the client's own textures (no file ships).
-- `borderPiece` is one corner of UI-DialogBox-Border; the eight slices the
-- client cuts from it are in Theme.EdgeUV below.
Theme.chrome = {
    background = "Interface\\DialogFrame\\UI-DialogBox-Background",
    border = "Interface\\DialogFrame\\UI-DialogBox-Border",
    header = "Interface\\DialogFrame\\UI-DialogBox-Header",
    headerSize = { 256, 64 },
    borderPiece = 32,
}

-- The client icon that stands for the addon in the game. A path, not a file:
-- the client owns the pixels. Notthott's own mark is only the site wordmark,
-- so a capture log's note is the honest stand-in.
Theme.identityIcon = "Interface\\Icons\\INV_Misc_Note_06"

-- Footprint. The panel stays small on purpose (SCOPE.md: a sensor, not a tool).
Theme.size = {
    panel = { 300, 190 },
    compact = { 230, 28 },
    options = { 420, 300 },
}

-- The spacing scale: 4, 8 and 12, then the row grid the text sits on.
Theme.pad = 4
Theme.gap = 8
Theme.inset = 12
Theme.row = 16
Theme.button = { 80, 20 }

-- How the client cuts a vanilla backdrop edge file: the eight pieces of
-- Blizzard_SharedXML/Backdrop.lua's `textureUVs` for UI-DialogBox-Border, in
-- SetTexCoord order (UL, LL, UR, LR). The corners are the client's cuts
-- exactly. The four edges run one tile across the side instead of repeating it:
-- repeating needs texture wrapping, and a client that cannot wrap must still
-- draw, so the strip is stretched rather than dropped.
Theme.EdgeUV = {
    tl = { 0.5078125, 0.0625, 0.5078125, 0.9375, 0.6171875, 0.0625, 0.6171875, 0.9375 },
    tr = { 0.6328125, 0.0625, 0.6328125, 0.9375, 0.7421875, 0.0625, 0.7421875, 0.9375 },
    bl = { 0.7578125, 0.0625, 0.7578125, 0.9375, 0.8671875, 0.0625, 0.8671875, 0.9375 },
    br = { 0.8828125, 0.0625, 0.8828125, 0.9375, 0.9921875, 0.0625, 0.9921875, 0.9375 },
    t = { 0.2578125, 0.9375, 0.3671875, 0.9375, 0.2578125, 0.0625, 0.3671875, 0.0625 },
    b = { 0.3828125, 0.9375, 0.4921875, 0.9375, 0.3828125, 0.0625, 0.4921875, 0.0625 },
    l = { 0.0078125, 0.0625, 0.0078125, 0.9375, 0.1171875, 0.0625, 0.1171875, 0.9375 },
    r = { 0.1328125, 0.0625, 0.1328125, 0.9375, 0.2421875, 0.0625, 0.2421875, 0.9375 },
}
Theme.EdgeOrder = { "tl", "tr", "bl", "br", "t", "b", "l", "r" }
