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
| **repair cost** (65s 62c) | nothing | missing | **client `DurabilityCosts`** with ItemClass/SubClass and item level — computable, no borrowing |
| world drop band ("Level 40–46") | shows "191 creatures, lvl 39–47" | partly | KB |
| **drop table: per NPC, level, zone, kills seen, %, Forever New/Unchanged** | one synthetic row (`World drop`, source_id 0) | **the real gap** | community data — see below |
| **disenchant results** | nothing | missing | server-side in vanilla; community data |
| **"same models as"** | nothing | missing | **client `ItemDisplayInfo`** — group items sharing the display id |
| added in patch (`1.60.1`) | nothing | missing | KB meta / patch tables |
| screenshots, videos | nothing | out of scope for now | community |

Two of these are ours to fix with data already in hand: the **icon** (a bug) and
**repair cost** (DurabilityCosts). "Same model as" is also client-derived. Only the
drop percentages and disenchant tables need an outside source.

**Drop-table coverage is uneven, not absent.** `item_sources` holds **28,651** drop
rows across the KB, but item 868 carries exactly one synthetic row with
`source_id = 0`. So the page is not failing to render data we have — for this item we
never had it. Any plan has to say both things: fix the synthetic fallback so a page
does not claim a drop table it lacks, and improve coverage.

## Quest pages

| Wowhead block | we show | gap | source |
|---|---|---|---|
| level, requires level, side, zone | yes | — | KB |
| start/end NPC, chain (Requires / Unlocks) | yes, and richer | — | KB |
| objective text | yes | — | KB |
| **description** (flavour) | nothing | missing — neither the KB nor the merge has the key; the client quest cache does | client quest cache (`quests.enUS.json`, CC BY 4.0) |
| **completion text** (NPC speech) | nothing | missing | same |
| **gains: XP, reputation** | **yes** — a Gains table; an absent gain is named, never a zero | — | read model `r_quest_detail.xp` / `.reputation` |
| **provided items** (quest items in the log) | the turn-in items, linked, as "Quest item" | partly — the client's "(Provided)" marker is not in the read model | merge `requiredItems` |
| sharable, difficulty bands | nothing | missing — not in the read model, and not guessed | client quest cache |
| added in patch | nothing | missing | KB meta |

The XP and reputation gap was the cheapest win on the whole site and it is closed
(2026-12-04): the columns existed in the read model and the page did not draw them.
What is left on this page is all read-model work, not render work. A client quest
cache does exist on this install — the polestar 1.60.1.70450 snapshot's
`quests.enUS.json` (Efficient Games, CC BY 4.0) carries `description` on 182 of its
189 sample quests, `flags` on all 189, `rewards.reputation` on 120, `startItemId` on
59 and `itemDrops` on 4 — and none of it reaches `r_quest_detail`. That is one build
job for `wow-sync`, not a page edit.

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
client wins and the loser is recorded as stale. That is why repair cost and same-model
items are listed above as ours to fix rather than ours to borrow: the client already
knows them.
