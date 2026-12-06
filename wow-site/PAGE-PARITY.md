# Page parity: what Wowhead shows that we do not

Reference: the same item and quest on both sites, plus the page types we have no
equivalent for. Wowhead is the yardstick for *what a database page should carry*, not
a source we may copy wholesale.

Compared 2026-12-04 against
`https://www.wowhead.com/forever/item=868/ardent-custodian` and
`https://www.wowhead.com/forever/quest=2/sharptalons-claw`.

## Item pages

| Wowhead block | we show | gap | where the data comes from |
|---|---|---|---|
| tooltip: quality, binds, slot, ilvl, damage/speed/dps, armour, durability, req level, equip line, sell price | yes | — | client `Item` table + KB |
| **icon** | yes — but only when the server can see the cache | **was my preview, not the site** | client, already in hand |
| **repair cost** (65s 62c) | nothing | **blocked — the cost tables ship with the client, the durability does not** | client `DurabilityCosts` × `DurabilityQuality` × per-item max durability; the first two are ours, the third is not in this build |
| world drop band ("Level 40–46") | shows "191 creatures, lvl 39–47" | partly | KB |
| **drop table: per NPC, level, zone, kills seen, %, Forever New/Unchanged** | the summary sentence; a single surviving row stated as a sentence ("Brontus drops it, at level 27, in The Barrens…") and the table only from two rows up; a synthesized-aggregate notice when the only row is `source_id = 0`, and an **unverified** provenance notice when no row exists | **coverage, not shape** — the fake single-row table is gone | community data — see below |
| **disenchant results** | nothing | missing | server-side in vanilla; community data |
| **"same models as"** | **yes** — "Same model as (N)", capped at 12 and narrowed to KB-known items | — | client `ItemModifiedAppearance` → `ItemAppearance` → `ItemDisplayInfo` |
| added in patch (`1.60.1`) | nothing | not provable from one build | KB meta carries one build and no per-item provenance |
| screenshots, videos | nothing | out of scope for now | community |

The **icon** was a bug and is fixed. **"Same model as"** is client-derived and now
ships: `ItemModifiedAppearance` → `ItemAppearance` → `ItemDisplayInfo`, grouped per
display id, capped at 12, narrowed to items the KB knows. **Repair cost** turned out
to need a column this build does not carry; see below. Only the drop percentages and
disenchant tables need an outside source.

**Drop-table coverage is uneven, not absent.** `item_sources` holds **28,651** drop
rows across the KB, but item 868 carries exactly one synthetic row with
`source_id = 0`. So the page is not failing to render data we have — for this item we
never had it. The page no longer draws that row as a table: a `source_id = 0` row is
counted and named as a synthesized aggregate, and the same rule keeps it out of the
Archive's `drop_npc` fact, where it had been turning a category ("World drop") into a
creature that comments could kill.

An item with **no row at all** is the other case, and the page now says only what the
table can support. It calls the source **unverified**, names the `item_sources` index
it checked with the read model's `built_at` and the KB's build stamp from `meta`, and
says an absent row in a sampled index is a coverage gap, not evidence about the item.
The gap is measured, not assumed: the KB's loot builder drops every quest-only loot
row, so 2,287 of 2,837 quest-objective items have no usable source row and 1,035 of
those carry sources in a dataset this repository pins (t_bcbc8fbd). Item 20028
(Glittering Dust) is the live example. Any plan still has to improve coverage, starting
with the fill card.

## Repair cost: the formula is known, one input is missing

The cost is computable from the client — almost:

```
repair = floor(DurabilityCosts[min(item_level, 100)][class/subclass]
               × max_durability
               × DurabilityQuality[2 × quality + 2])
```

`DurabilityCosts` (100 rows, `WeaponSubClassCost_0..20`, `ArmorSubClassCost_0..7`) and
`DurabilityQuality` (18 rows; the quality factor is `Data[2q+2]`, 0.6 poor to 3.0
legendary) are both in build 1.60.1.71139 and both export cleanly. The formula is
verified against five live Forever pages, exact to the copper: 868 (25 × 105 × 2.5 =
6,562), Thunderfury (37,125), Lucky Fishing Hat (720), Thorium Leggings (4,675), Worn
Greatsword (28), and Bloodsail Admiral's Hat, where subclass 0 has no row and the page
shows nothing — which is the behaviour we want anyway.

**`max_durability` is not in this build.** `Item` (layout 9A2A4834) and `ItemSparse`
(6FCC3191) carry no such column, `gamedata list` shows only the two durability tables,
the KB has no durability field, and durability is per item rather than a rule of
(class, subclass, inventory type, quality) — from 43 addon dumps, (4,1,7) alone yields
{25, 50, 55}. It is server-side item data, the same bucket as the loot percentages.

So repair cost stays out until one of these is chosen: a licensed server-side item
dump, first-party durability from the addon (equipped items only, and never 868), or
dropping the row from parity. The page must not print a number it cannot prove.

## Quest pages

| Wowhead block | we show | gap | source |
|---|---|---|---|
| level, requires level, side, zone (the place: `end_where`/`start_where` where the QuestSort `zone` is a category), quest category | yes | — | KB |
| start/end NPC, chain (Requires / Unlocks) | yes, and richer | — | KB |
| objective text | yes | — | KB |
| **description** (flavour) | **yes** — when the client cache has one (2,740 of 2,966 quests) | — | client quest cache `quests.enUS.json` (CC BY 4.0), mined into `quest-facts.json` |
| **completion text** (NPC speech) | only where it exists — 9 of 2,966 carry one | sparse data, not a missing column | same; who turned the quest in is nowhere in the cache |
| **gains: XP, reputation** | **yes** — a Gains table; an absent gain is named, never a zero | — | read model `r_quest_detail.xp` / `.reputation` |
| **provided items** (quest items in the log) | **yes** — the turn-in items as "Quest item", and the client's "(Provided)" marker on the ones the quest hands over | — | merge `requiredItems` + client `quest-facts.json` |
| sharable, difficulty bands | **yes** — Quick Facts: Sharable from flag bit 3 (`0x8`), and the red/orange/yellow/green/gray band from the quest level | — | client `flags`, `quest_level` |
| added in patch | nothing | not provable from one build | KB meta |

The page's render-side gap (XP and reputation) closed on 2026-12-04, and the
read-model gap closed behind it the same day: `wow-sync/router/scripts/quest_client_facts.py`
mines the polestar 1.60.1.70450 client cache (Efficient Games, CC BY 4.0) into
`quest-facts.json` — 2,966 quests, 2,740 descriptions, 9 completion texts, 549 with
provided items, flags on all of them — and `wow_read_build.py` puts them on
`r_quest_detail`. Where the client's `objectivesText` disagrees with the merge's
wording the client wins and the loser is kept in `stale`, which the page names.

Completion text stays sparse for an honest reason: a client cache carries the
NPC's speech only when it is separate from the objective, and it records no
turn-in NPC, so 218 quests out of 6,268 is the whole truth available. The page
draws the block only where the column is set.

**Coverage, measured (2026-12-04).** The index ranks three kinds of source and
picks per field. `client/1.60.1.71139` is the installed game client's own
`questcache.wdb` (620 records, all decodable); `snapshot/*` are twelve Efficient
Games quest-cache captures (the largest, 1.60.1.70450, is 2,966 records; the
whole union adds 30 rows beyond it); `server/TDB_full_world_forever_2026_10_14.sql`
is the Forever world database dump, a third-party export of the server's table.

| stage | rows of 6,268 |
|---|---|
| EG 70450 alone (what shipped first) | 2,928 — 46.7% |
| + the installed client | 3,367 |
| + all twelve snapshots | 3,397 |
| + the world dump | **4,735 — 75.6%** |

The installed client outranks every snapshot and the dump; the dump outranks
nothing and is named on the page as the third-party export it is. Where they
disagree the winner is drawn and the loser goes to `stale`, which the page
quotes. After all three, 1,533 quests still have no record anywhere — 618 are in
the dump with every text column empty (the game itself holds no prose for them)
and 915 are not in it at all (custom and removed ids).

Questie cannot help: `Types/Quest.t.lua` declares `objectivesText` and
`questFlags` but no description field, so the merge dropped nothing.

## Page types we do not have

| Wowhead page | us | value |
|---|---|---|
| **NPC** (`/npc/{id}`) | **404** | high — an NPC page carries location, level, faction, loot, vendor stock, quests given and gossip. It is the other half of every item and quest link |
| item set | none | medium — sets are a 2006 wardrobe staple |
| spell / ability | none | medium — profession pages already resolve spell ids |
| zone | none | medium — we have zone strings everywhere and no page to land on |
| object / container | none (only as rows in item sources) | low |

Pages we have that Wowhead does not, and which are the reason this site exists: the
leveling chain, turn-in routing, the character drafted guide, the auction plan, flips,
profession economics, the flip scan and vendor watch. Those need no parity work — they
need owners.

## The drop-table problem

Loot percentages are **community-collected**. In vanilla they are server-side: the
client ships no loot table, so the numbers cannot come from our install at all.

Options, in order of legal comfort:

1. **CMaNGOS / other GPL server databases** — the loot templates are GPL-3.0 and
   redistributable with attribution. Covers vanilla creatures; **will not cover
   Forever-only content** (the Twilight Grunt and Krol'dok mobs on the reference page
   are exactly that).
2. **Our own collection** — the addon already reads the client; a `/notthott` loot
   log would produce first-party drop samples over time. Slow, but unimpeachable, and
   it is the only route that produces Forever-specific numbers.
3. **Wowhead** — the actual source of the numbers people expect. Their terms do not
   permit wholesale copying, and the site is WAF-blocked from this network already.
   Asking for permission or an API arrangement is a conversation, not a build step.

Nothing in this document should be read as licence to scrape Wowhead.

**And the order is not a preference.** `AGENTS.md` carries the standing rule: the
installed game files come first — the client's own DB2 tables, or a value an addon
dump proves from the running game — ahead of the API, Wowhead, saved pages, the KB and
any dated snapshot. Quest XP, item stats, vendor prices and icons have each been
corrected from client tables or dumps after the KB disagreed. Where they conflict the
client wins and the loser is recorded as stale. That is why same-model items and the
appearance tables are listed above as ours to fix rather than ours to borrow: the
client already knows them. Repair cost is the exception — the client knows the price
side of it and not the durability, so it stays unrendered rather than estimated.
