# wow-learning — module contract

What the project could not answer: one record per distinct miss, and the machine
that decides whether a miss is worth an issue.

## What this module owns

- `ledger.py` — the closed record schema, the key, the five promotion
  predicates, the `gap:new → gap:carded → gap:built | gap:refused` state machine
  with `gap:stale`, and the per-actor and per-key daily caps.
- `promote.py` — resolves the evidence, decides, and files an issue only when
  every predicate holds. It fetches; it never takes a pasted claim.
- `snapshot/gaps.json` — the committed mirror of the open ledger, so CI can
  reconcile without a token.
- `MODULE.md` — how the record, the promoter and the mirror fit together.

## What it may write

`snapshot/` only. Issues are filed through `gh`; GitHub is the ledger's UI, not
its database, and the mirror is what a checkout can prove.

## Rules

- **A key hashes shape, never text.** `producer + id space + id/subject set +
  verdict`; raw text is refused before it is hashed, so two questions that mean
  the same thing share a row and a question with a name in it does not leak one.
- **Five predicates, all or nothing**: reproducible, classified, evidenced,
  deduped, closable. Any predicate unknown means record-only, and the record says
  which one stopped it.
- **Evidence is fetched, not pasted.** `promote.py` resolves every URL itself and
  stores the digest of the body it read; a quote that is not in that body fails
  the check.
- **A player row never promotes.** A visitor's report stays `gap:new` until a
  machine signal corroborates it; human text is demand, never data.
- **No scheduler.** It runs from the existing refresh tick and from CI, never on
  a clock of its own.
- **No auto-close.** A gap closes when a human says so or the case that produced
  it goes green.

## Run

```bash
python3 wow-learning/ledger.py --self-test
python3 wow-learning/promote.py --self-test
python3 testing/learning_gate.py            # offline: schema, digests, mirror
python3 testing/learning_gate.py --live     # reconcile with the open issues
```
