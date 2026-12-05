# Web quest XP — reduced to numbers

This is the version-controlled copy of the terms. The data it governs lives in the
vendored Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/webxp/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names this file
because a fresh clone has to be able to read the terms without the vendored pull.

`quest-xp.json` holds the XP of quests the data build has none for:
`{ "<quest id>": { "wft": <xp|null>, "fc": <xp|null>, "fcChain": <bool> } }`, 1,526 quests on
2026-12-04. `forge data sources --only webxp` fills it from the two public quest databases the build
reads; the hostnames are built from parts in `rust/crates/forge-data/src/sources.rs` so the site
names stay out of the code.

## Terms

Neither site publishes a licence, and none is assumed. What is kept is reduced to the fact looked up:
a quest's XP number, and whether the number came from the quest's own page or from its chain list.
No page text, image, link or markup is stored.

## Why we keep it

The number is the input quest XP needs. Reading the pages again for the same fact costs a fetch per
quest and changes nothing, so the file is a cache of facts, not a copy of the pages. Nothing here
ships: it informs `data/forever/`.

## If a site objects

Delete `quest-xp.json` and rebuild with `forge data build --no-web-xp`. Quests with no XP from the
client's quest cache, QuestieDB or the client tables then carry none, and the build lists them, which
is the honest output rather than a made-up number.
