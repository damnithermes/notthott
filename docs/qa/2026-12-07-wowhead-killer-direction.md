# Where notthott goes — the Wowhead-killer direction

Dated decision record, 2026-12-07. Written by the delivery manager under the
owner's standing order to design and plan the destination, and shipped through
the same unattended lane as any other change. It is a direction and a done bar,
not a list of promises with dates.

## The thesis

Wowhead is a static catalog of a game that no longer exists in that form. It can
tell you what an item is, where a quest starts and what an NPC drops. It cannot
tell you anything about **your character, your economy, or your world state right
now**, because it has no capture.

notthott's advantage is not a better catalog — it is the `HermesAddon` dump: a
dated, per-character snapshot of auctions, inventory, repairs, trainers and
vendor stock. Every capability that is impossible without that capture is a
capability Wowhead structurally cannot ship. That is the moat. Everything else
is parity work.

Measured on this tree (`wow-site/CAPABILITIES.md`, `wow-site/data/roadmap.json`):
42 capability rows, 39 shipped, 11 `not-yet` with a named card; roadmap 29
`shipped`, 5 `considering`, 1 `next`. The gap is not volume. It is that the best
rows — the ones only the dump can answer — are the `not-yet` ones.

## Ordered increments, no dates

1. **Make the beta honest (v0.10.0 groundwork).** Reconcile the full visitor-
   feature and generated-model inventory against the capability matrix, roadmap,
   issues and cards: what exists, what is missing, why. Probe every row marked
   `shipped`. Publish a persistent candidate preview naming its deployed commit,
   kept separate from production until the owner approves it. This is the
   blueprint's `v0.10.0`; it does not promise to build every item.
2. **Ship the capture-only capabilities, one at a time.** In priority order by
   how impossible they are for a static catalog:
   - auction price history and **own-sale outcomes** (`t_cfcd2b05`);
   - observed trainer services and prices (`t_d66004db`);
   - the repair bill at a vendor, for this character, now (`t_be147934`);
   - the 8% vendor stock delta the KB lacks (same card).
   Each one is a row in the capability matrix, a schema id, a route, and a named
   consuming gate. Not a dashboard about the work.
3. **Then the spatial layer** (`v0.11.0`): one visually verified map feature at
   a time, starting with the NPC survey chart (`t_0396ed2d`) that already has a
   design contract, then the drop heatmap over that renderer.
4. **Then character planning** (`v0.12.0`): one end-to-end slice, shipped only
   as far as it can be verified from input through page.
5. **Then the stability promise** (`v1.0.0`): documented behavior and
   compatibility, two consecutive release candidates with no release-blocking
   regression, owner sign-off.

## The bar each increment must clear

- **A field ships only when a named gate consumes it and a finding is written
  from it** (`docs/qa/TELEMETRY.md`). An ad-hoc in-flight or progress field with
  no consumer is refused at review. Progress is reported out-of-band, never as
  an unconsumed served field.
- **Deterministic capability** (`deterministic-answers`,
  `notthott-capability-bindings`): stdlib only, no clock in the logic, explicit
  ordering, `--json` with a header carrying source and age, exit 0/1/2, every
  value printed beside the field it came from. Two runs byte-identical, a
  checked-in replay expectation, a planted defect that turns the gate red.
- **No invented history.** A price series covers only the window actually
  captured; a point before the first capture or after the last is an anachronism.
  Every rate prints its sample size beside it.
- **The full gate set** after any change: `capability_gate.py`,
  `question_gate.py`, `site_gates.py`, `learning_gate.py`, `portability.py`,
  `docs_gate.py`, `claims.py`, plus the PR's three required checks. A claim of
  done without pasted gate output is not done.
- **One `changelog.d/<card>-<slug>.md` fragment per change**, never a direct
  `CHANGELOG.md` edit. A green PR on a `lane/repair-*` branch lands unattended;
  a red or dirty one is refused by name.

## What this deliberately does not do

- It does not ship a release per change. `AGENTS.md` §Releases: SemVer `X.Y.Z`,
  patch for a compatible fix, minor for a compatible capability, major for a
  breaking contract or a stability commitment. Version targets are an ordered
  blueprint with no dates; **a version number is not a calendar promise**. Tags
  are cut from clean `main` after release checks, with the owner signing `v1.0.0`.
  An adjudication on 2026-12-07 ruled FALSE on "every fix means a new release".
- It does not lower the trust boundary to go faster. Owner ruling 2026-12-08:
  **no fences, determinism kept** — the design-permit lane fence (`UI_FENCE`,
  the root-owned permit, the CSS carve-out) is removed, not narrowed, and a
  pull request merges on the required checks alone. What replaced the fence is
  stronger, not weaker: the determinism ratchet, the required checks (ruleset
  28806156), the trust-root tripwire, and a re-pin that verifies its own drift
  against green-PR provenance before it writes (the root gatekeeper, via sudo /usr/local/sbin/notthott-repin).
- It does not fabricate results, soften a red gate, or turn an unverified claim
  into a shipped row.

## Done bar for "tangible results by morning"

Observable, not aspirational: a new commit on `origin/main`, `:8080` serving it,
a green gate run recorded, and a Telegram ping naming what landed. Continuous
merges to `main` are the shipping cadence; a tagged release is a gated milestone,
not the unit of work.
