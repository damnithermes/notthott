# lab/auction — design

A torture harness for `wow-auction`. It exists because `testing/auction_stress.py`
can only catch shapes someone thought of: it replays one pinned cache and a
hand-written refusal matrix. This generates the shapes nobody thought of and
holds the module to properties that must be true of *any* plan.

It shipped its first bug before it shipped itself: the `zero_qty` scenario made
`auction_plan.liquidity()` dereference a `None` market price and die with a
`TypeError` instead of planning nothing.

## What it owns

- `forge.py` — seeded scenario generator. 14 shapes: `healthy`, `thin_book`,
  `penny_wall`, `deep_ladder`, `single_unit`, `zero_qty`, `zero_price`,
  `empty_reagents`, `output_empty`, `duplicate_sources`, `huge` (4,000
  listings), `only_cooldown`, `no_known`, `unbeatable`.
- `harness.py` — runs the shipped CLI (`auction_plan.py`) against a forged root
  with a fixed `--now`. The lab does not reimplement the planner.
- `invariants.py` — arithmetic and ledger properties, written from the schema
  rather than by calling the module's own assertions, plus the `--self-test` that
  plants nine defects and requires each to be caught.

## What it may write

Only a directory it is given (`--out`, or a temporary directory). It never
writes the live `ah_cache.db`, never writes `wow-character/`, and never reads a
network source. A scenario directory is a complete fake install root:
`snapshot.db`, `kb.db`, a `db_paths.py` namespace and a copy of the canary
settings, so `NOTTHOTT_HOME=<scenario>` is all the tools need.

## Rules

- **Seeded, never random.** A failure is a fixture: the same `--scenario` and
  `--seed` rebuilds byte-identical files. `_rng` seeds from a SHA-256 digest
  because `random.Random(str)` hashes per process.
- **The schema stays in one place.** A fixture document is the committed
  `testing/fixtures/ah-contract/snapshot-canary.json` with different listings,
  and the cache is written by `ah_contract.build_fixture`. The lab does not get
  its own idea of what a snapshot looks like.
- **Every check must be able to fail.** Each invariant has a planted defect in
  `--self-test`; a check with no plant is decoration.
- **A refusal is not a failure, a traceback is.** Every scenario must end in a
  clean plan, a named refusal (exit 3), or a reported problem — never a stack
  trace.

## Layers

| Layer | State | What it does |
|---|---|---|
| L1 forge | shipped | seeded adversarial snapshots |
| L2 invariants | shipped | document + ledger properties on every run |
| L4 mutation | shipped | 8 mutants, 8 killed in 0.7 s |
| L3 oracle | shipped | exhaustive optimum on tiny instances; finds a 10.8% greedy gap |
| L5 soak | shipped | 200 seeds, byte-identical reruns, 5 s ceiling (30 s total) |

L3 measured what nobody could answer before: the planner is **exact** when the
purse is comfortable (0.0% gap at 10g and at a 550c purse on the healthy book)
and **loses 10.76%** when the purse binds at roughly one craft and the
high-ratio craft is band-limited. In `band_limited_bait`, Cut Gem returns 3.1
copper per copper but the fast band allows exactly one craft (846c); Forge
Widget returns 1.8 and pays 948c on its own. A 550c purse cannot buy both, so
ratio-first greedy takes the gem and cannot afford the widget that would have
paid more. That is the integer-knapsack case, constructed on purpose so the
oracle has something to find.

At real scale — a 100g purse against crafts costing 2s-90s — the budget never
binds at one craft and the gap is zero. It matters for small purses only.

L4 earned its keep immediately. Three of the eight mutants survived the first
matrix, and each survivor was a real blind spot:

- the cut charged twice was invisible because the invariant only asked for a
  positive sale unit — now the sale unit is checked against `market_unit x (1-cut)`;
- a reagent claiming zero units passed because only copper was summed — now every
  reagent on a line must claim at least one unit;
- a depth ledger that never consumes survived on a thin *output* book, because
  the fast band, not the reagent book, was the binding constraint. The
  `deep_output_thin_ore` scenario puts a 1,000-unit output book over a three-unit
  ore stack so depth actually binds.

## Run

```bash
python3 lab/auction/forge.py --list
python3 lab/auction/forge.py --all --out /tmp/auction-lab
python3 lab/auction/invariants.py --self-test          # 1.4 s, gates CI
python3 lab/auction/invariants.py --scenario healthy --seed 7
python3 lab/auction/mutants.py --self-test              # 8/8 killed, 0.7 s
python3 lab/auction/oracle.py --self-test               # optimum vs greedy, 0.3 s
python3 lab/auction/oracle.py --scenario band_limited_bait --budget-g 0.055
python3 lab/auction/soak.py --seeds 8                   # CI: 1.3 s
python3 lab/auction/soak.py --seeds 200 --quiet         # manual: 31 s
```

`NOTTHOTT_HOME` is set by `harness.py`; set it yourself only when driving the
tools by hand.
