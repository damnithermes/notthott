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

| Current Job/Step | Mapped To | Executed By | Reason |
|------------------|-----------|-------------|--------|
| `pipeline` job | **DELETE** | | Replaced by four dedicated gates. The grouped highway execution is now four separate gates. |
| `pipeline` → checkout | **DELETE** | | Not a gate; no planted failure. Checkout is infrastructure, not validation. |
| `pipeline` → Highway witness lane: one parallel `--full` run, receipt for `gates_parity.py` | **reproducible-inference** | `testing/highway.py` | Highway witness: the four jobs are the pipeline; this `--full` run produces the receipt `gates_parity.py` consumes; a red lane here fails the check (fail-closed). |
| `pipeline` → Highway receipt check | **reproducible-inference** | `testing/gates_parity.py` | Receipt verification by `gates_parity.py`: proves the registry ran exactly as expected, no lanes dropped, no extras added. |
| `pipeline` → (all per-lane step notes) | **DELETE** | | Individual lanes are now grouped under the four gates. |
| `portability (static)` job | **data-accuracy** | | Checks portability, determinism, and static analysis — all fall under data accuracy. |
| `portability` → Python is on the runner | **data-accuracy** | `testing/portability.py` | Infrastructure for data accuracy checks. |
| `portability` → self-test (every planted defect must be caught) | **data-accuracy** | `testing/portability.py` | Plants defects in static analysis; failure means data accuracy gate missed a problem. |
| `portability` → scan the tree | **data-accuracy** | `testing/portability.py` | Static scan of tree for portability issues. |
| `vendor (no client art in version control)` job | **data-accuracy** | | Verifies vendor directory integrity — data integrity check. |
| `vendor` → Python is on the runner | **data-accuracy** | `testing/vendor_gate.py` | Infrastructure for data accuracy checks. |
| `vendor` → self-test (planted art must be caught) | **data-accuracy** | `testing/vendor_gate.py` | Plants vendor violations; failure means gate missed a problem. |
| `vendor` → scan the tracked tree | **data-accuracy** | `testing/vendor_gate.py` | Scans for client art violations. |
| `loop-watchdog` lane | **reproducible-inference** | `testing/loop_watchdog.py` | Validates loop watchdog behavior — inference pipeline component. |
| `process-watchdog` lane | **reproducible-inference** | `testing/agy_verdict.py`, `testing/process_watchdog.py` | Validates process watchdog and AGY verdict behavior — inference pipeline component. |
| `determinism ratchet` lane | **reproducible-inference** | `testing/determinism.py` | Verifies determinism of capability audit — core inference contract. |
| `preflight` lane | **reproducible-inference** | `testing/agy_packet.py`, `testing/pr_preflight.py` | Validates pull request preflight and AGY packet behavior — inference pipeline component. |
| `pr-triage` lane | **reproducible-inference** | `testing/pr_triage.py` | Validates PR triage behavior — inference pipeline component. |
| `importer mutation suite` lane | **reproducible-inference** | `testing/import_stress.py` | Tests importer determinism — inference pipeline component. |
| `addon-release-gate` lane | **build-serve-health** | `testing/addon_release.py` | Validates addon build and TOC — build health check. |
| `checker self-test` lane | **reproducible-inference** | `wow-leveling/router/scripts/smoke_check.py` | Validates checker behavior — inference pipeline component. |
| `golden draft passes` lane | **reproducible-inference** | `wow-leveling/router/scripts/smoke_check.py` | Validates golden draft output — inference pipeline component. |
| `turn-in zones resolve` lane | **reproducible-inference** | `wow-leveling/router/scripts/quest_endpoints.py` | Validates quest endpoints — inference pipeline component. |
| `zone exclusions` lane | **reproducible-inference** | `wow-leveling/router/scripts/char_guide.py` | Validates zone exclusion logic — inference pipeline component. |
| `gps route scripts` lane | **reproducible-inference** | `wow-leveling/router/scripts/gps/forge_plan.py` | Validates GPS route planning — inference pipeline component. |
| `auction scope` lane | **reproducible-inference** | `wow-auction/router/scripts/ah_settings.py` | Validates auction pricing and planning — inference pipeline component. |
| `docs: site-first` lane | **data-accuracy** | `testing/docs_gate.py` | Validates documentation site-first intent — data accuracy. |
| `promote` lane | **trust-root** | `testing/promote.py` | Validates promotion pin and page — trust root mechanism. |
| `data census` lane | **data-accuracy** | `testing/data_census.py` | Validates data census matches doc — data accuracy. |
| `roadmap projection` lane | **data-accuracy** | `testing/roadmap_snapshot.py`, `testing/roadmap_gate.py` | Validates roadmap snapshot and gate against doc and matrix — data accuracy. |
| `claims` lane | **data-accuracy** | `testing/claims.py` | Validates every assertion names its falsifier — data accuracy. |
| `claims debt` lane | **data-accuracy** | `testing/claims.py` | Validates claims debt audit — data accuracy. |
| `route freshness` lane | **build-serve-health** | `testing/serve_gate.py` | Validates route freshness — build/serve health check. |
| `live half monitor` lane | **build-serve-health** | `testing/serve_gate.py` | Validates live monitoring — build/serve health check. |
| `torture ledger` lane | **reproducible-inference** | `testing/torture_probe.py` | Validates torture ledger identity machine — inference pipeline component. |
| `autonomy permit` lane | **trust-root** | `testing/autonomy_permit.py` | Validates autonomy permit rules — trust root mechanism. |
| `autonomy runner` lane | **reproducible-inference** | `testing/autonomy_runner.py` | Validates autonomy runner cycle — inference pipeline component. |
| `census` lane | **data-accuracy** | `testing/census.py` | Validates census canaries — data accuracy. |
| `worker lanes` lane | **data-accuracy** | `testing/data_census.py` | Validates worker lane constraints — data accuracy. |
| `worker env` lane | **data-accuracy** | `testing/worker_env_gate.py` | Validates worker environment — data accuracy. |
| `card contract` lane | **data-accuracy** | `testing/card_contract.py` | Validates card body contracts — falsifiability over process artifacts. |
| `merge_pr` lane | **trust-root** | `testing/merge_pr.py` | Validates merge path — trust root mechanism. |
| `changelog` lane | **build-serve-health** | `testing/changelog.py` | Validates changelog parsing — build health check. |
| `lander` lane | **trust-root** | `testing/land.py` | Validates lander integration — trust root mechanism. |
| `stress suite` lane | **reproducible-inference** | `testing/auction_stress.py` | Validates stress suite determinism — inference pipeline component. |
| `lab` lane | **reproducible-inference** | `lab/auction/forge.py` | Validates auction lab invariants — inference pipeline component. |
| `pulse` lane | **reproducible-inference** | `testing/loop_export.py` | Validates pulse loop export replay and refusals — runs in `reproducible-inference` (`testing/loop_export.py --self-test` + `--replay`). |
| `Notthott phases` lane | **build-serve-health** | `testing/site_gates.py` | Validates read-model search join, view completeness, and golden pages — runs in `build-serve-health` (`testing/site_gates.py`). |
| `NPC map page` lane | **build-serve-health** | `testing/map_gate.py` | Validates NPC map rendering — build/serve health check. |
| `link resolution` lane | **build-serve-health** | `testing/link_gate.py` | Validates link resolution — build/serve health check. |
| `numbers` lane | **data-accuracy** | `testing/numbers_gate.py` | Validates published numbers — data accuracy. |
| `coverage sweep` lane | **data-accuracy** | `testing/coverage_gate.py` | Validates coverage against pinned build — data accuracy. |
| `no model gate` lane | **data-accuracy** | `testing/no_model_gate.py` | Validates no-model constraint — data accuracy. |
| `intent corpus` lane | **reproducible-inference** | `testing/corpus_intake.py` | Validates intent corpus resolution — inference pipeline component. |
| `timeline module` lane | **reproducible-inference** | `wow-timeline/tests/test_ledger.py` | Validates timeline determinism — inference pipeline component. |
| `client build watcher` lane | **data-accuracy** | `wow-sync/router/scripts/client_build_probe.py` | Validates client build watcher — data accuracy. |
| `forge gamedata` lane | **data-accuracy** | `wow-sync/router/scripts/fetch_pages.py` | Validates gamedata file fetch — data accuracy. |
| `quest-only drop overlay` lane | **data-accuracy** | `wow-sync/router/scripts/test_item_source_overlay.py` | Validates quest-only drop handling — data accuracy. |
| `capability manifest` lane | **data-accuracy** | `testing/capability_gate.py` | Validates capability manifest — data accuracy. |
| `data coverage` lane | **data-accuracy** | `testing/coverage_gate.py` | Validates data coverage mapping — data accuracy. |
| `design system` lane | **data-accuracy** | `testing/design_gate.py` | Validates design system — data accuracy. |
| `color specificity` lane | **data-accuracy** | `testing/style_gate.py` | Validates color specificity rules — data accuracy. |
| `demand` lane | **reproducible-inference** | `testing/learning_gate.py` | Validates demand retrieval — inference pipeline component. |
| `gap ledger` lane | **reproducible-inference** | `testing/learning_gate.py` | Validates gap ledger state machine, evidence digests, dedupe, and caps — runs in `reproducible-inference` (`testing/learning_gate.py`). |
| `promoter` lane | **trust-root** | `testing/trust_root.py` | Validates promoter decision path — trust root mechanism. |
| `merge path` lane | **trust-root** | `testing/trust_root.py` | Validates merge path canaries — trust root mechanism. |
| `trust root` lane (t_e4abd4b6) | **trust-root** | `testing/trust_root.py` | Validates pinned gate bytes match manifest — trust root mechanism. |
| `precedence` lane | **data-accuracy** | `testing/precedence_gate.py` | Validates precedence of fields — data accuracy. |
| `quest log coverage` lane | **build-serve-health** | `testing/quest_log_coverage_gate.py` | Validates quest log coverage — build/serve health. |
| `trainer services` lane | **build-serve-health** | `testing/trainer_services_gate.py` | Validates trainer services — build/serve health. |
| `reputation standing` lane | **build-serve-health** | `testing/reputation_standing_gate.py` | Validates reputation standing — build/serve health. |
| `item repair cost` lane | **build-serve-health** | `testing/item_repair_cost_gate.py` | Validates item repair cost — build/serve health. |
| `price history` lane | **build-serve-health** | `testing/price_history_gate.py` | Validates price history — build/serve health. |
| `price supply` lane | **build-serve-health** | `testing/price_supply_gate.py` | Validates price supply — build/serve health. |
| `provenance` lane | **build-serve-health** | `testing/provenance_gate.py` | Validates provenance — build/serve health. |
| `learning` lane | **reproducible-inference** | `testing/learning_gate.py` | Validates learning gate — reproducible inference. |
| `search eval` lane | **reproducible-inference** | `testing/search_eval.py` | Validates search evaluation — reproducible inference. |
| `ask eval` lane | **reproducible-inference** | `testing/ask_eval.py` | Validates ask evaluation — reproducible inference. |
| `trust probes` lane | **trust-root** | `testing/trustprobes.py` | Validates trust probes — trust root. |
| `signed set check` lane (new) | **trust-root** | `testing/signed_set_check.py` | Verifies landed `.github/workflows/ci.yml`, `ruleset.json`, adaptation patches, and its own bytes against `docs/intent/ci-rebuild/signed-manifest.json` — trust root. |
| `queue watchdog` lane (new) | **reproducible-inference** | `testing/queue_watchdog.py` | Detects a silent merge queue — process component; added by the Stage-3 PR from build/limbo-enforcers (7dd3969). |
| `stale-card reaper` lane (new) | **reproducible-inference** | `testing/stale_card_reaper.py` | Flags stale board cards — process component; added by the Stage-3 PR from build/limbo-enforcers (7dd3969). |
| `hand-step ledger` lane (new) | **reproducible-inference** | `testing/hand_step_ledger.py` | Records owner hand steps and flags repeats — process component; added by the Stage-3 PR from build/limbo-enforcers (7dd3969). |
| `absence` lane | **data-accuracy** | `testing/absence_gate.py` | Validates the six judged absence surfaces and their wording rules — data accuracy. |
| `layout` lane | **data-accuracy** | `testing/layout_gate.py` | Validates layout invariants and property constraints — data accuracy. |
| `refusal census` lane | **data-accuracy** | `testing/refusal_census.py` | Audits route refusal classification, freshness bounds, and `/roadmap` consistency — data accuracy. |
| `avatar geoset` lane | **build-serve-health** | `testing/avatar_geoset.py` | Validates avatar geoset coverage and rendering assets — build/serve health. |
| `mapping coverage` lane | **build-serve-health** | `testing/mapping_gate.py` | Sweeps renderer lookup tables against the pinned build's recorded values — build/serve health. |
| `serve harness` lane | **build-serve-health** | `testing/serve.py` | CLI probe for the loopback HTTP serving harness (exercised end to end by `link_gate.py`) — build/serve health. |
| `promotion filter (triage)` lane | **trust-root** | `testing/triage.py` | Validates promotion filter self-test and bindings — trust root mechanism. |
| `autonomy check` lane | **reproducible-inference** | `testing/autonomy_check.py` | Validates autonomy-loop iteration chain and frozen conditions — inference pipeline component. |
| `issue links` lane | **reproducible-inference** | `testing/issue_links.py` | Verifies every merged PR links an issue or explicit rationale — inference pipeline component. |
| `money contract` lane | **reproducible-inference** | `testing/money_contract.py` | Validates deterministic copper/money formatting and contract invariants — inference pipeline component. |
| `question corpus` lane | **reproducible-inference** | `testing/question_gate.py` | Validates the 62-question player demand corpus integrity and path classification — inference pipeline component. |
| `torture loop` lane | **reproducible-inference** | `testing/torture_loop.py` | CLI probe for the torture loop driver (live run requires vendored Polestar) — inference pipeline component. |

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
7. **Precedence false-positive** — Plants a field missing a valid tier reference; the precedence gate must refuse naming the violation.

### `reproducible-inference` Gate

**Purpose:** Proves the inference engine is deterministic and produces byte-identical outputs; validates inference pipeline components.

**Planted failures:**
1. **Clock read** — Plants a script that reads `time.time()`; the determinism gate must refuse naming the clock read.
2. **Unordered ledger** — Plants a ledger file with entries out of order; the timeline module must refuse naming the disorder.
3. **Clock drift** — Plants a script that reads wall-clock time in a determinism-constrained context; the gate must refuse naming the clock usage.
4. **Missing import** — Plants a third-party import beside a local module; the intent corpus gate must refuse naming the dependency.
5. **Random source** — Plants a script using `random` or `uuid`; the intent corpus gate must refuse naming the source.
6. **Recipe KB drift** — Plants a recipe KB key mismatch; the stress suite must refuse naming the drift.
7. **Fake proof** — Plants a script that produces a false-positive pass without a named failure; the gate must refuse the pass.
8. **False not-applicable** — Plants a failing lane that reports not-applicable to dodge its failure; the gate must refuse the dodge and run the lane.
9. **Gap ledger dedupe** — Plants duplicate keys in `gaps.json`; `testing/learning_gate.py` must refuse naming the duplicate key.
10. **Unreported gate (the pulse gate)** — Plants a gate that returns 0 but logs no output; `testing/loop_export.py` must refuse naming the silent gate.

### `build-serve-health` Gate

**Purpose:** Ensures the build completes and the server responds correctly; validates static site generation and serving.

**Planted failures:**
1. **Build failure** — Plants a TOC reference to a missing `.lua` file; the addon release gate must refuse naming the missing file.
2. **Serve 404** — Plants a link that 404s; the link resolution gate must refuse naming the broken link.
3. **Stale route** — Plants a `/roadmap` entry pointing to a route that returns 409; the route freshness gate must refuse naming the stale route.
4. **Missing client fact** — Plants a page that references an unreadable client table; the client-block gate must refuse naming the table.
5. **Price history fake pass** — Plants a price history entry that doesn't recompute from the pinned build; the gate must refuse the pass.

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

**Branch protection on `main` (`docs/intent/ci-rebuild/ruleset.json`, real GitHub Rulesets API payload):**
- Target: `branch`, conditions: `refs/heads/main`, enforcement: `active`
- **No admin bypass:** `bypass_actors: []` — admins are included in enforcement
- Rules:
  - `required_status_checks` (`strict_required_status_checks_policy: true`) with the 4 contexts: `data-accuracy`, `reproducible-inference`, `build-serve-health`, `trust-root` — every check name the rebuilt pipeline defines; no gate category sits outside branch protection (charter item 21)
  - `pull_request` (`required_approving_review_count: 0`, `require_code_owner_review: false`, `allowed_merge_methods: ["squash"]`)
  - `non_fast_forward` (block force pushes)
  - `deletion` (block branch deletion)
  - `required_linear_history`
- The root-owned gatekeeper (`/usr/local/lib/notthott/trustgate.py`) remains the POST-merge re-pin enforcement, complementary to the required pre-merge `trust-root` check — never a substitute for it
- Ordering constraint: the ruleset turns on only after the rebuilt ci.yml lands on main (turning it on first strands every PR on check names that do not exist yet)

**Workflow checks (4):**
1. `data-accuracy` — matches `data-accuracy` gate
2. `reproducible-inference` — matches `reproducible-inference` gate
3. `build-serve-health` — matches `build-serve-health` gate
4. `trust-root` — matches `trust-root` gate (required pre-merge; the root gatekeeper re-pins post-merge)

**Fail-closed requirement:** A false `not-applicable` or fake proof must fail a check, never warn. Every gate's planted-failure test proves this.

## Sign-off binding and the signed set

**Binding the signature to the artifact.** The owner signs the Stage-1 text once. The Stage-1 signed set is the `ci.yml` text, the `ruleset.json` payload, the adaptation patches under `docs/intent/ci-rebuild/signed-adaptations/`, the post-patch landed target files those patches produce against `base_commit` (`aaa74f982cf8ab7c2cdd158ee87a478dde43cf0e`, pinned in full in the manifest), the verifier `testing/signed_set_check.py` itself, and the sha256 digest manifest `docs/intent/ci-rebuild/signed-manifest.json` whose digests Douglas's signature covers (charter, Execution sequence 1 & 3). The Stage-3 PR pins that signed set by sha256 in the PR body, and its own checks — run by `testing/signed_set_check.py` (shipped in this Stage-1 signed set; its own bytes verified against `signed-manifest.json` on every `--check` run and recorded in the root receipt) — verify `git apply --check` of every adaptation patch against a scratch worktree of `base_commit`, assert every patch digest and every post-patch landed target file's sha256 matches `signed-manifest.json`, and assert the landed `.github/workflows/ci.yml`, `ruleset.json`, verifier bytes, required-check set, workflow shape, self-tests, and gate script coverage match. Nothing merges on "close enough."

**Landed workflow target vs branch rehearsal.** In Stage-3 (landed `.github/workflows/ci.yml`), `signed_set_check.py --check` ALWAYS validates the landed workflow at `.github/workflows/ci.yml` (`python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json`), never the draft under `docs/intent/ci-rebuild/ci.yml`. During pre-Stage-3 branch rehearsal on `spec/ci-rebuild` (before `.github/workflows/ci.yml` is replaced), the target workflow path is passed explicitly as an argument (`python3 testing/signed_set_check.py --check docs/intent/ci-rebuild/ci.yml docs/intent/ci-rebuild/ruleset.json`), while landed target files in the working tree are verified against the exact same post-patch digests in `signed-manifest.json`.

**The signed set covers every gate file the rebuild touches.** `testing/gates_parity.py` admits three execution shapes (`legacy`, `grouped`, `four-job`) and refuses all others fail-closed as `unknown` — "half-migrated is not a shape." Adapting `gates_parity.py`, `testing/autonomy_permit.py` (alongside `testing/merge_pr.py`'s ruleset docstring and `docs/qa/autonomy/permits/stale-ruleset-paragraph.json` via `autonomy_permit-4job-checks.patch`), `testing/gates.py` (the three enforcer lanes + full-text patches for `queue_watchdog.py`, `stale_card_reaper.py`, `hand_step_ledger.py`), `numbers_gate.py` (`/stats` fixture + `--live-stats` coverage), and `testing/trust_root.py` (extending `PINNED` + its replay fixture to cover the new Stage-1 trust surface) ships IN the same rebuild PR, inside the signed set, with patch and post-patch target digests recorded in `signed-manifest.json` and the root receipt — never as an unsigned follow-up that would be a gate change outside the owner's hand. `testing/highway.py` needs no adaptation patch because it runs unchanged as the `--full --json --receipt` registry-parity witness in `reproducible-inference` (reconciling Charter Execution Sequence 1 and 3).

### Autonomy Permit Check-Name Parity

- **Where the permit names the four checks:** `testing/autonomy_permit.py` defines `REQUIRED_CHECKS = ("data-accuracy", "reproducible-inference", "build-serve-health", "trust-root")` alongside the matching `CANONICAL_RULESET_CLAIM` and `CANONICAL_PARAGRAPH`; `docs/qa/autonomy/permits/stale-ruleset-paragraph.json` records the four-check gate contract; and `testing/merge_pr.py`'s module docstring spells the same four required check names read by `autonomy_permit.py`'s live-check drift detector. All three files are repo-owned and ship together in `docs/intent/ci-rebuild/signed-adaptations/autonomy_permit-4job-checks.patch` with `patch_sha256` and post-patch target digests pinned in `docs/intent/ci-rebuild/signed-manifest.json`.
- **Which gates enforce the parity:**
  - `testing/gates_parity.py` (`reproducible-inference` job) calls `check_permit_names(FOUR_JOBS)` in `four-job` mode — the exact mirror of `check_permit_names(REQUIRED)` in `legacy`/`grouped` mode — and proves it with planted-failure self-tests (a legacy three-check permit under a four-job workflow goes RED naming all four missing checks; a four-check permit passes).
  - `testing/autonomy_permit.py` (`trust-root` job and the `reproducible-inference` highway witness) runs `--self-test`, `--check-permits`, and `--check-live`, re-reading all four names in `REQUIRED_CHECKS` from `.github/workflows/ci.yml` and `testing/merge_pr.py` and exiting 1 on any drift (including a legacy three-check workflow). During pre-Stage-3 branch rehearsal before `.github/workflows/ci.yml` is replaced, `--ci docs/intent/ci-rebuild/ci.yml` (or a scratch Stage-3 tree) targets the draft workflow; in Stage-3 CI, `--ci` is omitted so `.github/workflows/ci.yml` is always checked.

### `/stats` Enforcement Boundary (Fixture vs Live Read Model)

- **CI fixture scope (`data-accuracy`):** `ci.yml` runs `python3 testing/numbers_gate.py` against the committed read-model fixture (`testing/fixtures/chat-read-model/read.db`, build pin `1.60.1.71139`). That run proves the **21** `/stats` figures the seeded fixture can prove (40 claims total across 17 seeded pages) and does not fake live coverage in CI because the runner has no live read model.
- **Host-side live scope (all 34 figures):** the remaining **13** `/stats` figures — and the full **34** figures end to end — are proven by `--live-stats` against the live read model on the host during the Stage-4 workability test and in every post-arming gate run on the host:
  ```bash
  python3 testing/numbers_gate.py --live-stats --read-db <live wow_read.db>
  ```
  pinned to build `1.60.1.71139` (`read_model_meta.build` and `client_build` must both equal `1.60.1.71139`; build drift refuses fail-closed).
- **Future work (not part of this signed set):** extending the committed read-model fixture so CI's fixture run covers all 34 `/stats` figures is deferred follow-up work, honestly marked as outside this signed set.

### Post-Stage-3 Trust-Root Pinning (`testing/trust_root.py`)

`docs/intent/ci-rebuild/signed-adaptations/trust_root-pins.patch` extends `testing/trust_root.py`'s `PINNED` tuple (and updates `testing/fixtures/trust-root/cases.json` to match) so post-Stage-3 pin checks cover the entire new trust surface — `testing/signed_set_check.py`, `docs/intent/ci-rebuild/signed-manifest.json`, `docs/intent/ci-rebuild/ruleset.json`, and the three limbo-enforcer scripts — alongside the 18 existing pinned files (24 paths total). `ci.yml`'s `trust-root` job already runs `python3 testing/trust_root.py --self-test` and `python3 testing/trust_root.py --delta`, so no workflow invocation change is needed.

Resulting `PINNED` tuple in `testing/trust_root.py`:

```python
PINNED = (
    "testing/merge_pr.py",
    "testing/pr_preflight.py",
    "testing/process_watchdog.py",
    "testing/land.py",
    "testing/triage.py",
    "testing/trust_root.py",
    "testing/trustprobes.py",
    "testing/repin_trust_root.py",
    "testing/highway.py",
    "testing/gates.py",
    "testing/portability.py",
    "testing/vendor_gate.py",
    "testing/determinism.py",
    ".determinism.toml",
    "testing/gates_parity.py",
    "testing/ci_steps.py",
    ".github/workflows/ci.yml",
    "CODEOWNERS",
    "testing/signed_set_check.py",
    "docs/intent/ci-rebuild/signed-manifest.json",
    "docs/intent/ci-rebuild/ruleset.json",
    "testing/queue_watchdog.py",
    "testing/stale_card_reaper.py",
    "testing/hand_step_ledger.py",
)
```

Note on the root gatekeeper: `/usr/local/lib/notthott/trustgate.py` (sourced from `ops/trustgate/trustgate.py`) keeps its own hard-coded `PINNED` and `REQUIRED_CHECKS` tuples outside repository PR control; syncing those root-installed tuples to match the four required checks and the 24-file pin set is performed under Douglas's hand during the Stage-3 batched root install/reseed step.

**The ruleset restore is proof, not assertion.** The Stage-3 restore captures the restored ruleset JSON in its receipt at `/usr/local/lib/notthott/ruleset.json`, verified with a ruleset-reading token, so "restored" is demonstrated rather than claimed.

## Stage-3 Runbook Note: trustprobes Entry Gate

`python3 testing/trustprobes.py` **19/19 green (`HOLDS`)** is verified immediately **AFTER** the owner's batched root step (install, reseed, ruleset armed), as the **Stage-4 entry gate**.

- **Pre-arming behavior is expected and must not be weakened:** while the ruleset is unarmed prior to the owner's batched root step, `L3-live-verify` correctly fails (`trust-root-ruleset-unreadable: the ruleset could not be read; an unverified definition of green is not a pass`). `L3-live-verify` MUST NOT be weakened, skipped, or downgraded to green pre-arming.
- **Pre-arming checks:** `python3 testing/trustprobes.py --self-test` (8/8) and `python3 testing/trustprobes.py --replay testing/fixtures/trustprobes/manifest-refusals.json` (8/8) verify the probe suite offline.
- **Stage-4 entry gate:** immediately after the owner executes the batched root step, run `python3 testing/trustprobes.py` and confirm **19/19 pass (`HOLDS`)** before starting the Stage-4 workability test.
- **The count is 19, not 18.** The nineteenth registered probe is `p_ruleset_fingerprint_parity` (added with the canonical fingerprint, commit `b68d9ff`): it hashes an admin-shaped ruleset payload and a non-admin one and requires both implementations to produce the same fingerprint, so a pin written by root can verify under CI's identity. The earlier count of 18 predates it. `.github/workflows/ci.yml` still carries a comment saying "18/18" — that file is both a pinned file and part of the signed set, so a comment edit costs a re-pin and a signed-set regeneration, which is not worth it; quote the run, not the comment.

## Gate Script Mapping

### `data-accuracy` wraps:
- `testing/absence_gate.py` (refusal audit)
- `testing/card_contract.py` (card contract validation)
- `testing/census.py` (census audit)
- `testing/capability_gate.py` (capability manifest)
- `testing/claims.py` (claims audit)
- `testing/coverage_gate.py` (data coverage)
- `testing/data_census.py` (data census)
- `testing/design_gate.py` (design system)
- `testing/layout_gate.py` (layout gate)
- `testing/docs_gate.py` (docs site-first)
- `testing/no_model_gate.py` (no-model constraint)
- `testing/numbers_gate.py` (numbers validation)
- `testing/portability.py` (portability static scan)
- `testing/style_gate.py` (style gate)
- `testing/precedence_gate.py` (precedence validation)
- `testing/refusal_census.py` (refusal census)
- `testing/roadmap_gate.py` (roadmap projection)
- `testing/roadmap_snapshot.py` (roadmap projection)
- `testing/vendor_gate.py` (vendor no client art scan)
- `testing/worker_env_gate.py` (worker environment)
- `wow-sync/router/scripts/client_build_probe.py` (executed by `data-accuracy`: client build watcher `--self-test`)
- `wow-sync/router/scripts/fetch_pages.py` (executed by `data-accuracy`: client pages fetch `--self-test`)
- `wow-sync/router/scripts/test_item_source_overlay.py` (executed by `data-accuracy`: quest-only drop overlay)

### `reproducible-inference` wraps:
- `testing/auction_stress.py` (auction stress)
- `testing/autonomy_check.py` (autonomy check)
- `testing/determinism.py` (determinism ratchet)
- `testing/import_stress.py` (importer stress)
- `testing/corpus_intake.py` (intent corpus intake)
- `testing/torture_loop.py` (torture loop)
- `testing/issue_links.py` (issues tracking)
- `testing/learning_gate.py` (learning gate)
- `testing/loop_export.py` (loop export)
- `testing/loop_watchdog.py` (loop watchdog)
- `testing/highway.py` (planted-failure self-test, plus ONE --full registry-parity witness run whose receipt gates_parity consumes — a witness, not the pipeline executor: the four jobs are the pipeline, and a red lane in the witness fails the check)
- `testing/gates_parity.py` (pipeline parity)
- `testing/search_eval.py` (search evaluation)
- `testing/autonomy_runner.py` (autonomy runner)
- `testing/hand_step_ledger.py` (hand-step ledger enforcer)
- `testing/queue_watchdog.py` (queue watchdog enforcer)
- `testing/stale_card_reaper.py` (stale-card reaper enforcer)
- `testing/process_watchdog.py` (process watchdog)
- `testing/agy_verdict.py` (AGY verdict)
- `testing/agy_packet.py` (AGY packet)
- `testing/pr_preflight.py` (PR preflight)
- `testing/pr_triage.py` (PR triage)
- `testing/torture_probe.py` (torture ledger)
- `testing/money_contract.py` (money contract)
- `testing/question_gate.py` (question corpus)
- `testing/ask_eval.py` (ask evaluation)
- `wow-leveling/router/scripts/smoke_check.py` (executed by `reproducible-inference` x2: checker `--self-test` and golden draft pass)
- `wow-leveling/router/scripts/quest_endpoints.py` (executed by `reproducible-inference`: turn-in zones resolve `--self-test`)
- `wow-leveling/router/scripts/char_guide.py` (executed by `reproducible-inference`: zone exclusions `--self-test`)
- `wow-leveling/router/scripts/gps/forge_plan.py` (executed by `reproducible-inference`: GPS route planning `--self-test` and canary plan)
- `wow-auction/router/scripts/ah_settings.py` (executed by `reproducible-inference`: auction scope `--self-test` and canary scope)
- `lab/auction/forge.py` (executed by `reproducible-inference`: auction lab scenario forge)
- `wow-timeline/tests/test_ledger.py` (executed by `reproducible-inference`: timeline ledger `--self-test` and contract check)

### `build-serve-health` wraps:
- `testing/addon_release.py` (addon release check)
- `testing/avatar_geoset.py` (avatar geoset coverage)
- `testing/changelog.py` (changelog parsing)
- `testing/link_gate.py` (link resolution)
- `testing/map_gate.py` (map gate + mapping coverage — both uses)
- `testing/mapping_gate.py` (mapping coverage)
- `testing/serve_gate.py` (serve gate)
- `testing/site_gates.py` (site gates)
- `testing/serve.py` (serve harness)
- `testing/provenance_gate.py` (provenance gate — moved from reproducible-inference)
- `testing/price_history_gate.py` (price history)
- `testing/price_supply_gate.py` (price supply)
- `testing/quest_log_coverage_gate.py` (quest log coverage)
- `testing/trainer_services_gate.py` (trainer services)
- `testing/reputation_standing_gate.py` (reputation standing)
- `testing/item_repair_cost_gate.py` (repair cost)

### `trust-root` wraps:
- `testing/autonomy_permit.py` (autonomy permit)
- `testing/land.py` (lander `--self-test`)
- `testing/merge_pr.py` (merge path `--self-test` canaries; live usage requires `<pr>` per AGENTS.md)
- `testing/promote.py` (promotion pin and page `--self-test`)
- `testing/triage.py` (promotion filter `--self-test` and `--check-bindings`)
- `testing/trust_root.py` (pinned gate bytes delta and `--self-test`)
- `testing/trustprobes.py` (falsification probes for the shipped trust root — `--self-test`, `--replay`, and full 19/19 post-arming)
- `testing/signed_set_check.py` (signed-set manifest sha256, landed workflow, ruleset, and own-bytes verification)

## Draft ci.yml

The canonical draft workflow lives in `docs/intent/ci-rebuild/ci.yml` — this spec deliberately embeds no duplicate copy, so the two can never drift apart. The current text is bound by `workflow_sha256` `2b393a815aa8dbc4a5a004390d08a8cd6bccdc17497a23ab30912ecda97ab465` in `docs/intent/ci-rebuild/signed-manifest.json`, verified by `testing/signed_set_check.py --check` (which hashes the file itself; it does not read this spec).
