# recipe: mine the client for quest facts

The Forever client copy at `wow-client/` is a full install: CASC `Data/`, the
product `.build.info` (`wowf`), and the account's own WDB caches under
`_forever_/Cache/WDB/enUS/`. `forge` reads all of it, so nothing here needs a
new reader — build it once and drive it:

```bash
cd wow-leveling/router/polestar/polestar/rust
cargo build --release -p forge                     # ~4 min cold
F=./target/release/forge
W=$HOME/notthott/wow-client
C=$W/_forever_/Cache/WDB/enUS
```

## What the client is good for

Measured on build 1.60.1.71139, 2026-12-04:

| Source | Command | Yield |
|---|---|---|
| Quest cache | `gamedata cache --kind quest --cache $C` | 620 records, 620 decoded — level, difficulty, multiplier, rewards |
| QuestV2 | `gamedata export --table QuestV2` | 6,614 quest ids |
| QuestXP | `gamedata export --table QuestXP` | 100 rows, the XP curve |
| QuestPOI | `gamedata export --table QuestPOIPoint` | 57 blobs / 121 points only — server-delivered, thin |
| ItemSparse | `gamedata export --table ItemSparse` | 19,377 named item rows; 89 rows in 15 TACT-encrypted chunks unreadable |
| Item | `gamedata export --table Item` | class, subclass and icon, joined to ItemSparse by id |
| creature / gameobject cache | `gamedata cache --kind all` | names, subnames, rank |
| hotfix | `gamedata hotfix --table <name>` | the server's overrides on the install's tables; the hourly sweep and its cascade are below |

Professions: the crafted item -> reagent chain, and how the profession database
is checked against it, is `profession-reagent-diff.md` beside this file.

## XP is exact, and it wins every argument

`QuestXP[QuestLevel][RewardXPDifficulty] x RewardXPMultiplier`, rounded by
`forge-data players::round_quest_xp`, reproduces the game's own quest-log reward
**20 of 20** times on the quests in hand (HermesAddon-41, 2026-12-04), with no
mismatch. Use it to price a quest, not Questie's `xpDB`.

Where it disagrees with `data/forever/quests.json` it is the database that is
wrong, and the errors cluster on dungeon and elite quests, which the DB prices at
open-world difficulty:

| id | quest | DB before | client + QuestXP (1.60.1.71139) |
|---|---|---|---|
| 4126 | Hurley Blackbreath | 5,650 | 14,800 |
| 4241 | Marshal Windsor | 5,450 | 11,450 |
| 4136 | Ribbly Screwspigot | 2,650 | 5,550 |

All three rows now carry the client's numbers, with
`client quest cache, build 1.60.1.71139` appended to their `source`.

In the 2026-12-04 build, 155 of the 620 cached quests were priced differently
from QuestieDB (386 agreed, the 61 rows a correction prices were not compared,
and 18 records carry no XP). Every one checked so far resolved in the client's
favour.

The ~3% that the game pays above the quest's base reward is a runtime bonus, not
a data error: the awarded XP included it, the cache does not. Do not chase it.

## Accepted deltas

A delta the client cannot arbitrate is filed once, not fixed from arithmetic and
not left as a permanent warning. `data/forever/quest-xp-exceptions.json` holds
one row per quest: the award, the row's value, the witnesses that were checked,
and why the gap is explainable. The reconciliation counts a listed quest under
`accepted` rather than `mismatches`, and only while both recorded numbers still
match: re-price the row, or see a build pay a different amount, and the delta
returns as a mismatch for review. The file never rewrites a row.

An exception is the honest answer only when the gap is explained and unprovable.
The gap has to be explained by the dump itself -- a turn-in at a character level
past the quest's level, a reward that is not a `QuestXP` value, a repeatable --
and the evidence has to be named in the row. Filed so far: 6624 Triage, -18.1%
(3193 against 3900), turned in by a level-51 character on a level-45 quest, one
past that dump's `questGreenRange` of 5, build 1.60.1.71139. Its `3193 / 1.03 =
3100` story was not enough to move the row: 3100 is no level-45 `QuestXP` row,
and the client cache no longer holds the quest to say otherwise.

## Item names: the client answers what the dump cannot

A dump captured at login carries equipment ids with an empty `name`, because the
client's item cache is cold at that moment: `["id"] = 271669, ["name"] = ""`.
The client's own item table answers every one of them. The import now reads it,
so a login-seed capture imports as named gear instead of `id 271669 (name
unresolved)`.

The resolver is `wow-sync/router/scripts/client_items.py`. It reads the header,
loads `ItemSparse.csv` once, and answers an id with the name, `OverallQualityID`
and `ItemLevel`, plus the class, subclass and icon joined from `Item.csv`:

```python
import client_items
item = client_items.resolve_item(271669)   # {"name": "Thendal Warrior's Shirt",
                                           #  "quality": 1, "item_level": 1, "resolved": True}
client_items.resolve_item(999999999)["name"]   # "unresolved (client)"
```

`wow_character_sync.py --dump` loads it once per run, prefers the dump's own name
when it has one, and labels a miss `unresolved (client)` in both the gear JSON
and the state report. The run manifest's `item_table` block says which build was
read and how many rows the encrypted chunks hid; each character entry carries
`gear: {items, named_by_dump, named_by_client, unresolved}`.

Any other module reads the same table through the documented CLI, never by
importing this one (`wow-chat/clientdata.py` is the worked example, and
`testing/portability.py` exempts a dispatcher that runs a neighbour's CLI and
opens nothing):

```bash
python3 client_items.py --document --id 19019
# {"ok": true, "build": "1.60.1.71139", "table": "ItemSparse", "rows": 19377,
#  "items": [{"id": 19019, "name": "Thunderfury, ...", "quality": 5, "item_level": 80,
#             "sell_price": 255355, "buy_price": 1276777, "icon_file_data_id": 135349,
#             "resolved": true}]}
```

A table that cannot be read refuses by name with exit 3 and
`{"ok": false, "refused": "client_table_unavailable", "detail": "..."}`; an id
the table has no row for is `"resolved": false` inside an `"ok": true` document.
Those two are different answers and a caller must word them differently: "the
client has no row for this id" is a fact about the item, "this host cannot read
the client's table" is a fact about the host.

Measured on the 1.60.1.71139 export, the ItemSparse row and the knowledge base
agree on all 19,377 named ids' quality and vendor price (0 disagreements), and
the client names none of the 7,500 ids the KB has no name for — so the table
adds provenance and the icon, not numbers, and it never turns a nameless KB row
into an item a visitor can ask for.

Column names, confirmed from the 1.60.1.71139 export header: ItemSparse has
`ID`, `Display_lang`, `OverallQualityID`, `ItemLevel`, `InventoryType`,
`Stackable`, `AllowableClass`, `SellPrice`, `BuyPrice`. It has **no** class,
subclass or icon column; those live in `Item.csv` (`ClassID`, `SubclassID`,
`IconFileDataID`) and are joined by id.

The export is cached where the other client-derived tables already live, keyed
by build, with `source.json` recording the product, build, source folder and the
encrypted chunks:

```
wow-sync/databases/polestar/data/sources/client-tables/<build>/ItemSparse.csv
```

A refresh writes that same directory. `forge gamedata export` is byte-stable for
a given build (verified: the re-exported 1.60.1.71139 files were identical), so
refreshing churns nothing. forge needs the WoWDBDefs checkout, which wow-sync
does not vendor — pass it through:

```bash
cd wow-sync/router/scripts
python3 client_items.py --export \
  --forge ../../../wow-leveling/router/polestar/polestar/rust/target/release/forge \
  --defs ../../../wow-leveling/router/polestar/polestar/data/sources/wowdbdefs
```

Fifteen ItemSparse BLTE chunks want TACT keys this install does not have and
read back zero-filled (89 rows in build 1.60.1.71139). Those ids are not
evidence of absence: an id the table cannot answer is `unresolved (client)`, and
a name is never reconstructed from another source. Tests:
`python3 wow-sync/router/scripts/test_client_items.py` (one hit, one miss, the
seven login-seed ids, the importer wiring).

## What the client cannot give

- **Coverage.** The quest cache is per-account and evicts: 620 of 6,268 DB quests
  (9.9%). Of the 1,526 quests the DB has no `xp` for, the cache covers 56. XP for
  the rest has to come from QuestXP plus a difficulty nobody recorded — or stay
  unrecorded.
- **Undecoded records: none left.** The nine were 97536, 96078, 4185, 94888,
  96322, 96773, 97196, 4024 and 7003, all large custom Forever quests that
  overran their record size. A quest record is the server's
  `QueryQuestInfoResponse` body verbatim, and the reader skipped two
  variable-length lists between the objectives and the nine text lengths: the
  per-objective `NumVisualEffects` ints and the conditional quest texts. A
  record carrying either one had its text lengths read at the wrong offset, so
  a correct size looked like an overrun; records with neither decoded fine,
  which is why only 9 of 620 failed. Fixed 2026-12-04 on build 1.60.1.71139;
  `rust/crates/forge-gamedata/tests/clientcache.rs` asserts the whole cache
  decodes, and skips where the client copy is absent.
- **Objective locations.** QuestPOI is nearly empty in this build. Objective and
  turn-in positions still come from the pfQuest/Questie store.
- **Encrypted rows.** Some QuestV2 BLTE chunks want TACT keys (`057DC814…` and
  four more) and read back zero-filled. Those ids are not evidence of absence.
- **Anything player-specific.** No quest log, no completed set — that is the
  dump's job.

## The work, in order

1. **The nine decode failures: fixed** (2026-12-04, build 1.60.1.71139). The
   reader skipped the per-objective visual-effect list and the conditional
   quest texts, which moved the nine text lengths. 620 of 620 records now
   decode; `rust/crates/forge-gamedata/tests/clientcache.rs` asserts it against
   the account's cache, `tests/caches.rs` covers both blocks on a synthetic
   record.
2. **XP reconciliation on import.** Done: `wow_character_sync.py` compares each
   `questTurnedIn` award against the DB on every import and writes
   `wow-sync/state/quest-xp-reconciliation-<UTC>.json`, naming every quest off
   by more than 5%. It is a report, not a gate — the import never fails on a
   mismatch and no row is rewritten from a dump. Tests:
   `wow-sync/router/scripts/test_quest_xp_reconcile.py`.
3. **Correct the proven rows.** 4126, 4241, 4136 are corrected (2026-12-04),
   each row's `source` naming the client cache build. Any row the reconciliation
   flags next is one row per observation, never a bulk rewrite: 29 of 31 checked
   turn-ins agreed with the DB within the runtime bonus.
4. **Triage the id sets.** 1,166 client ids are absent from the DB and 820 DB ids
   are absent from the client. The first set is the Forever-custom content the
   guide cannot route; the second needs a decision about removals.
5. **XP in `forge data build`: done** (2026-12-04). The build reads the quest
   cache on every run (no `--kb` needed), takes XP from the client where the
   client holds the record, and keeps QuestieDB's value where it does not. A
   build on 2026-12-04: 541 rows answered by the client (155 changed, 386
   confirmed), 4,169 of 4,710 rows with XP keep QuestieDB's value, 61 rows a
   correction priced left alone, 18 cached records with no XP (no QuestXP row
   for their level/difficulty). Every client-answered row carries
   `client quest cache, build 1.60.1.71139` in its `source`, and `meta.json`
   counts them (`questXpFromClient`, `questXpFromClientChanged`,
   `questXpFromClientKept`, `questXpFlagged`, `questXpCorrected`,
   `questXpClientBuild`).

   Two kinds of row never move: the ones a correction prices (ours outranks the
   client) and the ones the XP reconciliation flags (`--reconciliation FILE`,
   default the newest `wow-sync/state/quest-xp-reconciliation-*.json` beside the
   checkout). A flagged row keeps its value, gets no client provenance, and the
   build names it in the warnings: 4126 with a sandbox report saying it was
   flagged stayed at 5,650, the other 540 rows still moved. The client is read
   by default; `--no-client` leaves QuestieDB answering every row.

## The hotfix sweep

A hotfix changes the server's numbers with no client build behind it, so a build
watch on `.build.info` cannot see one and the site keeps quoting the shipped
value. `router/scripts/hotfix_sweep.py` is the clock that read was missing:

```bash
python3 wow-sync/router/scripts/hotfix_sweep.py --if-due 3600
```

The tick registers that one line wherever the other refresh jobs live (the
`wow-kb-refresh` family); this script owns no scheduler, no loop and no daemon.
`--if-due` is the whole cadence: the tick may call it every minute and one run an
hour does the forge work.

It runs `forge gamedata hotfix --table T --status all` and `gamedata export
--table T` for ItemSparse, QuestXP, QuestV2, Spell and Creature, gives every row
one of three verdicts, and writes
`wow-sync/databases/hotfix/<build>-<cache sha256[:12]>/<table>.json` **only** when
something differs. A silent run writes nothing and exits 0. Measured on
1.60.1.71139: five tables in about 2.6 s, so the hourly gate is cheap; set
`--if-due 14400` if a slower forge build makes the five exports hurt.

The verdicts never merge: `server_wins` is a row whose value moved (or that the
server deleted), `install_only` is an id the install holds and the cache does not
carry — coverage, not a change — and `unreadable` is a row the server withheld or
that did not decode. An unreadable row is never a zero and never silence.

The cascade map (`router/data/hotfix-cascade.json`) answers, per changed field,
which read-model tables and which capability rows read it. That is the question a
hotfix raises and the one no run-time grep answers. A field with no consumer is
reported as `unmapped_fields`, never dropped; `test_hotfix_sweep.py` fails when a
reader or column the map names has moved.

Downstream, the install-derived copy gets a `.hotfix-stale.json` sidecar when this
tree holds a build-keyed export, the ledger lands in
`wow-sync/state/hotfix-stale.json`, and only the affected read-model groups are
rebuilt through `wow_read_build.py --tables items|npcs|quests`. The install is
read-only evidence: the sweep never writes a hotfix into it.

Exit codes: `0` nothing to report, `10` findings written, `20` the inputs could
not answer (no cache, no definitions, no forge), `2` usage.

## Rules

- Read the install, never the game. This box does not run the client.
- One observation per row. A single dump proves one quest's reward; it does not
  license a sweep of 6,268.
- Report the conflict and leave the row unresolved rather than filling from
  memory, the same rule as `wow-sync/AGENTS.md`.
- The cache is dated by its build string; say which build a number came from.
