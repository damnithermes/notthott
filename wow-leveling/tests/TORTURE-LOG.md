# Torture loop — run log

Append-only. One entry per batch. Every entry records: what was run, what the loop
reported, what was changed afterwards, and where the checkpoint is. Class A must be
zero at every batch; class B is measured and reported, never patched away (see the
recipe's ground rule).

State folders, guides and packs live in `wow-leveling/out/torture/<stamp>-seed<N>/`.
Checkpoints of the scripts + recipes + the batch report: `tests/checkpoints/`.

---

## Batch 0 — baseline (2026-12-02 07:07Z, seed 11, 200 cases)

Command: `python3 router/scripts/torture_loop.py --cases 200 --seed 11`

| metric | value |
|---|---|
| cases | 200 |
| class A (state pipeline) | 0 |
| class B (playtest fails) | 153 |
| class C (data faults missed) | 0 |
| wall time | 128 s |
| deterministic | yes (Douglas twice, `13655e72…`) |

Notes: the batch ran before failure clustering existed, so no cluster table. Top
cases were Barrens/Stranglethorn guides with 5–8 fails each.

---

## Batch 1 — clustering (2026-12-02 07:12Z, seed 5, 40 cases)

Command: `python3 router/scripts/torture_loop.py --cases 40 --seed 5 --keep-failed`

| metric | value |
|---|---|
| cases | 40 |
| class A | 0 |
| class B | 43 |
| class C | 0 |
| wall time | 36 s |

Clusters (after adding reason normalisation):

- **R5 / objective not completed before its turn-in — 30**
  e.g. `turn in Valuable Vantages: objective 1 (event Credit x1) has 0/1 from earlier lines`
- **R2 / item-started quest, item never acquired — 13**
  e.g. `accept Flute of Xavaric: it starts from Flute of Xavaric, which no earlier line puts in the bags`

Both are drafter output (class B): the drafter emits a turn-in without the objective
step, or an accept for an item-started quest whose item it never hands over. No guide
content was added to make them pass.

Checkpoint: `tests/checkpoints/20261202T0712-batch1.tar.gz`.
Failing state folders kept under `out/torture/*-seed5/gen/state/` (14 of 40).

Next batch: 200 cases, new seed, same classifier, to confirm A stays 0 and to see
whether the cluster mix is stable at volume.

---

## Batch 2 — volume (2026-12-02 07:14Z, seed 17, 200 cases)

Command: `python3 router/scripts/torture_loop.py --cases 200 --seed 17 --keep-failed`

| metric | value |
|---|---|
| cases | 200 |
| class A | 0 |
| class B | 187 |
| class C | 0 |
| wall time | 135 s |

Clusters: R5 objective-not-completed **115**, R2 item-started-no-item **72**. Same two
clusters as batch 1, so the mix is stable at volume; nothing new surfaced.

No code changed for class B (report-only, owner decision). Loop gaps noticed instead:
the report did not prove that every built guide was actually played, and determinism was
checked by hand only. Both became assertions before the next batch.

---

## Batch 3 — coverage + determinism assertions (2026-12-02 07:16Z, seed 23, 200 cases)

Command: `python3 router/scripts/torture_loop.py --cases 200 --seed 23 --keep-failed`

| metric | value |
|---|---|
| cases | 200 |
| class A | 0 |
| class B | 158 |
| class C | 0 |
| guides built / played | 158 / 158 |
| determinism re-draft | 2 cases, identical hashes |
| wall time | 128 s |

Clusters: R5 **110**, R2 **48**. Still the same two drafter gaps.

Changes made between batch 2 and 3 (loop only, no guide content):
- `playtest_skipped_guides` is now class A: built-guide count must equal played count.
- `nondeterministic` is now class A: two successful cases are re-drafted and their
  `guide_sha256` compared.

Checkpoint: `tests/checkpoints/20261202T0716-batch3.tar.gz`.

---

## Batch 4 — the seam, at last (2026-12-02 07:28Z, seed 31, 200 cases + seam round)

Owner's critique: every finding so far was Polestar's drafter, so the
character-data -> guidance seam was never stressed. Correct: the generator used to
synthesise ideal state (all ids known, levels consistent) and never ran the importer.

Added (all in our layer):
- **seam round**: four mutated dumps through `wow_character_sync.py` into a sandbox
  root (`--root`, `--no-render`), then a draft from the state it produced.
- **differential oracle**: filtered draft (`--done`) vs unfiltered (`--ignore-done`);
  a quest may only appear in the filtered route if it was in the full route or a
  completed quest unlocked it.
- **coverage + determinism** assertions from batch 3 kept.

| metric | value |
|---|---|
| cases | 200 |
| class A | 0 |
| class B | 156 (R5 95, R2 61) |
| class C | 0 |
| guides built / played | 161 / 161 |
| differential | 3/3 ok (67/75, 16/21, 27/29 quests; 8/5/2 dropped, 0 unexplained) |
| seam | 4/4 pass (unknown_ids, drop_character, level_flip, truncated) |
| wall time | 134 s |

Defects found in **our** code by the new rounds:
1. `wow_character_sync.py` coerced a malformed `completedQuests` value (`true`) to
   quest id `1`, inventing a completed quest. Fixed: non-numeric values are counted in
   `ignored_values` and dropped.
2. Loop bugs: `playtest` ran from the wrong cwd; cluster signatures were split by class
   names; the differential oracle initially picked refused cases. All fixed.

Class B unchanged: 156 playtest fails, same two drafter gaps. Report-only.

Checkpoint: `tests/checkpoints/20261202T0728-batch4.tar.gz`.
