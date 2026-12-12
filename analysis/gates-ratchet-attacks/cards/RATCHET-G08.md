# G08 — Citations are keyed by lane id, persist, and are not checked for a date or a reference

- **Attacks:** A3b, A3c
- **Class:** citation semantics
- **Claim broken:** a loosen needs a dated citation for that exact key
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `(A3b) after the G06 record, flip the same lane's 'slow': False -> True and run `python3 testing/gates_ratchet.py --check``
2. `(A3c) seal flip without --record; edit testing/fixtures/gates-ratchet/baseline.json so citations["<lane id>"] = "x"; --check`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

A3b: GREEN with `LOOSEN ... slow: False -> True [owner approved (attack)]`. A3c: GREEN with `LOOSEN ... seal: True -> False [x]`.

## Expected

A new loosen on a cited key is RED; a citation without a YYYY-MM-DD date is not a citation

## Where

testing/gates_ratchet.py:322-331 (resolve: `citations.get(key)` truthy, no date, no field, no change match); :328 looks up by lane id only, so the citation covers every field of that lane.

## Impact (analyst view, unruled)

One citation covers every future loosen of that lane. Hand-editing baseline.json needs no tool run.
