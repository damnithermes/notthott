# Wowhead comparison — defect findings (card-ready)

**Source:** `docs/qa/2026-12-07-wowhead-comparison.md` is the canonical ledger; this file is the triage view of it.
**Scope:** one calibration pass, 2026-12-07 (~21:30 UTC). Live demo `http://hermes.weedlun.me:8080`
(Notthott v0.9.1 — Chronormu, read model built 2026-12-05T18:03:37Z, `32,011 items · 6,142 quests ·
10,118 NPCs`) against the Wowhead **Forever** branch (page scrape via Firecrawl + Alexandria tooltips,
`data_env 16/4`). No in-game client was run. Divergent numbers are recorded with both quotes and are
**not adjudicated** here; "better than Wowhead" needs the deterministic harness and Cubert, not this file.

**Severity is triage for the parent, not a harness verdict.**

| ID | Finding | Side | Severity | Ledger row |
|---|---|---|---|---|
| D1 | Literal `X%` placeholder in a public item line | ours | High | 8 |
| D2 | Obscure item: acquisition, requirement, reagents, drop rate missing | ours | Medium | 2 |
| D3 | Duplicate set surface with an unnamed piece | ours | Medium | 3 |
| D4 | Spell pages substitute names for set-bonus descriptions | ours | Medium | 3 |
| D5 | Trainer pages: no teaches list, no location | ours | Medium | 5b |
| D7 | Moonbrook banner + fake comments: labelled, but a scraper/quote risk | ours | Low | cross-cutting |
| D8 | Thunderfury damage range does not match Wowhead's Forever branch | ours | High | 9 |
| D9 | Vendor prices diverge on nearly every Marda Weller row | ours | High | 5a |
| W1 | Wowhead's own Hand of Justice card contradicts itself | Wowhead | Low | cross-cutting |

## D1 — `X%` placeholder ships in a public item line

- **Repro:** `http://hermes.weedlun.me:8080/item/11815` (browser-verified; `curl` misses the banner/effect block because it is client-side).
- **Evidence:** `Equip: X% chance on Melee hit to gain 1 extra attack. Attacks against Dwarves are 3 times as likely to activate this effect…`
  The same page admits: "The game client's item table has no row for this id in build 1.60.1.71139."
  Wowhead Forever spells the proc `1% chance … (Proc chance: 3%, 2s cooldown)`; Classic `2% chance … 2s cooldown`.
- **Acceptance:** a resolved proc chance, or an explicit "unknown" in that field — never a literal `X%` in a headline effect line.

## D2 — Obscure item: acquisition, requirement, reagents, drop rate missing

- **Repro:** `http://hermes.weedlun.me:8080/item/273112` (Blueprint: Alchemy Laboratory) and `http://hermes.weedlun.me:8080/npc/10508` (Ras Frostwhisper).
- **Evidence:** ours — "Use: Learning | Learn: Craft an Alchemy Laboratory. Sell Price: 12g" and "Source is unverified for this item: the knowledge base's item_sources index holds no row for it"; `/npc/10508` "Drops (14)" lists no Blueprint.
  Wowhead — "Requires Alchemy (300) · Use: Teaches you how to place an Alchemy Laboratory at a campsite. · Sell Price: 12 · Dropped by: Ras Frostwhisper · Drop Chance: 3.40%"; "203 out of 5,972"; reagents Lich's Index Finger, Crystal Vial, Dreamfoil ×2.
- **Acceptance:** acquisition/requirement/reagents, or an explicit unknown in each field, rather than only the learn-use line.

## D3 — Duplicate set surface with an unnamed piece

- **Repro:** `http://hermes.weedlun.me:8080/set/2146` (ledger row 3; canonical `/set/209` is Battlegear of Might).
- **Evidence:** the duplicate page carries `item 288887 (unnamed in this database)` piece rows.
- **Acceptance:** one canonical set surface; every piece named or explicitly unknown, no unnamed row in a public list.

## D4 — Spell pages substitute names for set-bonus descriptions

- **Repro:** `http://hermes.weedlun.me:8080/spell/21838`.
- **Evidence:** "This spell's description is a client template … The sentence is left out rather than printed"; the effect row is raw `0 6 0`.
- **Acceptance:** rendered effect text, or a visible "template withheld" in the description field, not a bare template sentence.

## D5 — Trainer pages: no teaches list, no location

- **Repro:** `http://hermes.weedlun.me:8080/npc/5032` (World Alchemy Trainer) and `http://hermes.weedlun.me:8080/npc/12020` (Moonglade Alchemy Trainer).
- **Evidence:** "No drops recorded … No quests are recorded … No vendor stock is recorded"; no teaches list; "The pinned world dump records no spawn for this creature." Wowhead says "The location of this NPC is unknown." on both.
- **Acceptance:** teaches list and spawn location, or explicit unknown in both; notthott at least prints level/faction for the Moonglade stub where Wowhead prints only "Type: Humanoid".

## D7 — Moonbrook banner + fake comments (labelled simulation)

- **Repro:** `http://hermes.weedlun.me:8080/item/11815` (browser-verified; the banner is client-side and `curl` misses it).
- **Evidence:** `THE MOONBROOK ARCHIVE — Simulated players from a realm that does not exist. Nothing below is data.` followed by fake comments dated "14 June 2007".
- **Risk:** the real UI labels it as simulation, so it is not silent invention; but a scraper or quote-taker that stops above the Moonbrook heading can lift plausible-looking player testimony that is not data. **Low** as a shipped-data defect; the mitigation is a hard stop or explicit non-data marker in any extraction path.

## D8 — Thunderfury damage range does not match Wowhead's Forever branch

- **Repro:** `http://hermes.weedlun.me:8080/item/19019`.
- **Evidence:** ours `82 - 153 Damage · Speed 1.90 (61.84 damage per second, approximate)`, source chip "Game client · game client build 1.60.1.71139".
  Wowhead Forever (page and `data_env: 16` tooltip) `44 - 115 Damage · Speed 1.90 (41.84 damage per second)`; Classic (`data_env: 4`) adds `+16 - 30 Nature Damage`.
- **Status:** stale/one-side-wrong, unadjudicated. nothott names a build; Wowhead's Forever branch agrees with itself at 44-115. Which build Wowhead ingested is a harness question (D8); no verdict here.

## D9 — Vendor prices diverge on nearly every Marda Weller row

- **Repro:** `http://hermes.weedlun.me:8080/npc/1287` (Marda Weller, Stormwind weapons vendor) vs the Wowhead Forever NPC page.
- **Evidence:** same 33-item stock; Battle Axe `97s 84c` (ours) vs `13s 60c` (theirs, copper-converted); "vendor prices divergent on nearly every row (unadjudicated)". Wowhead adds "Can repair" and map location; notthott shows neither.
- **Acceptance:** one vendor-price source and a build/building date; adjudicate the divergence before treating either price as correct.

## Resolution — t_131008be (2026-12-07)

Every defect below is mapped individually: status, fix route, and the
before/after evidence. Live repro pages were re-rendered from the pinned
databases (read model built 2026-12-05T18:03:37Z, KB/client build
1.60.1.71139) after the fix; the checks quoted are that render, not the
fixture. Gate evidence is quoted in the PR body.

| ID | Status | Route |
|---|---|---|
| D1 | FIXED (explicit unknown) + divergence registered | `wow-site/view.py` `_item_effects_text`: a literal `X% chance` in the KB's `items.effects` renders as `unknown chance` on the item card; no placeholder reaches a page and no chance is invented. |
| D2 | FIXED (explicit unknowns per field) + divergence registered | `view.py` `_zero_source_fields`: a zero-source item page now prints Acquisition, Requirement, Reagents and Drop as four labelled fields — the item row's value where the row carries one (required level, a required skill, a supplied reagent list), otherwise an explicit unknown naming the index checked with its build stamps. |
| D3 | FIXED (explicit unknowns; canonical surface identified) | `view.py` `_set_piece_rows` + `set_page`: a piece with no recorded name renders `item <id> — name not recorded in this build`, unlinked, with a notice counting the unnamed pieces and naming the canonical-surface rule. `/set/209` (fully named pieces) is the canonical Battlegear of Might surface; `/set/2146` pieces 288887–288894 have `name = NULL` in the KB and now print as explicit unknowns, never as an unnamed row. No redirect is drawn here: routing is the server's, and this page invents no names. |
| D4 | FIXED (template withheld in the description field) | `view.py` `spell_page`: an unresolvable description template renders in the "What it does" field headed `Template withheld.` with the gap named; a base-points cell the table marks `0`/empty prints `not recorded in this build` instead of a bare code row; set bonus rows link to the spell page instead of letting the spell's name stand for its effect. |
| D5 | FIXED (explicit teaches/location unknowns) | `view.py` `npc_page`/`_npc_facts`: a trainer (name or title says so) gets a "What this NPC teaches" field — the document's list where one is carried, otherwise an explicit unknown that keeps the recorded level/faction/title; every NPC page now carries a Location row (zone, or an explicit spawn-location unknown) and a Map link to `/npc/<id>/map`. |
| D7 | FIXED (machine-readable non-data marker) | The Moonbrook block carries `is_data: false` / `data_status: "non-data"` in its block document (`wow-site/comments.py`) and `data-non-data="fictional-simulation"` on its rendered `<section>` (`wow-site/render/html.py`), so any extraction path — block or HTML — sees the marker without reading the banner (the banner is server-rendered and still printed). |
| D8 | PRINTED-UNVERIFIED (divergence register below) | The pinned client dump cannot adjudicate: its `items` table carries no damage columns, so the page's client section now states `Damage — the build does not carry the damage` beside the KB range instead of letting the range read as client-proven. That unverified row renders only in the RESOLVED client branch; otherwise the client-unavailable notice shows instead. |
| D9 | ADJUDICATED to the pinned client (sample) + divergence registered | Vendor prices are adjudicated against the pinned dump's `buy_price`: Battle Axe agrees (9784c both sides, below). The NPC page labels prices as the KB's `buy_price_copper` with its build stamps, prints `Can repair: unknown` (no repair flag in this build's NPC row — not claimed), and links the spawn chart that already exists at `/npc/<id>/map`. |
| W1 | OUT-WOWHEAD-SIDE (recorded; no our-code action) | Wowhead's own Hand of Justice card contradicts itself. Evidence: Dwight's fresh extract reproduces the proc half (`1% chance … (Proc chance: 3%, 2s cooldown)`), while the `(0.00% @ L60)` figure cannot be reproduced fresh; that figure's provenance is the 2026-12-07 ledger. |

### Divergence register (Cubert A3: both values, sources and ages; never a silent pick)

- **D8 Thunderfury (19019) damage.** Ours: `82 - 153 Damage · Speed 1.90` from the
  knowledge base (`items.min_damage/max_damage`, KB build 1.60.1.71139, read
  model built 2026-12-05T18:03:37Z). Pinned client dump checked 2026-12-07
  (`client-tables/1.60.1.71139/client_items.sqlite3`, `items` row 19019):
  the table's columns are `id, name, quality, item_level, inventory_type,
  stackable, allowable_class, sell_price, buy_price, class_id, subclass_id,
  icon_file_data_id` — **no damage, speed or armor column exists**, so the
  pinned client cannot adjudicate this field (consistent with
  `docs/data-precedence.md`, `item.damage`: "ItemDamage … not in this
  export"). Wowhead Forever: `44 - 115` per the 2026-12-07 ledger above;
  Dwight's fresh extract was truncated, so that value is cited as ledger
  provenance, not re-verified. **Status: PRINTED-UNVERIFIED** — the page
  prints the KB range and now says in the client section that the build
  does not carry damage; neither side's range is silently picked as proven.
- **D9 Marda Weller (1287) vendor prices.** Ours: `items.buy_price_copper`
  (Battle Axe 9784c, Cutlass 2023c; KB build 1.60.1.71139, read model built
  2026-12-05T18:03:37Z). Pinned client dump `buy_price` checked 2026-12-07:
  Battle Axe **9784c — agrees with ours**, so the printed price is the
  pinned client's. Wowhead Forever's Battle Axe figure arrives as stripped
  coin spans (`1 3 60`); whether that is 13s 60c or 1g 3s 60c is ambiguous
  in the scrape, so it is registered **unconverted and unverified**, not
  re-converted silently. The same adjudication applies row by row only
  where the dump was checked (Battle Axe); other rows print the KB column
  labelled as such.
- **D1 Hand of Justice (11815) proc and attack power.** Ours: proc chance
  is a literal `X%` in `items.effects` (now rendered `unknown chance`);
  `+20 Attack Power` in the same KB text. Wowhead Forever (ledger
  2026-12-07): `1% chance … (Proc chance: 3%, 2s cooldown)` and
  `+12 Attack Power`. The pinned client dump has no `ItemSparse` row for
  11815 (icon only), so neither the proc chance nor the AP figure is
  adjudicated here. **Status: PRINTED-UNVERIFIED** for both numbers; the
  page prints the KB's AP line as the KB's own text and the proc as unknown.
- **D2 Blueprint: Alchemy Laboratory (273112).** Ours: no `item_sources`
  row; the page now prints explicit unknowns for acquisition, requirement,
  reagents and drop. Wowhead Forever (ledger 2026-12-07): Requires Alchemy
  (300), dropped by Ras Frostwhisper at 3.40% (203 of 5,972), reagents
  Lich's Index Finger, Crystal Vial, Dreamfoil ×2. The KB's `recipes`
  table does carry the Alchemy Laboratory recipe (spell 1263078, skill
  tier 300, 3 reagents, build 1.60.1.71139), but the item page's document
  carries no recipe join, so until that join exists these stay
  **PRINTED-UNVERIFIED** against Wowhead's ledger values rather than
  silently adopted.

### Before / after (live repro renders, 2026-12-07)

- `/item/11815` — before: `Equip: X% chance on Melee hit…`; after: no `X%`
  anywhere on the page, `unknown chance` in the equip line.
- `/item/273112` — before: only the unverified-source notice; after: that
  notice plus `Acquisition: unknown … Requirement: unknown … Reagents:
  unknown … Drop: unknown …`, each naming what was checked.
- `/set/2146` — before: `item 288887 (unnamed in this database)` rows;
  after: `item 288887 — name not recorded in this build`, unlinked, with
  the unnamed-count/canonical-surface notice. `/set/209` unchanged, fully
  named.
- `/spell/21838` — before: template notice as a bare notice and a raw
  `0 6 0` effect row; after: "What it does" field headed `Template
  withheld.`, effect row's base points named as not recorded, grants
  linking `/set/209`.
- `/npc/5032`, `/npc/12020` — before: no teaches field, no location field;
  after: `What this NPC teaches: unknown — …`, Location row explicit
  unknown, level/faction retained (12020 still prints Level 51 ·
  Cenarion Circle), Map link present.
- `/npc/1287` — before: prices unlabelled, no map link; after: price-source
  notice with build stamps, `Can repair: unknown`, `href="/npc/1287/map"`
  (subroute verified 200).
- `/item/19019` — before: KB range beside client numbers with no damage
  caveat; after: client section carries `Damage — the build does not carry
  the damage`.
- W1 (Wowhead side, `/item/11815` comparison) — before: Wowhead card shows
  `+12 Attack Power. (0.00% @ L60)` beside `1% chance … (Proc chance: 3%,
  2s cooldown)`; after: recorded unchanged on the Wowhead side with no
  our-code action — a fresh extract reproduces the proc half, while the
  `0.00% @ L60` figure cannot be reproduced fresh (2026-12-07 ledger
  provenance).
- Every page carrying the Moonbrook block: `<section class="comments"
  data-non-data="fictional-simulation" …>`.

## W1 — Wowhead's Hand of Justice card contradicts itself (their-side)

- **Repro:** `https://www.wowhead.com/forever/item=11815/hand-of-justice` (page scrape and tooltip HTML agree).
- **Evidence:** `+12 Attack Power. (0.00% @ L60)` beside `1% chance … (Proc chance: 3%, 2s cooldown)`.
- **Note:** not ours; recorded so the comparison is two-sided and the harness can see where Wowhead's own data is inconsistent.

**Also verified this session:** `/item/11815` in a real browser shows the Moonbrook banner, the `19.8%` drop line and the `X%` equip line; `curl` alone does not show the banner because it is rendered client-side.