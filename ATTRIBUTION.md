# Attribution

Two lists. The first is what this project **uses** — data, code and services that
carry someone else's terms, and where their credit appears. The second is what it
**learned from** — designs we took and did not invent, credited by hand because no
licence obliges us to.

`testing/docs_gate.py` enforces the shape of this file: both sections present, every
row carrying a link and no empty cell, and every `vendor/MANIFEST.json` entry named
here. It cannot check whether a term is *true* — a person has to read the upstream
licence — so a row with "no licence file in this tree" is a task, not a pass.

## What this project uses

| Thing | Link | Terms | Where the credit appears |
|---|---|---|---|
| WoW: Forever client files (DB2 tables, DBCache, WDB caches) | https://us.version.battle.net/v2/products/wowf/versions | Blizzard's. Read from a local install; game files are not redistributed — the read model carries facts, not bytes | every page that shows a client-derived number names the build it was read from |
| wago.tools client-table mirror | https://wago.tools | No licence file in this tree. Record the terms before redistributing | `wow-leveling/router/polestar/polestar/data/sources/wago` |
| Wowhead pages, via Firecrawl Alexandria | https://www.wowhead.com | Wowhead's terms. Pages are read and cited, never republished wholesale | item, quest and NPC pages name the page they came from |
| Questie and QuestieDB | https://github.com/Questie | No data licence stated. Used with credit, with the Questie maintainers' agreement | `wow-leveling/router/polestar/polestar/docs/forge/data.md` |
| pfQuest | https://github.com/shagu/pfQuest | MIT | `wow-leveling/router/polestar/polestar/data/sources/pfQuest/LICENSE` |
| WowDBDefs | https://github.com/wowdev/WoWDBDefs | Per `data/sources/wowdbdefs/LICENSE.md` | `wow-leveling/router/polestar/polestar/data/sources/wowdbdefs` |
| Efficient Games Forever snapshots | https://efficientgames.dev | No licence file in this tree. Record the terms before redistributing | `wow-leveling/router/polestar/polestar/data/sources/eg-link` |
| DingDB translated names | https://github.com/Yendelevium/DingDB | Pinned; used by agreement with its maintainer | `wow-leveling/router/polestar/polestar/docs/TRANSLATING.md` |
| HermesAddon upstream (Piekario/wow-mcp) | https://github.com/Piekario/wow-mcp | GPL-3.0-or-later, kept by the fork | `wow-character/router/hermes-addon/NOTICE` |
| wowhead-mcp | https://github.com/miyanko/wowhead-mcp | MIT | `wow-sync/databases/wowhead-mcp/LICENSE` |
| vendor/ | https://github.com/damnithermes/notthott/blob/main/vendor/MANIFEST.json | Per `vendor/MANIFEST.json`, which requires a version, a licence and an upstream | the manifest entry, beside the file's own licence |

## What this project learned from

| Reference | Link | What we take | How it is credited |
|---|---|---|---|
| StarCraft II balance timeline | https://p.migdal.pl/sc2-balance-timeline/ | per-entity history across patches, the hover grammar, and the rule that if it glows it is clickable | footer of the patch timeline page |
| StarCraft II balance timeline, source | https://github.com/stared/sc2-balance-timeline | the D3 build and its scroll behaviour | same footer, beside the link above |
| Dota 2 patch tracker | https://dota2protracker.com | navigation to a build without scrolling a decade | footer of the patch timeline page |
| Baldur's Gate 3 patch timeline | https://gamewatcher.com/baldurs-gate-3-patch-notes-timeline | the date rail and the spine | footer of the patch timeline page |
| Project 1999 patch history | http://wiki.project1999.com/Patch_history | the tone: a legacy server keeping its own history, plainly | footer of the patch timeline page |
| Scrollama | https://github.com/russellsamora/scrollama | sticky-step mechanics | footer of the patch timeline page |
| The Pudding | https://pudding.cool | the standard the scroll work is held to | footer of the patch timeline page |

## How a credit appears

A page that shows a number names where the number came from and which build it was
read at. The patch timeline credits its references in one footer line, with links,
and that footer survives a redesign: an inspiration row is removed only by a person
who has decided the debt is paid, not by a rewrite that forgot it.
