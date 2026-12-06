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
`missing` properties plus a one-line `reason`). The gate refuses when:

- a frozen file **regresses** — newly missing a property the identity said it
  had;
- a **new capability arrives incomplete** — freeze an entry with a reason, or
  finish the flags;
- a frozen file **improves** — the entry must be retired explicitly:
  `Determinism-Ratchet: retire <file>` in the commit message, so debt cannot
  silently leave the manifest and a later rename cannot resurrect it;
- an entry goes **stale** (the file was deleted, renamed or de-classified) —
  same retirement rule, so deleting a debtful file cannot improve the score.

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