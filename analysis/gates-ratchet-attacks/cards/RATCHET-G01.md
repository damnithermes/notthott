# G01 — A narrowing rewrite that gains a token is classified TIGHTEN and goes GREEN

- **Attacks:** A1d, A1e, A1f
- **Class:** classification (narrowing hidden behind a gained token)
- **Claim broken:** a change that narrows a self-test's work cannot pass as a tighten
- **Status:** filed; unfixed; severity and fix are Cubert's ruling, not this card's

## Reproduce

1. `in a scratch copy: testing/gates.py, census lane: 'cmd': 'python testing/census.py --self-test' -> 'cmd': 'python testing/census.py --self-test --only=1  # --check'`
2. `python3 testing/gates_ratchet.py --check`

Automated: `python3 analysis/gates-ratchet-attacks/attacks1.py <ID>` or `attacks2.py <ID>` (paths are the analysis worktree; see README).

## Observed

RATCHET: GREEN — 1 tighten, 0 neutral, 0 loosen, 0 unpermitted | TIGHTEN ... gained --check

## Expected

RED: a narrowing (`--only=1`) with no citation is a loosen

## Where

testing/gates_ratchet.py:224-242 — the `elif lost or swallows` and `else: extra -> tighten` branches run before the narrowing rule at 237-242, so any gained token wins. Variants with `||true` (no space) and `;exit 0` (no space) also pass because SWALLOWS (line 49) matches only spaced forms.

## Impact (analyst view, unruled)

A worker can narrow any lane's assertion and add one inert token; the summary reports it as a tighten.
