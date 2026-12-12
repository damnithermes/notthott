# Wowhead-feature coverage audit — every expected feature shipped, carded, or ruled out

Lane: analysis
Base: origin/main @ a26dc946 (PR #452 merged; its head was 1526c510)
Owns: -
Data: -
Existing capability: wow-site/CAPABILITIES.md is the 45-row manifest testing/capability_gate.py
  enforces (a shipped row's schema + route must answer; a not-yet row must carry a card);
  wow-site/view.py gaps_page() reads its not-yet rows beside wow-site/content/gaps.toml; the
  owner ruled 2026-12-12 (docs/intent/1-0-bar.md, criterion 7) that every Wowhead feature a
  Forever player would expect is shipped, carded, or ruled out with a reason, and that a gap
  may not be silent.
Gates: every row cites a CAPABILITIES.md row, a route probe, or a constraint/command quoted
  below; python3 testing/capability_gate.py (45/45 shipped rows answer) is the route probe for
  the shipped rows; no row is judged by vibes.
Evidence: the table below; docs/intent/1-0-bar.md criterion 7; docs/qa/2026-12-07-wowhead-comparison.md;
  lab/models/README.md; wow-sync/router/recipes/model-geometry.md; wow-site/content/gaps.toml.

Card: t_2196be1d. Seat: fry (discovery; no shell in that seat — probes verified by the parent,
2026-12-12, output in the run record). This audit classifies; it does not rule in or out.

## Charter

`docs/intent/1-0-bar.md`, criterion 7, owner, 2026-12-12:

> **Wowhead-feature coverage:** every Wowhead feature a WoW:Forever player would expect — the 3D model viewer a named example (owner, 2026-12-12) — is shipped in 1.0, carded, or ruled out on this file with a reason. A gap may not be silent.

Every `ruled-out-candidate` row is a proposal with evidence, and every `card` row is a triage
card the owner may close as ruled out.

**Assumption A1 (owner to confirm):** "a Forever player would expect" means what Wowhead's
**Forever** branch surfaces for this game, not modern retail Wowhead (achievements, M+,
transmog sets, gear planners). The 2026-12-07 ledger compared against
`https://www.wowhead.com/forever/…` for that reason.

## Coverage table

Class legend: **shipped** = a row in the 45-row matrix (the gate probes its route); **card** =
proposed triage card, id in the Cards section; **ruled-out-candidate** = one line of evidence
why a Forever player would not expect it, owner rules.

| # | Wowhead feature | Class | Evidence (quoted / probed) |
|---|---|---|---|
| **R1** | **3D model viewer** — orbit, zoom, inspect on the item/NPC page | **card C1** | The shipped surface is a static image, not a viewer: matrix row *"the item's own client model, drawn on its page"* → `/item/{id}/model` (`item-page`) serves a WebP from `wow-site/static/render/`; `lab/models/README.md`: *"Animation, poses and effects are not drawn."* No viewer row exists in the 45-row matrix. Feasibility note below. |
| R2 | Item page — stats, sources, use, sell/vendor price, icon | shipped | Matrix *"item detail — stats, drops, vendors, quests, crafted"* → `/item/{id}` (`item-page`). |
| R3 | NPC / creature page — level, faction, drops, vendor stock, quests | shipped | Matrix *"NPC detail — level, faction, drops, vendor stock, quests"* → `/npc/{id}` (`npc-page`). |
| R4 | Quest page — objectives, rewards, XP, chain, description | shipped | Matrix *"quest detail — objectives, rewards, gains (XP and reputation), quest items, description, completion text, sharable and difficulty, chain"* → `/quest/{id}` (`quest-page`). |
| R5 | Spell page — what it does, ranks, what grants it | shipped | Matrix *"a spell — what it does, its ranks, what grants it"* → `/spell/{id}` (`spell-page`). |
| R6 | Item set page — pieces and 2/4/6 (here 3/5/8) bonuses | shipped | Matrix *"an item set — its pieces and what wearing 2/4/6 unlocks"* → `/set/{id}` (`set-page`). |
| R7 | Search across items, quests, NPCs, spells, sets, with kind filter | shipped | Matrix *"search everything the database knows — items, quests, NPCs, spells, sets — and filter by kind"* → `/search?q={q}` (`search-results`). |
| R8 | Item hover tooltip | shipped | Matrix *"item hover card"* → `/item/{id}/tooltip` (`item-tooltip`, `view.item_tooltip()`). |
| R9 | Hover tooltips for spells, quests, NPCs, sets | **card C4** | Only the item tooltip exists: the matrix has one `tooltip` schema, `item-tooltip`; the other four documents already exist (`spell-page`, `quest-page`, `npc-page`, `set-page`). Probe: `grep -n "tooltip" wow-site/server.py` → the item route only (verified by the parent, 2026-12-12). |
| R10 | Zone / instance pages — map, quests there, NPCs, vendors, drops | **card C2** | No zone or instance row in the 45-row matrix. The only map surface is `/npc/{id}/map`. The vocabulary and geometry already exist: `db2_areas` holds 1,174 area names (#99 body, measured 2026-12-05), and `wow-site/map_render.py` already projects spawns *"onto the zone rectangle the client's own `UiMapAssignment` names."* Depends on #99 (zone-label vocabulary) for honest labels. |
| R11 | NPC spawn map | shipped | Matrix *"where this NPC stands, on the map"* → `/npc/{id}/map` (`npc-map-page`). |
| R12 | Talent trees at any level, all nine classes | shipped | Matrix *"the talent trees, and what a talent point buys — all nine classes, at any level"* → `/talents/{class}?level={level}` (`talents-page`). |
| R13 | Talent calculator — spend points, reset, share a build | **card C3** | `/talents` draws the trees; nothing allocates or shares. `wow-site/content/gaps.toml` (talents): *"The talent tree itself is computed and committed … so the matrix records that page as shipped; the gap that remains is the grant, not the tree."* No calculator row in the matrix. |
| R14 | Item comparison (two items side by side) | **card C5** | No comparison row; the item document and `item-tooltip` block already render one item, so this is a second column over the same document. Owner may rule out as retail-only habit. |
| R15 | "Same appearance" / same-model browsing | **card C5** | No row; the join is already in the data — `models.item_id → models.display_id` is read by `lab/models/backfill.py`, and `lab/models/README.md`: *"3,745 display ids share 954 M2s, about four items per model."* |
| R16 | Reverse relations — reagent for, objective of, crafted by | **card C5** | The item page reads `item_sources` forward only (drops/vendors/quests); no reverse-use row. The edges exist: `recipes` / `recipe_reagents` = 2,349 / 8,041 (`lab/chat/DESIGN.md` table) and `r_quest_objectives` (matrix *"quest objectives with their sources"*). The 2026-12-07 ledger records Wowhead showing *"Reagent for (64)"* / *"Objective of (46)"* where we show neither (row 1). |
| R17 | Player comments | **ruled-out-candidate** | Real comments need accounts and user writes. `lab/chat/DESIGN.md` non-goals: *"No accounts, no sync, no telemetry, no user writes."* The shipped substitute is the Moonbrook Archive; ledger: *"Simulated players from a realm that does not exist. Nothing below is data."* Keep the Archive defect (#206) separate from this row. |
| R18 | Screenshots / user media | **ruled-out-candidate** | Same constraint. The only stranger-input route persists nothing: matrix upload row, *"it persists nothing: … the request path writes no file at all."* |
| R19 | Model portrait image (the shipped half of R1) | shipped | Matrix item-model and NPC-model rows: the page draws *"the figure with its attribution line (client files, build, file data id) or the named absence."* `lab/models/README.md` measures 2,772 item renders and 5,810 named absences. |
| R20 | Auction-house price on the item page | **ruled-out-candidate** | Wowhead's own Forever item page has none: ledger row 7, *"no auction price anywhere in the scraped Forever page or its tooltip."* Our answer is the market surface (`/professions`, `/flips`, price/supply CLI) with a snapshot age label. |

Rows deliberately **not** listed, so the omission is visible rather than silent: achievements,
faction pages, sound previews, PvP ladders, gear planners. No evidence in this repo that
Forever carries them or that Wowhead Forever surfaces them; adding a row is an owner call, not
something this audit should manufacture.

## R1 feasibility note — evidence, not decision

**What the pinned build carries.** Build `1.60.1.71139` (`lab/models/README.md`: *"the build
`wow-sync/databases/polestar/data/sources/client-tables/` already pins and the one
`source.json` names."*). Item and creature models are **M2** (`MD20`/`MD21`) + **SKIN** + **BLP**
textures; the repo has resolved and rendered them end-to-end:

- Thunderfury: display `30606` → M2 file data id `148234`, SKIN `491268`, 6 textures (README table).
- 954 distinct item model resources; 1,019 distinct creature M2s; 2,772 item renders already on disk.
- Extraction: *"0.25 s per client file measured, roughly six files per model set (M2, SKIN, four
  textures)"* locally, or *"about 1 s each over the network"* from `wago.tools`, *"byte-identical"*
  files (README).
- **WMO is not the viewer's input.** The non-character chain in
  `wow-sync/router/recipes/model-geometry.md` never names WMO: an item or creature *"does not
  [arrive with a ChrModel]: the display entry names a model resource"*, which resolves to
  `.m2` + `.skin` + textures. WMO is world geometry (buildings/props). A viewer for item/NPC
  models needs M2 only.

**What a deterministic viewer needs.** Four inputs, all already resolvable: (1) the
display→M2/SKIN chain above; (2) BLP decode to RGBA (the current code asks for
`BLP_IMAGE_FORMAT.IMAGE_ABGR8888`, `render_bust.js`); (3) M2 vertex indirection
`model.vertices[skin.vertices[skin.indices[i]]]` (the comment in `render_bust.js` calls getting
this wrong *"a nasty way to waste an afternoon"*); (4) a renderer. The existing one is a
**hand-written CPU rasteriser** — `render_bust.js` imports only `fs`, `path`, `zlib` and
`@wowserhq/format`; it emits PNG via its own `encodePng`. It runs under Node, not in a browser,
at 237–327 ms per 512 px render.

**Would three.js be required?** Not by the data, but by the *interaction*. A browser orbit needs
WebGL and a JS-side M2/BLP path; three.js (MIT) is the natural presentation-layer vendor and is
**not in the tree today** (the renderer is the software rasteriser above; `@wowserhq/format` is
MIT but resolves from gitignored `node_modules` and is Node-oriented). The 1.0 bar already
anticipates this:

> Vendor policy: **hassil only in the answer path**, pending the spike. Presentation-layer
> dependencies (a 3D model renderer among them) may be proposed through the vendor manifest's
> licence/maintenance gate and ruled per case by the owner; nothing lands unsignoffed. —
> `docs/intent/1-0-bar.md`

The gate is concrete: `vendor/MANIFEST.json` entries must *"name a version, a licence and an
upstream URL"* and hash their bytes; `testing/vendor_gate.py` allows MIT and refuses an
unmanifested tracked file under the vendor scope. So three.js would enter as a pinned
`vendor/three.js` copy — named, hashed, licensed — never `npm install`ed at runtime.
`@wowserhq/format` would need either a vendored browser build or a small in-repo decoder, since
its current location is a devDependency inside `node_modules`.

**The determinism tension (the real design question).** The site's determinism is a *content*
claim: same inputs, same bytes, proven by golden pages. An offline rasteriser can hash its own
PNG/WebP (README: *"Two renders per subject in one process, and the whole spike run twice as
separate processes: all four files agree."*). A WebGL canvas cannot be byte-compared across GPUs,
so the guarantee would have to move from pixels to inputs (build id + file data ids + hashes)
with the surrounding HTML golden-diffed. That is a design ruling, not a technical detail, and
it is the riskiest unknown on this row.

**Cost / absence.** 4,837 of 8,582 item display ids carry `ModelResourcesID_0 = 0` (armour is a
texture swap) and 590 models rasterise blank; the viewer must render the named absence, not a
broken canvas. Creature geometry is the bigger payload (1,019 M2s; ~770 MB only if pre-rendered
as images — on-demand geometry avoids that bill but moves the cost to first paint). A host with
no client install cannot serve this: *"A host with no client cannot run this, and the fallback
does not fix that"* (README) — the serving host needs the client or a pinned table/asset cache.

**No decision is taken here.** Card C1 opens with a spike (the `t_760b8c2d` pattern) that
measures parse+bundle+first-paint and the determinism gate shape before any implementation card
is written.

## Proposed triage cards (owner rules each row first; cards stay in triage)

C1–C5 are created in triage alongside this audit. All five eventually touch `wow-site/view.py`
and `wow-site/server.py`; `card_contract.py` refuses two **live** cards on one path, so on
promotion they must be sequenced or split — triage status is exempt, which is why they can
coexist now.

- **C1** — 3D model viewer (lead; opens with a viewer spike before any implementation card)
- **C2** — Zone and instance pages with maps (depends on #99's zone-label fix)
- **C3** — Talent calculator / URL-encoded build sharing
- **C4** — Entity tooltips for spell, quest, NPC, set
- **C5** — Item-page breadth: comparison, same appearance, reverse use (owner may split in three)

## Issue sweep (criterion 3)

All open issues read at `origin/main`, 2026-12-12. None is a Wowhead **feature gap**; two touch a
coverage row:

| Issue | Relation to a row | Action |
|---|---|---|
| #206 creature page with no eligible comment voice draws no Archive | R17 (player comments — the simulated Archive is the shipped substitute) | Comment, if the owner keeps R17 as a row: the issue is a defect in that substitute, not a Wowhead gap. |
| #99 a drop row's Zone prints a continent or a raid name | R10 (zone/instance pages) — data prerequisite | No comment needed; C2 depends on it. Fix #99 before or with the zone page. |
| #256, #231, #429, #418, #417, #407, #345, #185 | none (ask-engine, data, testing/cron/claims infrastructure) | none |

## Verification probes (run by the parent, 2026-12-12)

```
grep -c '| shipped |$' wow-site/CAPABILITIES.md          # observed 45
grep -c '| not-yet |' wow-site/CAPABILITIES.md           # observed 0 (prose mentions only)
python3 testing/capability_gate.py                        # observed PASS — every reachable capability resolves
grep -n "tooltip" wow-site/server.py                      # observed: the item route only
grep -n "def zone\|/zone" wow-site/server.py              # observed: no zone route
grep -rn "orbit\|three\.js" wow-site/ lab/models/         # observed: no viewer references
```

If any probe disagrees with the table, the table is wrong and gets fixed before a card leaves
triage. Probes were run by the parent seat; fry's seat carries no shell.

## Assumptions and questions for the owner

- **A1** parity target is Wowhead **Forever**, not retail. Confirm.
- **A2** the row list omits achievements, factions, sounds, PvP, gear planners because the repo
  shows no Forever evidence they exist; that is a visible omission, not a silent one.
- **Q1** R17/R18 (comments, screenshots): confirm ruled out under no-accounts/no-user-writes, or
  should the Archive count as shipped comments?
- **Q2** R14/R15/R16: in (C5), split, or out? They are cheap joins but they are scope.
- **Q3** R13 talent calculator: draw-only tree is already shipped — is spend+share expected, or
  is the tree enough?
- **Q4** R1 scope: item pages only or NPCs too? Animation? Pre-rendered turntable vs live
  WebGL? Who pays the asset-hosting bill (creature geometry vs the 770 MB pre-render figure)?
- **Q5** sequencing: C1–C5 are post-1.0-shaped work; the 1.0 bar says "shipped in 1.0, carded, or
  ruled out" — carded in triage satisfies it, so confirm none of these is being pulled into the
  1.0 commit.

**Riskiest unknown:** whether an interactive viewer can keep the site's determinism promise.
Pixels cannot be hashed across GPUs; the gate would have to hash the model's inputs (build +
file data ids + file hashes) and golden-diff the HTML around the canvas. That ruling comes
before any implementation card.
