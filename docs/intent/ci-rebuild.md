# CI Rebuild Spec: Four-Gate Pipeline

**Status:** draft — for owner sign-off

**Context:** docs/intent/charter.md sections "End state of things" and "The one boundary"

## Overview

The CI pipeline runs four gates in one workflow, each with a stable check name. A merge is blocked until all four gates are green. Every gate has a planted-failure test; a gate that cannot name a specific failure it catches is deleted, not renamed.

## The Four Gates

| Gate Name | Check Name | Purpose |
|-----------|------------|---------|
| **data accuracy** | `data-accuracy` | Verifies the data pipeline produces correct, deterministic outputs |
| **reproducible inference** | `reproducible-inference` | Proves the inference engine is deterministic and produces byte-identical outputs |
| **build/serve health** | `build-serve-health` | Ensures the build completes and the server responds correctly |
| **trust root** | `trust-root` | Verifies the gate mechanism itself has not been tampered with |

## Disposition Table

Every current ci.yml job and step mapped to one of the four gates or marked DELETE.

| Current Job/Step | Mapped To | Reason |
|------------------|-----------|--------|
| `pipeline` job | **DELETE** | Replaced by four dedicated gates. The grouped highway execution is now four separate gates. |
| `pipeline` → checkout | **DELETE** | Not a gate; no planted failure. Checkout is infrastructure, not validation. |
| `pipeline` → Highway witness lane: one parallel `--full` run, receipt for `gates_parity.py` | **reproducible-inference** | Highway witness: the four jobs are the pipeline; this `--full` run produces the receipt `gates_parity.py` consumes; a red lane here fails the check (fail-closed). |
| `pipeline` → Highway receipt check | **reproducible-inference** | Receipt verification by `gates_parity.py`: proves the registry ran exactly as expected, no lanes dropped, no extras added. |
| `pipeline` → (all per-lane step notes) | **DELETE** | Individual lanes are now grouped under the four gates. |
| `portability (static)` job | **data-accuracy** | Checks portability, determinism, and static analysis — all fall under data accuracy. |
| `portability` → Python is on the runner | **data-accuracy** | Infrastructure for data accuracy checks. |
| `portability` → self-test (every planted defect must be caught) | **data-accuracy** | Plants defects in static analysis; failure means data accuracy gate missed a problem. |
| `portability` → scan the tree | **data-accuracy** | Static scan of tree for portability issues. |
| `vendor (no client art in version control)` job | **data-accuracy** | Verifies vendor directory integrity — data integrity check. |
| `vendor` → Python is on the runner | **data-accuracy** | Infrastructure for data accuracy checks. |
| `vendor` → self-test (planted art must be caught) | **data-accuracy** | Plants vendor violations; failure means gate missed a problem. |
| `vendor` → scan the tracked tree | **data-accuracy** | Scans for client art violations. |
| `loop-watchdog` lane | **reproducible-inference** | Validates loop watchdog behavior — inference pipeline component. |
| `process-watchdog` lane | **reproducible-inference** | Validates process watchdog behavior — inference pipeline component. |
| `determinism ratchet` lane | **reproducible-inference** | Verifies determinism of capability audit — core inference contract. |
| `preflight` lane | **reproducible-inference** | Validates pull request preflight — inference pipeline component. |
| `pr-triage` lane | **reproducible-inference** | Validates PR triage behavior — inference pipeline component. |
| `importer mutation suite` lane | **reproducible-inference** | Tests importer determinism — inference pipeline component. |
| `addon-release-gate` lane | **build-serve-health** | Validates addon build and TOC — build health check. |
| `checker self-test` lane | **reproducible-inference** | Validates checker behavior — inference pipeline component. |
| `golden draft passes` lane | **reproducible-inference** | Validates golden draft output — inference pipeline component. |
| `turn-in zones resolve` lane | **reproducible-inference** | Validates quest endpoints — inference pipeline component. |
| `zone exclusions` lane | **reproducible-inference** | Validates zone exclusion logic — inference pipeline component. |
| `gps route scripts` lane | **reproducible-inference** | Validates GPS route planning — inference pipeline component. |
| `auction scope` lane | **reproducible-inference** | Validates auction pricing and planning — inference pipeline component. |
| `docs: site-first` lane | **data-accuracy** | Validates documentation site-first intent — data accuracy. |
| `promote` lane | **trust-root** | Validates promotion pin and page — trust root mechanism. |
| `data census` lane | **data-accuracy** | Validates data census matches doc — data accuracy. |
| `roadmap projection` lane | **data-accuracy** | Validates roadmap matches doc and matrix — data accuracy. |
| `claims` lane | **data-accuracy** | Validates every assertion names its falsifier — data accuracy. |
| `claims debt` lane | **data-accuracy** | Validates claims debt audit — data accuracy. |
| `route freshness` lane | **build-serve-health** | Validates route freshness — build/serve health check. |
| `live half monitor` lane | **build-serve-health** | Validates live monitoring — build/serve health check. |
| `torture ledger` lane | **reproducible-inference** | Validates torture ledger identity machine — inference pipeline component. |
| `autonomy permit` lane | **trust-root** | Validates autonomy permit rules — trust root mechanism. |
| `autonomy runner` lane | **reproducible-inference** | Validates autonomy runner cycle — inference pipeline component. |
| `census` lane | **data-accuracy** | Validates census canaries — data accuracy. |
| `worker lanes` lane | **data-accuracy** | Validates worker lane constraints — data accuracy. |
| `worker env` lane | **data-accuracy** | Validates worker environment — data accuracy. |
| `card contract` lane | **data-accuracy** | Validates card body contracts — falsifiability over process artifacts. |
| `merge_pr` lane | **trust-root** | Validates merge path — trust root mechanism. |
| `changelog` lane | **build-serve-health** | Validates changelog parsing — build health check. |
| `lander` lane | **trust-root** | Validates lander integration — trust root mechanism. |
| `stress suite` lane | **reproducible-inference** | Validates stress suite determinism — inference pipeline component. |
| `lab` lane | **reproducible-inference** | Validates auction lab invariants — inference pipeline component. |
| `pulse` lane | **build-serve-health** | Validates site pulse checks — build/serve health check. |
| `Notthott phases` lane | **reproducible-inference** | Validates read model — inference pipeline component. |
| `NPC map page` lane | **build-serve-health** | Validates NPC map rendering — build/serve health check. |
| `link resolution` lane | **build-serve-health** | Validates link resolution — build/serve health check. |
| `numbers` lane | **data-accuracy** | Validates published numbers — data accuracy. |
| `coverage sweep` lane | **data-accuracy** | Validates coverage against pinned build — data accuracy. |
| `no model gate` lane | **data-accuracy** | Validates no-model constraint — data accuracy. |
| `intent corpus` lane | **reproducible-inference** | Validates intent corpus resolution — inference pipeline component. |
| `timeline module` lane | **reproducible-inference** | Validates timeline determinism — inference pipeline component. |
| `client build watcher` lane | **data-accuracy** | Validates client build watcher — data accuracy. |
| `forge gamedata` lane | **data-accuracy** | Validates gamedata file fetch — data accuracy. |
| `quest-only drop overlay` lane | **data-accuracy** | Validates quest-only drop handling — data accuracy. |
| `capability manifest` lane | **data-accuracy** | Validates capability manifest — data accuracy. |
| `data coverage` lane | **data-accuracy** | Validates data coverage mapping — data accuracy. |
| `design system` lane | **data-accuracy** | Validates design system — data accuracy. |
| `color specificity` lane | **data-accuracy** | Validates color specificity rules — data accuracy. |
| `demand` lane | **reproducible-inference** | Validates demand retrieval — inference pipeline component. |
| `gap ledger` lane | **data-accuracy** | Validates gap ledger state machine — data-accuracy (per planted-failure test: false not-applicable must be named, not dodged). |
| `promoter` lane | **trust-root** | Validates promoter decision path — trust root mechanism. |
| `merge path` lane | **trust-root** | Validates merge path canaries — trust root mechanism. |
| `trust root` lane (t_e4abd4b6) | **trust-root** | Validates pinned gate bytes match manifest — trust root mechanism. |
| `precedence` lane | **data-accuracy** | Validates precedence of fields — data accuracy. |
| `quest log coverage` lane | **build-serve-health** | Validates quest log coverage — build/serve health. |
| `trainer services` lane | **build-serve-health** | Validates trainer services — build/serve health. |
| `reputation standing` lane | **build-serve-health** | Validates reputation standing — build/serve health. |
| `item repair cost` lane | **build-serve-health** | Validates item repair cost — build/serve health. |
| `price history` lane | **build-serve-health** | Validates price history — build/serve health. |
| `price supply` lane | **build-serve-health** | Validates price supply — build/serve health. |
| `provenance` lane | **build-serve-health** | Validates provenance — build/serve health. |
| `learning` lane | **reproducible-inference** | Validates learning gate — reproducible inference. |
| `search eval` lane | **reproducible-inference** | Validates search evaluation — reproducible inference. |
| `ask eval` lane | **reproducible-inference** | Validates ask evaluation — reproducible inference. |
| `trust probes` lane | **trust-root** | Validates trust probes — trust root. |
| `queue watchdog` lane (new) | **reproducible-inference** | Detects a silent merge queue — process component; added by the Stage-3 PR from build/limbo-enforcers (7dd3969). |
| `stale-card reaper` lane (new) | **reproducible-inference** | Flags stale board cards — process component; added by the Stage-3 PR from build/limbo-enforcers (7dd3969). |
| `hand-step ledger` lane (new) | **reproducible-inference** | Records owner hand steps and flags repeats — process component; added by the Stage-3 PR from build/limbo-enforcers (7dd3969). |

## Per-Gate Planted-Failure Tests

### `data-accuracy` Gate

**Purpose:** Verifies the data pipeline produces correct, deterministic outputs; data integrity; and static analysis constraints.

**Planted failures:**
1. **Portability defect** — Plants a literal `~` home path in a Python file; the gate must refuse naming the file and path.
2. **CRLF artifact** — Plants a file with Windows line endings; the gate must refuse naming the file.
3. **Cross-module router violation** — Plants a router import outside `testing/`; the gate must refuse naming the violation.
4. **Client art in version control** — Plants a `.blp` or `.blte` file tracked by git; the gate must refuse naming the file.
5. **Stale data census row** — Plants a doc row that the code does not read; the gate must refuse naming the doc and code mismatch.
6. **Unattributed count** — Plants a published number with no SQL attribution; the gate must refuse naming the number.
7. **Gap ledger dedupe** — Plants duplicate keys in `gaps.json`; the gate must refuse naming the duplicate key.
8. **Precedence false-positive** — Plants a field missing a valid tier reference; the precedence gate must refuse naming the violation.

### `reproducible-inference` Gate

**Purpose:** Proves the inference engine is deterministic and produces byte-identical outputs; validates inference pipeline components.

**Planted failures:**
1. **Clock read** — Plants a script that reads `time.time()`; the determinism gate must refuse naming the clock read.
2. ** unordered ledger** — Plants a ledger file with entries out of order; the timeline module must refuse naming the disorder.
3. **Clock drift** — Plants a script that reads wall-clock time in a determinism-constrained context; the gate must refuse naming the clock usage.
4. **Missing import** — Plants a third-party import beside a local module; the intent corpus gate must refuse naming the dependency.
5. **Random source** — Plants a script using `random` or `uuid`; the intent corpus gate must refuse naming the source.
6. **Recipe KB drift** — Plants a recipe KB key mismatch; the stress suite must refuse naming the drift.
7. **Fake proof** — Plants a script that produces a false-positive pass without a named failure; the gate must refuse the pass.
8. **False not-applicable** — Plants a failing lane that reports not-applicable to dodge its failure; the gate must refuse the dodge and run the lane.

### `build-serve-health` Gate

**Purpose:** Ensures the build completes and the server responds correctly; validates static site generation and serving.

**Planted failures:**
1. **Build failure** — Plants a TOC reference to a missing `.lua` file; the addon release gate must refuse naming the missing file.
2. **Serve 404** — Plants a link that 404s; the link resolution gate must refuse naming the broken link.
3. **Stale route** — Plants a `/roadmap` entry pointing to a route that returns 409; the route freshness gate must refuse naming the stale route.
4. **Missing client fact** — Plants a page that references an unreadable client table; the client-block gate must refuse naming the table.
5. **Unreported gate** — Plants a gate that returns 0 but logs no output; the pulse gate must refuse naming the silent gate.
6. **Price history fake pass** — Plants a price history entry that doesn't recompute from the pinned build; the gate must refuse the pass.

### `trust-root` Gate

**Purpose:** Verifies the gate mechanism itself has not been tampered with; pins the bytes of the trust-root scripts.

**Planted failures:**
1. **Drifted trust-root script** — Plants a byte change in `trust_root.py`; the gate must refuse naming the file and expected vs actual digest.
2. **Drifted lane runner** — Plants a byte change in `highway.py`; the gate must refuse naming the file and expected vs actual digest.
3. **Missing trust-root script** — Deletes `merge_pr.py`; the gate must refuse naming the missing file.
4. **Drifted ruleset** — Plants a ruleset change via API; the gate must refuse naming the ruleset drift.
5. **Unpinned path** — Plants a path not in the PINNED tuple; the gate must refuse naming the unpinned path.
6. **False not-applicable on the merge path** — trustprobes.py plants a failing merge-path lane that reports not-applicable; the gate must refuse the bypass so a broken merge cannot slip through as skipped.
7. **Fake proof on the merge path** — trustprobes.py plants a fabricated green receipt for a red merge; the gate must refuse naming the fake proof.

## Ruleset Definition

**Branch protection on `main`:**
- Required checks (4): `data-accuracy`, `reproducible-inference`, `build-serve-health`, `trust-root` — the ruleset requires every check name the rebuilt pipeline defines; no gate category sits outside branch protection (charter item 21)
- The root-owned gatekeeper (`/usr/local/lib/notthott/trustgate.py`) remains the POST-merge re-pin enforcement, complementary to the required pre-merge `trust-root` check — never a substitute for it
- Ordering constraint: the ruleset turns on only after the rebuilt ci.yml lands on main (turning it on first strands every PR on check names that do not exist yet)
- No code-owner review required.
- Branch protection: main.

**Workflow checks (4):**
1. `data-accuracy` — matches `data-accuracy` gate
2. `reproducible-inference` — matches `reproducible-inference` gate
3. `build-serve-health` — matches `build-serve-health` gate
4. `trust-root` — matches `trust-root` gate (required pre-merge; the root gatekeeper re-pins post-merge)

**Fail-closed requirement:** A false `not-applicable` or fake proof must fail a check, never warn. Every gate's planted-failure test proves this.

## Sign-off binding and the signed set

**Binding the signature to the artifact.** The owner signs the Stage-1 text once. The Stage-1 signed set is the ci.yml text, the ruleset text, AND the adaptation diffs (charter, Execution sequence 3). The Stage-3 PR pins that signed set by sha256 in the PR body, and its own checks — run by `testing/signed_set_check.py` (*to be built inside the rebuild PR; its digest recorded in the root receipt*) — assert the landed required-check set, the workflow shape, and the gate-file diffs equal the signed set. Nothing merges on "close enough."

**The signed set covers every gate file the rebuild touches.** `testing/gates_parity.py` currently admits exactly two execution shapes (legacy, grouped) and refuses all others — "half-migrated is not a shape." A ci.yml with four per-category jobs is a third shape, so adapting `gates_parity.py` (and `testing/highway.py` if needed) ships IN the same rebuild PR, inside the signed set, with digests recorded — never as an unsigned follow-up that would be a gate change outside the owner's hand.

**The ruleset restore is proof, not assertion.** The Stage-3 restore captures the restored ruleset JSON in its receipt at `/usr/local/lib/notthott/ruleset.json`, verified with a ruleset-reading token, so "restored" is demonstrated rather than claimed.

**Gate-file adaptations ride the same PR.** `gates_parity.py` (pipeline shape), `highway.py` (executor), `testing/gates.py` (the three enforcer lanes), and `numbers_gate.py` (/stats coverage) adapt in the Stage-3 PR; their diffs are part of the Stage-1 signed set and their digests land in the ROOT step's receipt at `/usr/local/lib/notthott/root-receipt.json`.

## Gate Script Mapping

### `data-accuracy` wraps:

|- `testing/absence_gate.py` (refusal audit)
|- `testing/card_contract.py` (card contract validation)
|- `testing/census.py` (census audit)
|- `testing/capability_gate.py` (capability manifest)
|- `testing/claims.py` (claims audit)
|- `testing/coverage_gate.py` (data coverage)
|- `testing/data_census.py` (data census)
|- `testing/design_gate.py` (design system)
|- `testing/layout_gate.py` (layout gate)
|- `testing/docs_gate.py` (docs site-first)
|- `testing/no_model_gate.py` (no-model constraint)
|- `testing/numbers_gate.py` (numbers validation)
|- `testing/portability.py` (portability static scan)
|- `testing/style_gate.py` (style gate)
|- `testing/precedence_gate.py` (precedence validation)
|- `testing/refusal_census.py` (refusal census)
|- `testing/roadmap_gate.py` (roadmap projection)
|- `testing/roadmap_snapshot.py` (roadmap projection)
|- `testing/vendor_gate.py` (vendor no client art scan)
|- `testing/worker_env_gate.py` (worker environment)

### `reproducible-inference` wraps:

|- `testing/auction_stress.py` (auction stress)
|- `testing/autonomy_check.py` (autonomy check)
|- `testing/determinism.py` (determinism ratchet)
|- `testing/import_stress.py` (importer stress)
|- `testing/corpus_intake.py` (intent corpus intake)
|- `testing/torture_loop.py` (torture loop)
|- `testing/issue_links.py` (issues tracking)
|- `testing/learning_gate.py` (learning gate)
|- `testing/loop_export.py` (loop export)
|- `testing/loop_watchdog.py` (loop watchdog)
|- `testing/highway.py` (planted-failure self-test, plus ONE --full registry-parity witness run whose receipt gates_parity consumes — a witness, not the pipeline executor: the four jobs are the pipeline, and a red lane in the witness fails the check)
|- `testing/gates_parity.py` (pipeline parity)
|- `testing/search_eval.py` (search evaluation)
|- `testing/autonomy_runner.py` (autonomy runner)
|- `testing/hand_step_ledger.py` (hand-step ledger enforcer)
|- `testing/queue_watchdog.py` (queue watchdog enforcer)
|- `testing/stale_card_reaper.py` (stale-card reaper enforcer)
|- `testing/process_watchdog.py` (process watchdog)
|- `testing/agy_verdict.py` (AGY verdict)
|- `testing/agy_packet.py` (AGY packet)
|- `testing/pr_preflight.py` (PR preflight)
|- `testing/pr_triage.py` (PR triage)
|- `testing/torture_probe.py` (torture ledger)
|- `testing/money_contract.py` (money contract)
|- `testing/question_gate.py` (question corpus)
|- `testing/ask_eval.py` (ask evaluation)

### `build-serve-health` wraps:

|- `testing/addon_release.py` (addon release check)
|- `testing/avatar_geoset.py` (avatar geoset coverage)
|- `testing/changelog.py` (changelog parsing)
|- `testing/link_gate.py` (link resolution)
|- `testing/map_gate.py` (map gate + mapping coverage — both uses)
|- `testing/mapping_gate.py` (mapping coverage)
|- `testing/serve_gate.py` (serve gate)
|- `testing/site_gates.py` (site gates)
|- `testing/serve.py` (serve harness)
|- `testing/provenance_gate.py` (provenance gate — moved from reproducible-inference)
|- `testing/price_history_gate.py` (price history)
|- `testing/price_supply_gate.py` (price supply)
|- `testing/quest_log_coverage_gate.py` (quest log coverage)
|- `testing/trainer_services_gate.py` (trainer services)
|- `testing/reputation_standing_gate.py` (reputation standing)
|- `testing/item_repair_cost_gate.py` (repair cost)

### `trust-root` wraps:

|- `testing/autonomy_permit.py` (autonomy permit)
|- `testing/land.py` (lander)
|- `testing/merge_pr.py` (merge path)
|- `testing/promote.py` (promotion pin and page)
|- `testing/triage.py` (promotion filter)
|- `testing/trust_root.py` (pinned gate bytes check)

## Draft ci.yml

See `docs/intent/ci-rebuild/ci.yml` for the draft workflow file.
