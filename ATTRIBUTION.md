# Attribution

Two lists. The first is what this project **uses** — data, code and services that
carry someone else's terms, and where their credit appears. The second is what it
**learned from** — designs we took and did not invent, credited by hand because no
licence obliges us to.

The last column is the page section a row appears in at `/thanks`: `data`, `tools`
or `design`. A row marked `ledger` is recorded here and deliberately not shown on
the page. The page is rendered from this file at build time, so the section is a
property of the credit, not a second list somebody maintains beside it.

`testing/docs_gate.py` enforces the shape of this file: both sections present, every
row carrying a link, a page section it knows and no empty cell, every
`vendor/MANIFEST.json` entry named here, and every licence file a terms cell names
readable from this checkout. It cannot check whether a term is *true* — a person has
to read the upstream licence — but a row still saying "no licence file in this tree"
beside a file that is now there fails the gate.

## What this project uses

| Thing | Link | Terms | Where the credit appears | Thanks page |
|---|---|---|---|---|
| WoW: Forever client files (DB2 tables, DBCache, WDB caches) | https://us.version.battle.net/v2/products/wowf/versions | Blizzard's. Read from a local install; game files are not redistributed — the read model carries facts, not bytes | every page that shows a client-derived number names the build it was read from | data |
| wago.tools client-table mirror | https://wago.tools | Blizzard's game data, served by wago.tools with no licence of its own; build-time facts only, never redistributed — `wow-leveling/terms/wago/NOTICE.md` | `wow-leveling/router/polestar/polestar/data/sources/wago` | data |
| Client tables saved from a local install | https://us.version.battle.net/v2/products/wowf/versions | Blizzard's game data read from a local install and saved as a table cache; facts only, never redistributed — `wow-leveling/terms/client-tables/NOTICE.md` | `wow-leveling/router/polestar/polestar/data/sources/client-tables` | data |
| Wowhead pages, via Firecrawl Alexandria | https://www.wowhead.com | Wowhead's terms. Pages are read and cited, never republished wholesale | item, quest and NPC pages name the page they came from | data |
| Questie and QuestieDB | https://github.com/Questie | No data licence stated. Used with credit, with the Questie maintainers' agreement | `wow-leveling/router/polestar/polestar/docs/forge/data.md` | data |
| pfQuest | https://github.com/shagu/pfQuest | MIT | `wow-leveling/router/polestar/polestar/data/sources/pfQuest/LICENSE` | data |
| WowDBDefs | https://github.com/wowdev/WoWDBDefs | Per `wow-leveling/terms/wowdbdefs/LICENSE.md` — CC BY-SA 4.0 for the definitions, BSD-3-Clause for the code | `wow-leveling/router/polestar/polestar/data/sources/wowdbdefs` | data |
| Efficient Games Forever snapshots | https://efficientgames.dev | CC BY 4.0, the upstream `wow-leveling/terms/eg-link/LICENSE` kept in the checkout; we hold a subset and derive facts, which the licence asks us to say — `wow-leveling/terms/eg-link/NOTICE.md` | `wow-leveling/router/polestar/polestar/data/sources/eg-link` | data |
| CMaNGOS classic-db | https://github.com/cmangos/classic-db | GPL-3.0, with the upstream `wow-leveling/terms/cmangos/LICENSE.md` and its `wow-leveling/terms/cmangos/COPYRIGHT.md` fair-use note kept in the checkout; used as facts, never the dump — `wow-leveling/terms/cmangos/NOTICE.md` | `wow-leveling/router/polestar/polestar/data/sources/cmangos` | data |
| forever-vo dialog captures | https://github.com/quinn-dougherty/forever-vo | MIT, `wow-leveling/terms/forever-vo/LICENSE` with the upstream fan-content note: the captured text is Blizzard's and the voice packs are non-commercial; captures only, no audio — `wow-leveling/terms/forever-vo/NOTICE.md` | `wow-leveling/router/polestar/polestar/data/sources/forever-vo` | data |
| wowdev community listfile | https://github.com/wowdev/wow-listfile | No licence published upstream; reduced to the 98 fileDataIDs the committed allowlist names, paths only, nothing downloaded — `wow-leveling/terms/listfile/NOTICE.md` | `data/road-texture-paths.csv` | data |
| Web quest XP | https://foreverchanges.pro | Two public quest databases with no licence stated; reduced to XP numbers only, no page text — `wow-leveling/terms/webxp/NOTICE.md` | `wow-leveling/router/polestar/polestar/data/sources/webxp` | data |
| DingDB translated names | https://github.com/Yendelevium/DingDB | Pinned; used by agreement with its maintainer | `wow-leveling/router/polestar/polestar/docs/TRANSLATING.md` | data |
| wow-mcp upstream, forked as the Notthott.bot Addon (Piekario/wow-mcp) | https://github.com/Piekario/wow-mcp | GPL-3.0-or-later, kept by the fork | `wow-character/router/notthott/NOTICE` | tools |
| wowsims/forever (the Forever level-60 simulator) | https://github.com/wowsims/forever | MIT, cited only — no code, data or report is vendored; the README asks for a user-visible link back | `wow-talents/MODULE.md`, which records the simulator's evidence tier and the headless CLI this build does not drive | tools |
| Bootstrap 5.3.3 (CSS only) | https://github.com/twbs/bootstrap | MIT, `vendor/bootstrap/LICENSE`; pinned by sha256 and by the npm tarball's sha512 in `vendor/MANIFEST.json` | every page's stylesheet link, served from `/vendor/bootstrap.min.css`, and the manifest entry beside it | tools |
| HassIL (hassil) 3.13.1 — the Home Assistant intent language parser | https://github.com/OHF-Voice/hassil | Apache-2.0, `vendor/hassil/LICENSE.md`; pinned byte-exact in `vendor/MANIFEST.json` (sha256 per file, upstream tag recorded) | the /ask engine's template matcher; credited beside the engine's own proof pages | tools |
| PyYAML 6.0.4 (vendored closure of hassil) | https://github.com/yaml/pyyaml | MIT, `vendor/yaml/LICENSE`; pinned byte-exact in `vendor/MANIFEST.json` | the YAML reader for the engine's sentence templates, part of the hassil closure | tools |
| unicode-rbnf 2.5.2 (vendored closure of hassil) | https://github.com/rhasspy/unicode-rbnf | MIT, `vendor/unicode_rbnf/LICENSE.md`; pinned byte-exact in `vendor/MANIFEST.json` | number-word rules behind the engine's template matching, part of the hassil closure | tools |
| wowhead-mcp | https://github.com/miyanko/wowhead-mcp | MIT | `wow-sync/databases/wowhead-mcp/LICENSE` | ledger |
| vendor/ | https://github.com/damnithermes/notthott/blob/main/vendor/MANIFEST.json | Per `vendor/MANIFEST.json`, which requires a version, a licence and an upstream | the manifest entry, beside the file's own licence | ledger |

## What this project learned from

| Reference | Link | What we take | How it is credited | Thanks page |
|---|---|---|---|---|
| StarCraft II balance timeline | https://p.migdal.pl/sc2-balance-timeline/ | per-entity history across patches, the hover grammar, and the rule that if it glows it is clickable | footer of the patch timeline page | design |
| StarCraft II balance timeline, source | https://github.com/stared/sc2-balance-timeline | the D3 build and its scroll behaviour | same footer, beside the link above | design |
| Dota 2 patch tracker | https://dota2protracker.com | navigation to a build without scrolling a decade | footer of the patch timeline page | design |
| Baldur's Gate 3 patch timeline | https://gamewatcher.com/baldurs-gate-3-patch-notes-timeline | the date rail and the spine | footer of the patch timeline page | design |
| Project 1999 patch history | http://wiki.project1999.com/Patch_history | the tone: a legacy server keeping its own history, plainly | footer of the patch timeline page | design |
| CascLib, vendored by TrinityCore | https://github.com/ladislav-zezula/CascLib | the idx bucket rule — the XOR of the nine encoding-key bytes, then `(x & 0xf) ^ (x >> 4)` — and what a missing file looks like when an archive slot holds another one (`ERROR_FILE_NOT_FOUND`) | `wow-leveling/router/spf/shortest-path-forever/tools/baker/README.md`, and the test named after it in `rust/crates/forge-gamedata/src/casc.rs` | tools |
| cascette-rs | https://github.com/wowemulation-dev/cascette-rs | the CASC layout read as a second implementation: 18-byte idx entries keyed by the truncated encoding key, the 30-byte local archive header, and BLTE framing — its format notes checked against ours | this row; no vendored copy, and nothing of its code ships | tools |
| Scrollama | https://github.com/russellsamora/scrollama | sticky-step mechanics | footer of the patch timeline page | tools |
| The Pudding | https://pudding.cool | the standard the scroll work is held to | footer of the patch timeline page | design |
| Thottbot (archived captures) | https://web.archive.org/web/20070615023130/http://www.thottbot.com/i19019 | the 2006 page furniture the skin imitates, measured rather than remembered: five whole-page captures of item, search, spell and tooltip surfaces, with computed type, density and colour read from the rendered archive. Thottbot's (later ZAM's) pages, archived by the Internet Archive; kept as reference-only analysis artefacts under `lab/design/reference/captures/`, never served, never copied into `wow-site/static/` | `lab/design/reference/PROVENANCE.md` carries the six-field table and the containment note; `docs/design-system.md` §3.8 carries the measured delta | ledger |

## How a credit appears

A page that shows a number names where the number came from and which build it was
read at. The patch timeline credits its references in one footer line, with links,
and that footer survives a redesign: an inspiration row is removed only by a person
who has decided the debt is paid, not by a rewrite that forgot it.

`/thanks` renders the same ledger: three sections, in the order `data`, `tools`,
`design`, and within a section the order the rows appear here. A courtesy credit
with no licence behind it is still a credit, so editing this file — never the page —
is how the list changes.
