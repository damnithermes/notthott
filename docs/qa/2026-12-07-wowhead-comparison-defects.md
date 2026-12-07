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

## W1 — Wowhead's Hand of Justice card contradicts itself (their-side)

- **Repro:** `https://www.wowhead.com/forever/item=11815/hand-of-justice` (page scrape and tooltip HTML agree).
- **Evidence:** `+12 Attack Power. (0.00% @ L60)` beside `1% chance … (Proc chance: 3%, 2s cooldown)`.
- **Note:** not ours; recorded so the comparison is two-sided and the harness can see where Wowhead's own data is inconsistent.

**Also verified this session:** `/item/11815` in a real browser shows the Moonbrook banner, the `19.8%` drop line and the `X%` equip line; `curl` alone does not show the banner because it is rendered client-side.