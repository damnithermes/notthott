# Determinism enforcement — the contract is a gate, and `agy` never runs it

Recorded 2026-12-06, card `t_f22c3981`. The determinism contract
(`deterministic-answers`: a capability's answer is a fact over data, so it is
a tool — it must reproduce its own bytes) became an enforced gate in
`testing/determinism.py --ratchet`, wired into `.github/workflows/ci.yml`
before any product case runs.

**Product ruling: `agy` adjudicates judgements only, never anything in the
product path.** The repository's own gates stay the final verdict — `agy` may
rule on a *judgement* (see `docs/decisions/agy-as-adjudicator.md`), never
override a gate, and never sit inside a request path, a merge decision or a
release act. Determinism is the property that makes this repo's answers
reproducible by a person with no model at all: every capability script is a
tool whose bytes two runs agree on, so the project can be a no-AI product
itself (owner ruling, 2026-12-06: *determinism is used to make the project a
no-AI product*). `agy` in the loop would be the opposite of that property.

## What the gate enforces

Classification is AST, never strings. A capability is a committed Python
file under `testing/` with a `__main__` guard and (`argparse` imported or
`sys.argv` referenced). Both string-matching failures of the old classifier
are self-test cases:

- a docstring *mentioning* `--json` is not a capability (the false positive
  that once flagged this gate's own source), and
- a real CLI printing `json.dumps(rows())` is one (the false negative that
  let genuine capabilities through untouched).

Identities are frozen in `.determinism.toml` (one `[[file]]` per capability:
`missing` properties, a declared `kind` (see Kinds below) plus a one-line
`reason`). The gate refuses when:

- a frozen file **regresses** — newly missing a property the identity said it
  had;
- a **new capability arrives incomplete** — freeze an entry with a reason, or
  finish the flags;
- a frozen file **improves** — the entry must be retired explicitly:
  `Determinism-Ratchet: retire <file>` in the commit message, so debt cannot
  silently leave the manifest and a later rename cannot resurrect it;
- an entry goes **stale** (the file was deleted, renamed or de-classified) —
  same retirement rule, so deleting a debtful file cannot improve the score;
- an entry declares an **unknown `kind`** — refused by name. This is the
  only new refusal; every other ratchet semantic is unchanged.

Counts are never compared. A file split fails only on the stale entry plus
the unfrozen new name; a rename cannot pass as an improvement; a deletion
cannot pass as debt reduction.

The clock heuristic is **informational only**: the injected-clock shape
(`def _now(stamp=None)`) is the *correct* pattern and is exempt from the scan
entirely, because a static check that flags it teaches somebody to delete the
injection. The enforced clock test is `--replay` — a tool that reads the wall
clock cannot reproduce its own bytes, and that is where it fails, for the
actual reason.

Residual honesty note: classification is AST, but the four property checks
read flag text (`"--replay" in source`), so a *comment* can still inflate a
property. The ratchet freezes that as it freezes everything else — a frozen
file cannot get worse undetected, and an improvement still retires
explicitly — but a reviewer should not trust a flag that exists only in a
comment.

## Kinds

Every `[[file]]` entry in `.determinism.toml` declares a `kind` — the
classification recorded for the 54 triple-debt files on card `t_52c34674`
and applied to every entry by `t_34cbeb57`. `--audit` emits it per row
(human and `--json`, with per-kind counts in the human footer); a file with
no manifest entry defaults to `true-capability` in that output. Kind joins
at the report layer only: `inspect()` and the `BINDINGS` write set are
unchanged, so `--check-bindings` and `--replay` comparisons are unaffected,
and an unknown kind value refuses in `--ratchet` by name.

| kind | meaning | how its debt retires |
|---|---|---|
| `true-capability` | answers a question over committed data (a committed fixture, source tree or doc) | the retirement target — gains `--replay` over a hand-written expectation, `BINDINGS`, and a header, over those committed inputs |
| `live-reader` | answers over live host/service state at run time (board sqlite, a served site over HTTP, the `gh` API, host-built DBs) | needs a `--record` fixture per file first (recorded snapshots/responses), then replay over the recording |
| `consumer-gate` | runs a reader outside `testing/` by subprocess (`--json`) and asserts the consumed fields | completeness lives in the reader, which owns `--replay`/`BINDINGS`/header; the gate retires its own flags over a recorded reader document |
| `transport-or-driver` | performs an action or moves work rather than answering over data (land/promote a pin, serve a loop, run lanes, drive an importer) | proved by planted-state self-tests and driver contracts, not by data replay |

Kind is declared, never counted as debt relief: declaring or changing a
kind changes no `missing` list and no ratchet identity — regression,
arrive-incomplete, improve-without-retire and stale semantics are exactly
as above. Files with a genuine second surface record primary *and*
secondary kind in their `reason` line (e.g. `capability_gate.py` is
primarily `true-capability` with a subprocess-orchestration secondary;
`merge_pr.py` is primarily a `live-reader` verdict with a merge-performing
driver secondary), so no secondary surface is silently counted under the
primary. `worker_env_gate.py` is a `live-reader` that already has a
`--replay` surface over recorded rows for a recorded card; confirming that
snapshot format, then retiring its `bindings`/`header`, is a follow-up card,
not part of declaring kinds.

## What determinism proves, and what it does not

Every capability answer is byte-reproducible, fixture-backed and
binding-proven. The oracle is named with each capability — its derivation
from committed inputs — and a stamp and a scope travel with every number,
so the player can judge fit at the point of use.

Determinism is the precondition that makes correctness checkable, and it
is not a proof of correctness. When the clock is injected and the inputs
are frozen, a mismatch between two runs is a real semantic disagreement
rather than clock weather: there is no residual variation left to blame,
so a differing byte points at a differing judgement or a differing input.
Correctness in this contract means a named judgement — which median,
which cut, which house rule — mechanically executed over stated inputs
and checkable by the player at the point of use, against the stamp and
scope carried with the number.

Which oracle carries weight depends on the cost of the live check in that
domain. Where the live check is a short walk — stand at a vendor and read
the bill — the live observation outranks the fixture, because a fixture
is a recorded copy of an earlier observation and the bill is the thing
itself. Where the live check costs gold and moves the market, as an
auction experiment does, the ranking inverts: a canary fixture plus an
independent recomputation carry the weight first, and the live experiment
is supporting evidence rather than the foundation.

Input-corruption tests alone prove reader sensitivity, not arithmetic: a
corrupted input shows that the reader notices bad data, and says nothing
about whether the formula was applied rightly. The sensitivity leg of a
retirement is therefore a formula-mutation probe: copy the tool to a
temporary location, mutate the formula there, and require the replay or
the self-test to fail. Mutations are prioritised by the gold cost to a
player of letting one through — drop the `(1-cut)` factor, take a minimum
where a median belongs, divide by a wrong divisor, or substitute a dump
time for a capture time (`dumpedAt` for `capturedAt`).

## Receipts: a separate boundary, already owned

The autonomy loop's merge receipts are validated against a source the receipt
writer does not control: `testing/autonomy_check.py` (condition two) reads
the cron records and refuses any receipt whose `cron_run.run_id` is not among
the runs the scheduled tick actually wrote. `deadbeef` fails that test; only
a run id that appears in the cron log counts. This gate cites that boundary
rather than re-implementing it — two implementations of the same check is the
bug, not the fix.

## Reproducing

```
python3 testing/determinism.py --self-test        # both evasions + every ratchet refusal
python3 testing/determinism.py --replay testing/fixtures/determinism/expect.json
python3 testing/determinism.py --check-bindings
python3 testing/determinism.py --ratchet          # the gate CI runs
python3 testing/determinism.py --audit            # the human report
```

The canary: copy `testing/` aside, strip every `BINDINGS` mention from a
frozen-clean file and drop in a new `argparse` CLI without flags —
`--ratchet` answers exit 1 with both files named:

```
RATCHET FAIL: live_read.py: regression — newly missing bindings; the frozen identity said missing nothing
RATCHET FAIL: sneaky.py: new capability arrives incomplete — missing selftest, replay, bindings, header; ...
```