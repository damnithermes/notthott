# Triage: the QuestV2 id sets

Measured 2026-12-04 against client build **1.60.1.71139** (`wowf`,
`~/notthott/wow-client`). Report only: nothing in the databases was changed on
this card.

## Headline

| set | ids | source |
|---|---:|---|
| `forge gamedata export --table QuestV2` | **6,614** | client CASC, this build |
| `data/forever/quests.json` (pfQuest + questie-forever merge) | **6,268** | polestar data |
| `wow_forever.db` quests (gBlaku KB) | **4,244** | vendor DB |
| client-only (in QuestV2, not in quests.json) | **1,166** | |
| quests.json-only (in the guide data, not in QuestV2) | **820** | |
| client-only vs the KB | 3,079 | |
| KB-only vs the client | 709 | |

The KB is a **strict subset** of quests.json: 0 KB quest ids are absent from
quests.json, and **2,024** quests.json quests are absent from the KB. That
subset relationship matters more than the client diff — see "The gap that
actually costs the guide".

## Coverage by id band

| band | client ids | in quests.json | missing | % missing |
|---|---:|---:|---:|---:|
| 1–9,999 | 3,756 | 3,677 | 79 | 2.1% |
| 10,000–59,999 | 1 | 0 | 1 | 100% |
| 60,000–72,999 | 33 | 9 | 24 | 72.7% |
| 73,000–79,999 | 229 | 83 | 146 | 63.8% |
| 80,000–84,999 | 472 | 171 | 301 | 63.8% |
| 85,000–89,999 | 367 | 62 | 305 | 83.1% |
| 90,000–92,999 | 305 | 236 | 69 | 22.6% |
| 93,000–95,999 | 725 | 627 | 98 | 13.5% |
| 96,000–97,999 | 483 | 376 | 107 | 22.2% |
| 98,000–99,999 | 243 | 207 | 36 | 14.8% |

Coverage is near-total below 10k and patchy above 73k. Note that the Forever
custom band is *not* one block: quests.json already knows customs at 84213 and
93848, so the band alone cannot tell a custom from a dead row.

## The client-only set: 1,166

Names for these ids are not in the client (QuestV2 carries only `ID`,
`UniqueBitFlag`, `UiQuestDetailsThemeID`; `QuestV2CliTask` is empty in this
install, and there is no `DBCache.bin` under `_forever_/Cache/ADB`). The only
local naming authority left is the server DB dump
`TDB_full_forever_2026_10_14.7z` (`quest_template`, 48,801 rows, from
`advocaite/TrinityCore` branch `forever` — the same TDB family the forge
fixtures reference).

**82 of the 1,166 have a server-side row.** Their titles split cleanly:

| class | ids | note |
|---|---:|---|
| `<UNUSED>` | 34 | 612, 807, 820, 988, 989, 1662–1664, 2020, 2058, 2059, 3023, 3530, 3531, 3623, 3624, 5303, 5304, 5664–5667, 5681–5684, 5694–5697, 6202, 8247, 8248, 8571 |
| `<NYI>` | 29 | 1290–1292, 1298, 1397, 1443, 1533, 1537, 1538, 3910, 4541, 5653, 5668, 5685, 5688–5690, 5698–5703, 5710–5712, 6003, 7384, 7741 |
| `<TXT>`, 5 of them `[DEPRECATED]` | 6 | 6702, 6704, 6706, 6708, 6710 (instance-map placeholders), 9031 |
| explicit test rows | 4 | 2018 "Rokar's Test", 7869, 7870 "test quest… do not use", 8230 "Collin's Test Quest" |
| **named** | **9** | 2000 Rokar Bladeshadow, 2019 Tools of the Trade, 6843 Da Foo, 7522 Examine the Vessel, 7561 Rise, Thunderfury!, 7702 Kill 'Em With Sleep Deprivation, 96340–96342 "Legacy Reward: …" (Spectral Bear cub / tabard / reins) |

So 73 of the 82 are placeholder, deprecated or test rows; 9 carry a real title,
and three of those nine (96340–96342) are auto-granted reward quests, not
content with a giver. None of the nine has a creature or gameobject starter in
the TDB, so importing them alone would create pages nobody can route.

**The remaining 1,084 appear in no local source at all** — not in the TDB
`quest_template`, not in the KB, not in quests.json, and not in the account's
quest cache. They are not scattered noise: they arrive in contiguous runs
(83935–83988 is 54 ids long, 85604–85641 is 38), which looks like wholesale
table regions rather than hand-made customs. Distribution: 24 in 60k–72k, 146
in 73k–79k, 301 in 80k–84k, 305 in 85k–89k, 307 at 90k+, one at 55,296.

## The 820 quests.json-only ids are not evidence of removals

- **769 of the 820 still have a TDB `quest_template` row** — the server still
  defines them; only the client's QuestV2 export lacks the id.
- **6 of them are ids the client's own quest cache holds**, so the export is
  demonstrably incomplete: 2881 Troll Necklace Bounty, 2882 Cuergo's Gold, 3483
  Signal for Pickup, 3502 One Draenei's Junk…, 93162 Head of the Obliterator,
  96246 Blackmaw Pouches. The first four are also in the KB; the last two are
  not.
- The export itself reports **92 records it could not read**: 5 BLTE sections
  want TACT keys (`057DC814…`, `3146BA4C…`, `39862674…`, `630ED39C…`,
  `DA0E7785…`) and read back zero-filled — 10 + 1 + 1 + 1 + 79 records skipped.

Conclusion: the 820 must not be counted as drops, deprecation or removals. An id
missing from the export is not evidence the id does not exist, and the six
cache-confirmed ids prove the export loses real, playable quests. The 51 ids
absent from both the export and the TDB are the only candidates for "gone":
4 pfQuest classics (6000, 7478–7480) and 47 questie-forever customs (78270,
80001, 86747, 91736, 91899–91902 …), and any of them would still need a live
check.

## The task's premise needs correcting

96335 is **not** client-only. "The Man in the Iron Chains" is in quests.json
(level 53, objective Ornate Shackle Key) and in the client export; what it lacks
is a KB row. Same for the two corpus quests on `t_3d0e4a1d`:

| id | title | in QuestV2 | in quests.json | in KB | in TDB |
|---|---|---|---|---|---|
| 96335 | The Man in the Iron Chains | yes | yes | no | no |
| 84213 | Rift Away | yes | yes | no | no |
| 93848 | Work Well Done | yes | yes | no | no |

The client already answers `t_3d0e4a1d`. Both ids exist with real data in
quests.json and in the client; the KB does not carry them, and the read model
builds `r_quests` from the KB only while quests.json only fills
`r_quest_objectives` / `r_quest_detail` (`wow-sync/router/scripts/wow_read_build.py`,
`_load_quests`). Confirmed in the built DB: `r_quests` has 0 rows for 84213,
93848 and 96335, while `r_quest_detail` has 1 row each. The fix is a KB/read
model import, not a re-source and not a hand-add.

## The gap that actually costs the guide: 2,024

quests.json minus KB, measured:

| bucket | count |
|---|---:|
| total quests.json quests missing from the KB | 2,024 |
| of those, placeholder/deprecated/test titles | 126 |
| of those, a real title | **1,898** |
| …with a start giver (npc/object/item) | 1,780 |
| …with objectives | 1,236 |
| …in the 90k+ custom band | 1,492 |

Every one of the 2,024 carries a title, so no page would print a bare id. This
is 1,898 quests the guide cannot serve today, of which the overwhelming majority
is Forever custom content — and it is all already on disk.

## Recommendation

1. **Add nothing from the 1,084 unnamed client ids.** They have no title in any
   source we hold; a sweep would publish 1,084 stub pages and call it coverage.
   The honest state is "client table rows we cannot name", and the band data
   says they are contiguous imported regions, not customs. Before any decision,
   verify a sample in game (five ids from 83935–83988 and five from 85604–85641)
   and record what the quest log says.
2. **Import the 2,024 quests.json quests into the read model** (KB row or a
   documented second source with its own stamp, the way objectives already are).
   This is the change that closes C07/C12 and gives 96335 a route. Scope for a
   follow-up card: 1,898 real rows, 1,492 of them custom-band, with 1,780
   routable givers already known.
3. **Keep the 73 placeholder/deprecated/test ids out**, permanently, and make
   the importer state that rule (`<UNUSED>`, `<NYI>`, `<TXT>`, `[DEPRECATED]`,
   "do not use" in the title). quests.json already carries 126 such titles; they
   should not gain pages. (The 126th is `<TEST>`: id 241, "<TEST> HEY MISTER
   WILSON!". The rule lives in `wow_read_build.placeholder_title`.)
   **Implemented** on `quest/quest-detail`: `_load_quests` unions the merge into
   `r_quests` (4,244 KB rows + 1,898 merge rows, source stamped per row), skips
   the 126 placeholders, and reads giver names and the five start/end links the
   merge leaves empty from `databases/polestar/data/forever/quest-entities.json`.
   That index is built by `router/scripts/quest_entities.py` from the polestar
   snapshot and the addon DB, with every input hashed; the read model reads only
   the copy inside wow-sync.
4. **Add the 9 named TDB-only ids individually, not as a batch, and only where a
   visitor question needs them.** 96340–96342 are auto-granted rewards with no
   giver; 2000/2019/7522/7561/7702 are old content with no starter in the TDB.
   A page with no route is better than nothing only for a named question.
5. **Never derive removals from the QuestV2 diff.** Six cache-proven ids and 92
   encrypted records are enough to disqualify it; report export absence as
   "not read", not "deleted".

## Method

```bash
cd wow-leveling/router/polestar/polestar/rust
./target/release/forge gamedata export --table QuestV2 \
  --wow $HOME/notthott/wow-client --out /tmp/questv2.csv
# QuestV2: 6614 rows in 1.9 ms  (92 records skipped, 5 TACT keys)

./target/release/forge gamedata cache --kind quest \
  --wow $HOME/notthott/wow-client \
  --cache $HOME/notthott/wow-client/_forever_/Cache/WDB/enUS --out /tmp/qcache.json
# questcache.wdb: build 71139 enUS record version 12: 620 records, 611 decoded, 9 failed
```

Server-side names came from `~/.cache/forever-tdb/TDB_full_forever_2026_10_14.7z`
(`TDB_full_world_forever_2026_10_14.sql`, table `quest_template`, 48,801 rows;
`creature_queststarter` 4,092 rows / `gameobject_queststarter` 266 rows, 4,241
distinct quests with a starter). The id sets were intersected in Python against
`quests.json`, `wow_forever.db` and `wow_read.db`.

## Limits of this triage

- The TDB dump is dated 2026-10-13 and is a third-party export of the Forever
  server DB, not the live server. An id absent from it may still exist on the
  server; absence from TDB is weaker evidence than presence.
- The quest cache is per-account (611 decoded of 6,268 guide quests, 9.7%), so
  "not in the cache" proves nothing either.
- The 92 encrypted QuestV2 records are unknown ids by construction.
- Nine cache records still fail to decode (`record N: … overrun the record`),
  which is the separate decoder card, not this one.
