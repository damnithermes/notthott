# recipe: character state -> on-demand leveling guide

One character folder in, a playable route out. No forge build, no model in the loop,
no network: Polestar's own drafter and its own playtest oracle do the work.

## One command

```bash
python3 wow-leveling/router/scripts/char_guide.py --char douglas-falcon
```

Output (default `wow-leveling/out/<slug>/`):

```
guides/00-06-searing-gorge.guide …   one guide per chain step, ids <slug>/NN-<name>
pack.json                            pack id = <slug>, so `playtest --pack` accepts it
evidence.json                        gate, chain, per-guide records, playtest verdict
plan.md                              the human summary
```

## What it consumes

`wow-character/<slug>/` — written by `wow-sync/router/scripts/wow_character_sync.py`
(`--dump` for a HermesAddon.lua pull, `--armory` for identity only). Field-level
guarantees are in `wow-character/STATE-CONTRACT.md`; this table is the subset the
runner reads:

| file | use |
|---|---|
| `*-completed-quests.json` | the completed ids that drive `--done` |
| `wow-armory-*.json` | level, race, class, faction (the chain selector); `identity.lastUpdated` is the capture time |
| `.lastsynced` | fallback only: the import time, used when the armory carries no readable capture stamp |
| `.quests-source` | `armory` means no quest log, so the run refuses |

## Pipeline

1. **Read** the state folder; refuse with a named code when it cannot support a plan.
2. **Gate** completed ids against `router/polestar/polestar/data/forever/quests.json`.
   Unknown ids are dropped and listed in `warnings[]` (old dump ids can predate Forever).
3. **Chain** — walk `guides/forever/<faction>/<race>/…` by its `next` headers until the
   band that covers the level; that ordered zone list IS the base route.
4. **Draft** — `node tools/polestar.js draft --faction --race --class --zone --levels
   --done <ids>` once per chain step. One guide per zone, because a single multi-zone
   guide carries no travel lines: playtest measured 77 fails for Douglas that way,
   17 per-zone, and playtest is the only honest check of playability.
5. **Play** — `playtest --honest` over the drafted pack; fail lines are recorded as
   class B (drafter output), with file:line and the repair hint.
6. **Validate** the ids: every accept/turnin must resolve, no completed id may reappear.
   Unknown id or a leak exits 4.
7. **Write** evidence + plan, then rebuild nothing else — the guide is a derived artifact.

## Flags

| flag | use |
|---|---|
| `--dry-run` | plan without writing (chain, zones, gate counts) |
| `--out DIR` | output folder override |
| `--strict-playtest` | exit 5 if playtest finds any unplayable step |
| `--no-playtest` | skip the oracle (the torture loop batches it) |
| `--no-next` | omit `next` links when guides are merged into another pack |
| `--id-prefix P` | guide id prefix (default the slug; must match the pack id) |
| `--max-guides N` | draft at most N guides from the band start |
| `--ignore-done` | draft as if nothing were completed (differential oracle) |
| `--state-dir D` | point at a copy instead of `wow-character/<slug>` |

## Exit codes and refusals

`0` plan written · `2` usage · `3` refused · `4` draft validation failed ·
`5` strict playtest failure.

Refusals: `no_state_folder`, `no_armory`, `armory_ambiguous`, `armory_corrupt`,
`identity_incomplete`, `no_quest_state`, `quest_state_ambiguous`,
`quest_state_corrupt`, `quest_state_shape`, `empty_quest_log`,
`unknown_race`, `unknown_faction`, `no_race_chain`, `no_guide_for_level`,
`no_known_quests`, `draft_failed`.

A folder with more than one `wow-armory-*.json` or more than one
`*-completed-quests.json` refuses (`armory_ambiguous`, `quest_state_ambiguous`)
instead of silently picking the alphabetically first file, which used to turn a
two-log folder into a misleading `no_known_quests`.

Staleness and a level/quest mismatch are warnings, never refusals (owner decision
2026-12-02). An armory-only character refuses `no_quest_state` instead of drafting a
"fresh 60" route.

## Boundaries

- **No invented guide content.** Never hand-add `goto`/`fly`/`complete` lines to make
  playtest pass; a fabricated step is worse than a visible gap.
- **No forge.** The offline forge build is not part of this flow.
- **No armory in the drafter's place.** The armory supplies identity only; quest state
  comes from a dump.

## Tests

```bash
python3 wow-leveling/router/scripts/char_guide_fuzz.py     # 23 state mutations, ~1 min
python3 wow-leveling/router/scripts/torture_loop.py --cases 200 --seed 7
python3 wow-leveling/router/scripts/smoke_check.py --dir out/<slug> --fixture <slug>
wow-leveling/router/scripts/smoke_models.sh                # several models, one row each
```

`smoke_check.py` verifies a drafted folder against `tests/fixtures/<slug>.json` (guide
count, quests, steps, combined sha256, leaks, prefixes, playtest verdict) and prints
PASS/FAIL with the values; `--record` refreshes the fixture from a run you trust.

Two checks run without a fixture and are the ones worth knowing about: the combined
guide hash is recomputed and compared with `evidence.guide_sha256`, and the numbers in
`plan.md` are compared with `evidence.json`. Before they existed, an appended bogus step
and a plan claiming the wrong quest count both passed.

`--self-test` plants those defects in copies of a real folder and requires the checker
to fail on each, then requires the clean copy to pass. Run it after any change to this
script: a checker that cannot be shown to fail is worse than none.

`smoke_models.sh` drives each model through `hermes -z "<one command>"` and then
verifies the artifact itself. The model is the **driver, not the judge**: a wrong
self-report or a crash mid-report cannot fake a pass. Env: `MODELS`, `CHARS`,
`TIMEOUT`, `OUTROOT`.

Pass bar measured 2026-12-02: 23/23 fuzz cases behave as declared; Douglas drafts 219
quests in 449 steps across 8 per-zone guides, two runs byte-identical
(`13655e72…`); every id resolves in the quest DB with a start location
(`out/provenance.json`); the differential oracle shows `--done` dropping exactly the
completed content (67 vs 75 quests, 8 dropped, 0 unexplained).

Torture loop details, verdict classes and the batch protocol:
`router/recipe/torture-loop.md`.
