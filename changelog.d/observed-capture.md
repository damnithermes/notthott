### Added

- **The addon now keeps what the client is told and throws away.** `Sections/Observed.lua` listens only to `CHAT_MSG_COMBAT_XP_GAIN`, `QUEST_TURNED_IN`, `PLAYER_TARGET_CHANGED`, `CHAT_MSG_LOOT` and the loot-window events: `observed.xp` holds one row per XP line with time, amount, level, zone, subzone, group size, target level and kind; `observed.units` holds hostile guid, npc id, level, classification and elite once per session inside the five instance maps; `observed.drops` holds the observed item, count and npc id. Buffers are bounded and `caps`/`dropped`/`messages` summarise a truncated session instead of dropping rows silently. `python3 testing/observed_capture_gate.py` fires the real addon files at a stubbed client and proves a session of three kills, one turn-in and one group kill lands with its timestamps and group sizes.

### Changed

- **The importer writes `<given>-observed.json`.** `wow_character_sync.py` validates each captured row against the declared shape, drops and counts malformed rows rather than coercing them, and refuses the run when an XP line has no group size (`observed rows are complete and match the dump`). The document follows the dump that wrote it. `python3 testing/observed_capture_gate.py --self-test` plants that defect and requires the gate to fail on it by name.

### Security

- **The item-query path is inert by default.** `ObservedIds.lua` ships empty; the only `GetItemInfo` call site reads `NOTTHOTT_OBSERVED_IDS`, at most ten known ids per session, at least two seconds apart, never in a loop over a range. With no operator id file the gate counts zero requests. A bigger sweep needs its own card, risk note and opt-in.
