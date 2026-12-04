# forever-vo dialog captures — terms

This is the version-controlled copy of the terms. The data it governs lives in the
vendored Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/forever-vo/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names this file
because a fresh clone has to be able to read the terms without the vendored pull.

Read from https://github.com/quinn-dougherty/forever-vo at commit
`f3b8d4c600394a094bc7729b2bdcbbc1ddbbdb52`: `tools/data/capture.json` only, into
`forever-vo/<commit12>/capture.json`.

## Licence

MIT for the addon and its tools. The upstream `LICENSE` is kept in this folder, including its closing
note, which is part of the terms:

- the button textures under `ForeverVO/Media` come from VoiceOver by mrthinger and contributors,
  released under the Unlicense;
- the voice packs (`ForeverVO_Data`) are fan content: the text is Blizzard's and the voices are
  generated from the game's own recordings, shared for non-commercial use by players.

## What we hold

The capture file, and nothing else: crowd-sourced quest, gossip, NPC and book text keyed by speaker
and quest, as `/fvo export` wrote it. No audio, no voice pack and no addon source is fetched or
carried.

## What we do with it

`forge data build --kb` reads the captures as evidence for the knowledge base (which quest text a
speaker says, and which lines differ). They inform the local knowledge base; the capture file is not
distributed, and no release carries its text or a line of audio.

## Changing this

`VO_COMMIT` in `rust/crates/forge-data/src/players.rs` holds the pin. If upstream relicenses or
rewrites its fan-content note, this file changes before the next build.
