# lab/forever — design

The lab that guards the character-state pipeline and the move of its storage
into SQLite. It owns its own state tree, grows its own database, and never
writes to `wow-character/` or `wow-sync/`.

Owner decisions this design encodes:

- The SQLite storage move is committed, so parity between the database-rendered
  exports and today's files is a first-class gate, not an optional check.
- No time budget is claimed. The lab reports its own wall time per suite and
  nothing more.

## The seam

Storage moves; the files do not. `wow-character/STATE-CONTRACT.md` describes the
**exported** files — quest document, armory document, marker, stamps. Those files
are the interface every consumer reads (`char_guide.py`, the reports, the roster).
SQLite sits behind them: snapshots, provenance rows, a `v_latest` view, and the
export writer that renders the same bytes.

That rule is what makes the migration safe and what the lab tests:

1. The database can be wrong without breaking a consumer only if the export is
   still contract-correct. The contract oracle runs on exports, never on tables.
2. The files can be replaced only if the export reproduces them byte for byte.
   The parity oracle proves it before cutover and forever after, against frozen
   golden copies.

## Layout

```
lab/forever/
  DESIGN.md            this file
  run.py               --verify-self | --quick | --full | --case NAME
  fixtures/
    dumps/             34 frozen dumps (20 MB, not in git), sha256 in dumps.sha256
    states/            normal, cold capture, armory-only
    golden/            pre-cutover export bytes, frozen at migration
  harness/
    sandbox.py         throwaway state tree per case, teardown on PASS
    importer.py        run the importer, capture rc/manifest/stdout
    runner.py          run char_guide per folder
    faults.py          SIGKILL at write N, faketime, EACCES
    asserts.py         contract, parity, determinism
  suites/
    selfcheck.py       plants known-bad artifacts; every suite must fail on them
    contract.py        STATE-CONTRACT.md as executable assertions
    corpus.py          33 dumps x {fresh, re-import, over-existing, concurrent}
    atomicity.py       crash at each write point, repair on the next import
    parity.py          DB export vs golden files, all characters
    concurrency.py     parallel imports, roster and manifest invariants
  out/                 gitignored, kept only on FAIL
```

## Rules the adversarial pass kept

| Suite | Earns its place because |
|---|---|
| `selfcheck` | a checker that cannot be shown to fail is the defect it exists to catch |
| `contract` | turns a document into a gate; catches producer drift before a consumer does |
| `atomicity` | the only suite that can fail on a crash; today every test starts from a good fixture |
| `parity` | the acceptance gate for the SQLite move and its permanent regression test |
| `corpus` | multi-character re-import stability is untested today; one character proves nothing |
| `concurrency` | a cron refresh can overlap a manual import; nothing locks the roster |

Cut after the adversarial read, with reasons recorded in the commit: a timestamp
suite (silent drift below the 1-day threshold), a scale suite (`import_stress`
already carries 50k quests), a differential oracle (a reviewer reads the diff),
and disk-full/EACCES fault cases (no plausible failure on this host).

## State at design time

The prototype failed the parity gate on the first honest run, and the cause was
the corpus, not the schema:

- `run_lab.py` exited 1 with `rendered export matches the live file — 620 ids`
  against 622 live. The two missing ids were `3881` and `3883`.
- They were missing because the corpus stopped at `HermesAddon-33`, while the
  live folder came from `HermesAddon-36`. The prototype was comparing a newer
  export against an older dump.
- With `HermesAddon-36.lua` added, parity passes: 622 ids, 622 resolved, all
  five dump-backed characters.

That exposed a second, real bug in the reference check: `HermesAddon-36` writes
`items.name = ""` for ten items its cold capture could not resolve, and the
check counted an empty string as a contradicting value. It now treats empty as
absent, like the importer does. `run_lab.py` is 6/6.

The lesson the lab is built on: **a parity failure can be the fixture's fault**,
so the report has to say which dump each character was compared against, and the
corpus has to include the dump that produced the live state.

`smoke_check.py` had the same disease and is fixed: it now recomputes the guide
hash against `evidence.guide_sha256`, cross-checks `plan.md` against the evidence,
and carries `--self-test`, which plants four defects in copies and requires each
to fail on its named check (5/5 caught). It is fit to serve as an oracle here.

## Migration path

Each phase ends with a green run or it does not land.

0. **Lab exists.** `selfcheck` proves each suite fails on planted bad artifacts,
   then `contract` runs green on the six live folders.
1. **Parity proven.** The lab builds the database from the 33 frozen dumps and
   asserts the rendered exports are byte-equal to today's files for every
   character. Any drift is a fact about the schema, not a test to weaken.
2. **Golden frozen.** The pre-cutover exports are copied to `fixtures/golden/`
   with sha256 in `dumps.json`. From here parity is checked forever, not once.
3. **Dual write.** The importer writes SQLite and renders the exports from it.
   Consumers are untouched. `contract` and `parity` must both stay green; the
   file writer that existed before is removed only after a full run.
4. **Cutover.** The database becomes the only store. `.lastsynced` and the
   capture stamp become snapshot columns rendered into the exports, so the
   two-clock confusion is fixed structurally rather than by a reader fallback.
5. **Retention.** Three snapshots per character, enforced by the writer and
   asserted by the lab: a fourth import drops the oldest, and `v_latest` still
   answers for the newest capture.

## Non-goals

No network, no writes to the live tree, no polestar data correctness, no in-game
playtest. The lab proves the pipeline is consistent and honest about what it
read; it cannot prove the game agrees.

## Verdict format

Every suite exits non-zero on a failure and prints `case`, `expected`, `got`, and
the artifact path. A run with no failures prints one line per suite and the
environment fingerprint: runner commit, importer commit, addon fixture sha,
polestar quest-DB sha, Python version. A failure from any date is reproducible
from that line.
