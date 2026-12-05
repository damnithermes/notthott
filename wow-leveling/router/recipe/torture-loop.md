# recipe: torture the character -> leveling pipeline

Deterministic and model-free. Every round is a CLI call plus a parser; the oracle is
Polestar's own `playtest --honest`, which plays each guide against the reference data
and prints `fail`/`stuck` lines with a repair hint.

## Run

```bash
python3 testing/torture_loop.py --cases 200 --seed 31          # generated characters
python3 testing/torture_loop.py --cases 40 --seed 5 --rounds gen,data
python3 testing/torture_loop.py --cases 0 --rounds seam \
    --dump ~/.hermes/attachments/HermesAddon-24.lua                    # the importer seam
```

Run it from the repo root: the harness lives in `testing/` (it calls the
drafter's and the importer's CLIs, which is a harness's job, not pipeline code
reaching across a module boundary).

Output: `wow-leveling/out/torture/<stamp>-seed<N>/{report.md,report.json}` plus the
generated state, the drafted guides, the merged pack and (for seam) sandbox roots.

Cost measured 2026-12-02: 200 gen cases ≈ 130 s (about 1 s of draft each plus one
12–15 s playtest for the batch); the data round adds ~100 s (one playtest per fault);
the seam round is ~7 s.

## Rounds

| round | what it builds | what it asserts |
|---|---|---|
| `gen` (default) | N characters over faction × race × class × level × completion ratio (0/25/50/75/95%), state under the run dir, never in `wow-character/` | every guide plays; no completed id leaks; unknown ids flagged; empty logs refuse |
| `data` | one broken guide per pack: dangling `next`, `levels 45-58 Horde`, unknown zone, missing `guide` header, empty file | playtest must reject each pack |
| `seam` | four mutated dumps through `wow_character_sync.py --root <sandbox> --no-render`, then a draft from the produced state | unknown ids flagged, dropped character absent, level flip respected, truncated dump fails with no state |

### Built-in cross-checks (all class A)

- **coverage** — guides built must equal guides played.
- **determinism** — two successful cases are re-drafted; `guide_sha256` must match.
- **differential oracle** — the same case is drafted with `--done` and with
  `--ignore-done`. A quest may appear in the filtered route only if it was in the full
  route or a *completed* quest unlocked it (`pre ∩ done ≠ ∅`). This is the only check
  that exercises the character→guidance transform rather than the guide's prose.

## Verdict classes

- **A — state pipeline** (`exit 1`): unexpected refusal, unknown id in a guide,
  completed id leaked, empty chain, coverage gap, nondeterminism, differential
  mismatch, seam contract break. Our bug; must be zero.
- **B — draft quality**: playtest `fail`/`stuck` lines — a turn-in without its
  objective step, an item-started quest with no item, a guide that opens in another
  zone. Polestar's drafter; reported with file:line and the repair hint.
- **C — data**: a deliberately broken guide that played clean.

Class-A cases are copied to `wow-leveling/tests/torture-corpus/<code>/` with the spec,
seed and timestamp so the failure is replayable.

## Ground rule: no invented guide content

A class-B finding is **evidence, not a licence to edit**. Never add `goto`, `fly`,
`hearth`, `complete`, objective text or any other line to a drafted guide, and never
patch Polestar's own guides or its drafter, to turn playtest green. A fabricated step
converts a visible gap into a silent, wrong guide.

If a fix belongs in Polestar (the drafter emitting travel lines or `complete` lines),
it is a separate owner-approved change upstream.

## Batch protocol

Batches are driven by hand, with documentation so the trail is visible:

1. Checkpoint `router/scripts/*.py`, `router/recipe/*.md` and the batch report into
   `wow-leveling/tests/checkpoints/<stamp>-batch<N>.tar.gz`.
2. Run a batch with a fresh seed, `--keep-failed` so every finding keeps its state.
3. Append one entry to `wow-leveling/tests/TORTURE-LOG.md`: command, seed, A/B/C
   counts, cluster table, what changed since the last batch.
4. Fix **our** layer only, then re-run the specific failing case and quote the
   before/after in the log.
5. Next batch, new seed. A stays 0 or it is a regression.

`--keep-failed` deletes only the state folders of passing cases; failing ones stay for
repro. `--keep` keeps everything.

## Reading a report

Clusters are normalised by reason, so counts mean something:

```
- **R5 / objective not completed before its turn-in** x110
- **R2 / item-started quest, item never acquired** x61
```

Observed across four batches (600 cases, seeds 11/5/17/23/31): class A 0, class B
153–187 fails, both clusters drafter-side, no class C. A batch that shows a new cluster
is the interesting one.

## Why four characters were not torture

Four real characters are four points in a 2 × 9 × 9 × 58 × 5 space, and all of them
are Alliance; they exercise the state reader, not the space. A torture loop samples
the space, plays the output, and keeps every failure as a replayable case.
