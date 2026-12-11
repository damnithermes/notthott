-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Operator-supplied known item ids for the observed section's one query path.
--
-- SHIPPED EMPTY. With no operator file (or an empty list) the item-query path is
-- inert and makes zero requests. To opt in, replace this file with your own list
-- of ids the server has already made known to you, for example the three
-- Forever-custom ids:
--
--   NOTTHOTT_OBSERVED_IDS = { 287025, 274641, 275042 }
--
-- Rules the addon enforces, do not work around them here: at most ten ids per
-- session, at least two seconds apart, never a loop over a range. A bigger sweep
-- is a different card with its own risk note and its own opt-in.

NOTTHOTT_OBSERVED_IDS = {}
