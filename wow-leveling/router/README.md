# router — pipeline recipes and tools

Turns one character's state into an on-demand leveling guide using Polestar's own
drafter, and checks it with Polestar's own playtest. No forge build, no model calls.

## State in

`~/wow-character/<char>/`, written by `wow-sync/router/scripts/wow_character_sync.py`:

- `--dump HermesAddon.lua` — quest log + armory from an in-game pull
- `--armory "<name>"` — identity only (no quest log; the guide runner refuses it)

Field-level guarantees for that folder: `wow-character/STATE-CONTRACT.md`. This
pipeline relies on the quest ids, `identity` and `.quests-source`; anything not
named there is not part of the deal.

## Flow

```
state folder → gate ids vs polestar quest DB → walk the faction/race guide chain
             → polestar draft --done <ids>, one guide per zone
             → playtest --honest (oracle) → evidence + plan
```

Output: `out/<slug>/{guides/*.guide,pack.json,evidence.json,plan.md}`.

## Files

- `recipe/char-state-into-polestar-spf.md` — the flow, flags, exit codes, refusal
  codes, pass bar, boundaries
- `recipe/torture-loop.md` — faction × race × class × level × completion sweeps, plus
  the batch protocol (log + checkpoints)
- `scripts/char_guide.py` — the runner
- `scripts/char_guide_fuzz.py` — 23 state mutations against copies
- torture sweeps (`gen`/`data`/`seam` rounds, A/B/C classification) live in
  `../../testing/torture_loop.py` — a harness, so it sits beside the other
  harnesses rather than calling the importer from inside this module
- `scripts/smoke_check.py` — verify a drafted folder against `tests/fixtures/<slug>.json`;
  `--self-test` plants known defects and requires the checker to fail on each
- `scripts/smoke_models.sh` — run the recipe on several models, verify each artifact
- `../out/` — generated guides, evidence, fuzz matrix, torture reports
- `../tests/` — `TORTURE-LOG.md`, `checkpoints/`, `torture-corpus/`
- `polestar/` — vendored fitzforge/polestar checkout: quest DB, guides, drafter,
  playtest (`polestar/polestar` is the clone; pull to update)
- `spf/` — SPF path tooling and the vendored cjber/shortest-path-forever checkout;
  its maps are built by its own tools, and the in-game router is what actually arrows
