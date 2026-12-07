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

Every defect below is mapped individually: status against Wowhead on the
page, fix route, and the before/after evidence. This is the second pass
(after Dwight's re-torture, deleg_271610cd, which found the unanimous
explicit-unknown fix still shipping the classes behind it): each mechanism
was re-rendered from the pinned databases (read model built
2026-12-05T18:03:37Z, KB/client build 1.60.1.71139, pinned client dump and
map cache from the main checkout) and the checks quoted are that render,
not the fixture. Counts quoted as re-queried 2026-12-07 from
`wow_forever.db` / `client_items.sqlite3`. Gate evidence is quoted in the
PR body. `testing/site_gates.py`'s `wowhead-upgrade` case holds every
mechanism below on recorded rows plus a scan over every fixture item's
effect text.

| ID | Status | Route |
|---|---|---|
| D1 | BEATS (class-wide explicit unknowns + KB-only label) | `wow-site/view.py` `_item_effects_text`/`_replace_client_tokens`: every unresolved placeholder class in KB effect/use text — `X% chance`, `Restores X health\|mana` (209 KB items), `$@spelldescNNN` (431 KB items), bare `X`, generic `$…` client tokens — renders as explicit not-recorded wording, with `a`/`an` re-agreed ("has an unknown chance", `/item/14557`, where the first pass printed "a unknown chance"). Effects with no client row are labelled beside the card ("Effects unverified against the client", `/item/11815`). Before: `Equip: X% chance…` shipped verbatim. After: `/item/117` "Restores an unknown amount of health over 18 sec"; `/item/724` "(spell description not recorded in this build)" for both tokens. |
| D2 | BEATS (requirement/reagents resolved from our KB; drop unknown names its sources) | `wow-site/search.py` `learned_recipe` joins item 273112's Learn sentence ("Craft an Alchemy Laboratory.") to `db2_spells.description` and takes recipe spell 1263078 from `recipes`/`recipe_reagents`: the page prints `Requirement: Alchemy (300)` and `Reagents: Lich's Index Finger, Crystal Vial, Dreamfoil x2` — Wowhead's values, now sourced from our own KB rows. Acquisition/Drop stay explicit unknowns naming the searched sources (KB `item_sources`; the pinned client dump, which carries no loot table). NPC drop lists carry a coverage admission (recorded count, partial-index warning), so Ras Frostwhisper's missing Blueprint is a named gap. Before: only the unverified-source notice. After (`/item/273112`): the joined requirement/reagents, with `Drop: unknown — … pinned client dump carries no loot table …`. |
| D3 | BEATS (canonical twin linked; bonus lines deduped) | `wow-site/search.py` `canonical_set` matches sets by name to the twin whose pieces are named: `/set/2146` prints a linked notice naming `/set/209 (Battlegear of Might)` as the canonical surface beside its explicit piece unknowns (`item 288887 — name not recorded in this build`, unlinked). Spell pages dedupe identical grant lines (`_deduped_grants`): `/spell/21838` draws "Granted by item sets (1)" — Battlegear of Might, 5 pieces, once, linking `/set/209` — where duplicate sets 209+2146 previously printed the line twice. `/set/209` itself links nowhere. |
| D4 | EQUALS (explicit per-cell unknown; a recorded name draws whenever one exists) | `view.py` `_effect_type_cell`: the effect-type cell renders `Name (code N)` when the row carries a name, else `code N not recorded in this build` — never a bare `6`. This build's pinned client spell data carries no effect-type names (the client-tables index lists `SpellEffectNames` columns and a row count, but no name values ship in the pinned tree, and the KB has no enum-name table), so the named-absence branch is the honest render here; base points keep theirs, and the description field keeps its `Template withheld.` heading. Before: raw `0 6 0`. After (`/spell/21838`): `0 \| code 6 not recorded in this build \| not recorded in this build`. |
| D5 | EQUALS (explicit unknowns stand unwired; map linked only when built) | `view.py` `_npc_teaches_block` draws the trainer-services shape (`name`/`rank`/`levelRequired`/`costCopper`) from the document's `trainer_services` field, which `search.trainer_services` fills from a KB trainer table when one exists — this build's KB has none, so the explicit unknown stands, now stamped with the KB meta. The Map row links `/npc/<id>/map` only when the host cache holds a built chart for the creature (`map_cache` pins with frames; `/npc/1287` links, `/npc/5032` and `/npc/12020` print "not built — the pinned world dump records no spawn for this creature" with no hollow link). Level/faction retained (`/npc/12020`: Level 51 · Cenarion Circle) where Wowhead prints only the type. |
| D7 | BEATS (plain-text marker immediately before the comments) | In addition to `is_data: false`/`data_status: "non-data"` in the block document and `data-non-data="fictional-simulation"` on the `<section>`, `server._render_page` prints a visible plain-text notice block immediately before the comments — "NON-DATA: fictional simulation — nothing in the comments below is game data." — and the block carries the same words in its `marker` field. A tag-stripping scrape meets the marker before a single comment body; the attribute alone would not survive. Before: attribute-only. After (every comment page): the marker line directly above the section. |
| D8 | BEATS (both values on-page in both client modes) | `view.py` `_damage_note` rides the damage line on the item card itself — drawn in resolved, unknown and unavailable client modes alike — printing ours `82 - 153 Damage` (knowledge base) against Wowhead Forever `44 - 115` (2026-12-07 ledger) and stating the pinned client build carries no damage column. The claim was re-verified 2026-12-07 against `client_items.sqlite3` (see register). The client section's Damage row now draws only on weapons (`_is_weapon`): `/item/273112` (a Recipe) carries no Damage row in any mode. Before: the caveat lived only in the resolved client branch, and every resolved item drew a Damage row. |
| D9 | BEATS (stamp-headed list, fully adjudicated) | The vendor list head prints the KB stamp from the KB's own `meta` (`reference_index_build`/`reference_index_generated_at` via `search.kb_meta` — never "unrecorded" while the stamp exists) before any price is read. `server._vendor_verification` checks every row's KB `buy_price_copper` against the pinned client dump's `buy_price` through the documented client CLI: all 33 Marda Weller rows match, so `/npc/1287` prints "all 33 vendor prices on this list match the pinned client dump's buy_price (client build 1.60.1.71139) — verified row by row"; any lesser result prints its exact count instead of a claim. Can repair stays an explicit unknown naming the searched sources (KB creature row and pinned dump carry no repair flag in this build). Before: prices labelled only after the list, adjudicated on one sampled row. |
| W1 | OUT-WOWHEAD-SIDE (recorded; no our-code action) | Wowhead's own Hand of Justice card contradicts itself. Evidence: Dwight's fresh extract reproduces the proc half (`1% chance … (Proc chance: 3%, 2s cooldown)`), while the `(0.00% @ L60)` figure cannot be reproduced fresh; that figure's provenance is the 2026-12-07 ledger. |

### Divergence register (Cubert A3: both values, sources and ages; never a silent pick)

- **D8 Thunderfury (19019) damage.** Ours: `82 - 153 Damage · Speed 1.90` from the
  knowledge base (`items.min_damage/max_damage`, KB build 1.60.1.71139, read
  model built 2026-12-05T18:03:37Z). Pinned client dump re-checked
  2026-12-07 (`client-tables/1.60.1.71139/client_items.sqlite3`): `meta.build`
  is `1.60.1.71139` and the `items` columns are `id, name, quality,
  item_level, inventory_type, stackable, allowable_class, sell_price,
  buy_price, class_id, subclass_id, icon_file_data_id` — **no damage, speed
  or armor column exists** (row 19019's `buy_price`/`sell_price` agree with
  the KB's), so the pinned client cannot adjudicate this field (consistent
  with `docs/data-precedence.md`, `item.damage`: "ItemDamage … not in this
  export"). Wowhead Forever: `44 - 115` per the 2026-12-07 ledger above;
  Dwight's fresh extract was truncated, so that value is cited as ledger
  provenance, not re-verified. **Status: PRINTED-UNVERIFIED, both values
  on-page** — the card's damage line now carries the adjacent note (ours
  82-153 vs Wowhead 44-115, neither client-verified) in resolved, unknown
  and unavailable client modes alike.
- **D9 Marda Weller (1287) vendor prices.** Ours: `items.buy_price_copper`
  (Battle Axe 9784c, Cutlass 2023c; KB build 1.60.1.71139, reference index
  generated 2026-12-01T17:00:21+00:00). **All 33 rows checked 2026-12-07**
  against the pinned client dump's `buy_price` (`client_items.sqlite3`):
  **33/33 agree** (9784c Battle Axe included), so the printed prices are
  the pinned client's, and the page now claims exactly that — computed
  per request by `server._vendor_verification`, which prints the
  all-rows claim only when checked == matched == list length and the
  exact count otherwise. Wowhead Forever's Battle Axe figure arrives as
  stripped coin spans (`1 3 60`); whether that is 13s 60c or 1g 3s 60c is
  ambiguous in the scrape, so it stays registered **unconverted and
  unverified**, not re-converted silently. Can repair: no flag exists in
  the KB `npcs` row (columns id…faction) or the pinned dump (no NPC
  table); the page keeps the explicit unknown naming both.
- **D1 placeholder class (11815 and kin).** Ours: every unresolved class in
  KB `effects` now renders as explicit not-recorded wording — `X% chance`
  (4 KB items carry it), `Restores X health/mana` (209 KB items, re-queried
  2026-12-07), `$@spelldescNNN` tokens (431 KB items carry them), bare `X`
  amounts/counts and generic `$…` client tokens — with `a`/`an` re-agreed.
  Hand of Justice keeps `+20 Attack Power` in its KB text; Wowhead Forever
  (ledger 2026-12-07) prints `1% chance … (Proc chance: 3%, 2s cooldown)`
  and `+12 Attack Power`. The pinned client dump has no `items` row for
  11815 or 14557 (checked 2026-12-07), so neither proc nor AP is
  adjudicated. **Status: PRINTED-UNVERIFIED** for both numbers; the page
  now labels the card's effects "Effects unverified against the client"
  beside the card itself, and the proc as an unknown chance.
- **D2 Blueprint: Alchemy Laboratory (273112).** Requirement/reagents are
  now **resolved from our own KB**: `recipes` spell 1263078 (Alchemy, skill
  tier 300, build 1.60.1.71139, generated 2026-12-01T17:00:21+00:00) joined
  by the taught spell's `db2_spells.description`, with reagents Lich's
  Index Finger ×1, Crystal Vial ×1, Dreamfoil ×2 (`recipe_reagents` slots
  0–2) — the same values Wowhead prints, sourced here instead of adopted.
  Drop stays **explicit unknown**: searched 2026-12-07 — KB `item_sources`
  holds no row for 273112 and Ras Frostwhisper's (10508) 14 recorded drop
  rows none of them this item; the pinned client dump's tables are
  `icon`/`items`/`meta`/`models` (no loot table). Wowhead's Ras
  Frostwhisper 3.40% (203 of 5,972, 2026-12-07 ledger) remains registered
  here, not adopted on-page; `/npc/10508`'s list carries the partial-index
  coverage admission so the gap is named where it is looked for.

### Before / after (live repro renders, 2026-12-07)

- `/item/11815` — before: `Equip: X% chance on Melee hit…`; after: no `X%`
  anywhere on the page (comments included), `unknown chance` in the equip
  line, and "Effects unverified against the client" beside the card.
  `/item/14557` — before: "a unknown chance" (first-pass grammar break);
  after: "has an unknown chance of increasing…". `/item/117`, `/item/159` —
  "Restores an unknown amount of health/mana over 18 sec". `/item/724` —
  "(spell description not recorded in this build)" in place of both
  `$@spelldesc` tokens, the well-fed sentence intact.
- `/item/273112` — before: only the unverified-source notice (first pass:
  four unknowns); after: `Requirement: Alchemy (300) — learned recipe spell
  1263078. Reagents: Lich's Index Finger, Crystal Vial, Dreamfoil x2 …`
  from the joined KB recipe row, with Acquisition/Drop explicit unknowns
  naming the searched sources (KB `item_sources`; pinned client dump —
  no loot table).
- `/set/2146` — before: `item 288887 (unnamed in this database)` rows;
  after: `item 288887 — name not recorded in this build`, unlinked, with
  the unnamed-count notice plus a linked canonical-surface notice naming
  `/set/209 (Battlegear of Might)`. `/set/209` unchanged, fully named, and
  links nowhere.
- `/spell/21838` — before: template notice as a bare notice and a raw
  `0 6 0` effect row, the Battlegear line printed twice; after: "What it
  does" field headed `Template withheld.`, effect row `0 | code 6 not
  recorded in this build | not recorded in this build`, and "Granted by
  item sets (1)" — the identical bonus line drawn once, linking `/set/209`.
- `/npc/5032`, `/npc/12020` — before: no teaches field, no location field;
  after: `What this NPC teaches: unknown — …` (KB meta stamp named; the
  trainer-services shape is wired for any KB that carries the table),
  Location row explicit unknown, level/faction retained (12020 still
  prints Level 51 · Cenarion Circle), and Map row "not built — the pinned
  world dump records no spawn for this creature" with no link. `/npc/10508`
  — after: `Drops (14)` plus "Drops coverage: these 14 rows are the drops
  recorded … that index is partial, so an item absent from this list is
  not proof this NPC does not drop it." `/npc/1287` — Map row links its
  built chart (1 framed spawn in the host cache).
- `/npc/1287` — before: prices unlabelled after the list, one sampled row
  adjudicated; after, at the head of the vendor list: "Vendor prices are
  the knowledge base's buy_price_copper for each item (knowledge base build
  1.60.1.71139, reference index generated 2026-12-01T17:00:21+00:00)" and
  "Price check: all 33 vendor prices on this list match the pinned client
  dump's buy_price (client build 1.60.1.71139) — verified row by row",
  then `Can repair: unknown — …` naming both searched sources.
- `/item/19019` — before: KB range beside client numbers with the caveat
  only inside the resolved client branch; after: the damage line itself
  carries "Damage unverified: ours 82 - 153 Damage (knowledge base) vs
  44 - 115 (Wowhead Forever (2026-12-07 ledger)); the pinned client build
  carries no damage column, so neither range is client-verified here" —
  in resolved, unknown and unavailable modes alike. `/item/273112` after:
  no Damage row anywhere (non-weapon).
- W1 (Wowhead side, `/item/11815` comparison) — before: Wowhead card shows
  `+12 Attack Power. (0.00% @ L60)` beside `1% chance … (Proc chance: 3%,
  2s cooldown)`; after: recorded unchanged on the Wowhead side with no
  our-code action — a fresh extract reproduces the proc half, while the
  `0.00% @ L60` figure cannot be reproduced fresh (2026-12-07 ledger
  provenance).
- Every page carrying the Moonbrook block: the plain-text notice
  "NON-DATA: fictional simulation — nothing in the comments below is game
  data." immediately before `<section class="comments"
  data-non-data="fictional-simulation" …>`, so a tag-stripped scrape
  carries the marker with the comments.

## W1 — Wowhead's Hand of Justice card contradicts itself (their-side)

- **Repro:** `https://www.wowhead.com/forever/item=11815/hand-of-justice` (page scrape and tooltip HTML agree).
- **Evidence:** `+12 Attack Power. (0.00% @ L60)` beside `1% chance … (Proc chance: 3%, 2s cooldown)`.
- **Note:** not ours; recorded so the comparison is two-sided and the harness can see where Wowhead's own data is inconsistent.

**Also verified this session:** `/item/11815` in a real browser shows the Moonbrook banner, the `19.8%` drop line and the `X%` equip line; `curl` alone does not show the banner because it is rendered client-side.