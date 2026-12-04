# EG Link output (Efficient Games) — terms

This is the version-controlled copy of the terms. The data it governs lives in the
vendored Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/eg-link/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names this file
because a fresh clone has to be able to read the terms without the vendored pull.

Read from https://github.com/JIVESCORP/eg-link-output-wowf at commit
`164bd1e2d89579ada4ee5e2de7e5fd4db684a9f1` into `eg-link/<commit12>/`.

## Licence

CC BY 4.0. The upstream `LICENSE` (the full Creative Commons Attribution 4.0 International text) is
kept in this folder. The repository's README names the same licence and the credit line it asks for:

> Data from Efficient Games (https://efficient.games), licensed under CC BY 4.0.

## What we hold, and what changed

A subset: `index.json` and the `wow_classic_beta` datasets `quests.enUS`, `quest_scan`, `turn_ins`,
`npcs`, `loot`, plus the `wowf` `objectives` positions. The list is `DATASETS` and `EG_POSITIONS` in
`rust/crates/forge-data/src/players.rs`. From them we derive facts (quest XP by difficulty, levels,
objectives, loot chances, objective spots) into the knowledge base and `data/forever`.

CC BY 4.0 asks that changes be indicated, so: this is a subset read at build time, and the derived
facts are not the upstream datasets. No dataset JSON is redistributed as it is.

## Where the credit appears

`forever-db/NOTICE.md`, the data pack's manifest, and `data/recorded/meta.json` name Efficient Games,
the pinned commit and CC BY 4.0.

## Changing this

`EG_COMMIT` in `rust/crates/forge-data/src/players.rs` holds the pin. A new commit means checking the
licence at that commit and refreshing the copy here.
