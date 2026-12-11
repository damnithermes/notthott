# Gate intent register

This is a census, not permission to change what passing means. The unit is a
`testing/gates.py` **lane**, even when it runs several scripts. All registry IDs
appear exactly once below. The workflow-only `signed_set_check` supplement is
separately discovered from its actual check command; it is not a new highway lane.
The pipeline remains the same hardened seven-job shape.

## Classification and enforcement

- **property** recomputes behaviour or proves a planted defect goes red.
- **coverage** requires every member of an authoritative set to have a row.
- **identity** can refuse because bytes or digests differ. Its property, escape,
  digest boundary and benign-change canary must all be explicit. A data digest
  is a provenance boundary, not evidence that equivalent data is malicious.
  Existing data-byte boundaries below are exposed, not newly authorised; their
  policy fit needs review by the owning gate's card if they obstruct iteration.

Run `python3 testing/gate_intent.py` for bidirectional name parity and field
validation, `--self-test` for planted defects, and `--canary` to reproduce the
three observations below without editing a signed file. The checker inspects
AST calls in every Python script directly named by a lane, plus shell digest
tools. A newly discovered hash user needs an identity row or a **report-only:**
justification distinguishing hash production from a veto. This conservative
tripwire does not prove arbitrary transitive code or semantic equivalence;
imports/dynamic shell dispatch still need review. A property lane cannot be
silently left unclassified just because its ID lacks the word digest.

Scope refinement on card t_72b5b526: only digest-refusing lanes need the full
identity record. Other rows give a short purpose/justification and `-` for fields
that do not apply. `not run` is unmeasured, never a claimed pass. Observations
were made at base 19e85203b using real checker functions/CLI on disposable inputs;
they do not assert that the host's whole gate suite is green.

## Census

| gate | class | property | escape | digest | canary |
|---|---|---|---|---|---|
| python-is-on-the-runner | property | Python is on the runner. | - | - | - |
| loop-watchdog-self-test-every-planted-silence-must-be-named | identity | A watchdog measurement must refer to the same corpus as its baseline. | Re-run the watchdog baseline over the changed corpus. | Corpus digest binds the measurement payload. | Append whitespace to corpus JSON; not run. |
| process-watchdog-self-test-planted-skill-use-failures-must-be-na | property | Process watchdog self-test (planted skill-use failures must be named). | - | report-only: Request/cache addressing and reported output hashes; no fixed source-byte approval boundary. | - |
| determinism-ratchet-ast-capability-audit-frozen-identities | property | Determinism ratchet (AST capability audit, frozen identities). | - | - | - |
| preflight-self-test-a-body-ci-would-refuse-is-refused-locally | property | Preflight self-test (a body CI would refuse is refused locally). | - | report-only: Packet identifiers and provenance hashes; tests require inputs to vary, not to remain fixed. | - |
| pr-triage-self-test-every-planted-pr-state-must-be-named | property | PR triage self-test (every planted PR state must be named). | - | report-only: Digest is the self-test read-only-state witness; triage does not approve frozen source bytes. | - |
| importer-mutation-suite | property | Importer mutation suite. | - | - | - |
| addon-release-gate-toc-attribution-lua-parse | property | Addon release gate (TOC, attribution, Lua parse). | - | - | - |
| checker-self-test-must-fail-on-planted-defects | identity | Guide evidence must name the exact guide bytes checked. | Re-draft guides and evidence; smoke_check.py --dir DIR --record refreshes the fixture after review. | Guide bytes are the evidence boundary, not the prose meaning. | Comment in guide: REFUSED by the same smoke checker; observed via golden-draft canary. |
| golden-draft-passes-the-checker | identity | Guide evidence must name the exact guide bytes checked. | Re-draft guides and evidence; smoke_check.py --dir DIR --record refreshes the fixture after review. | Guide bytes are the evidence boundary, not the prose meaning. | Comment in guide: REFUSED, same red as a content change; --canary observed. |
| turn-in-zones-resolve-regression-for-trusting-quest-zone | property | Turn-in zones resolve (regression for trusting quest.zone). | - | report-only: Census digest is printed or recorded, not compared to veto a changed source. | - |
| zone-exclusions-keep-the-chain-linked | property | Zone exclusions keep the chain linked. | - | report-only: Draft and evidence hashes are produced; this invocation tests chain behaviour. | - |
| gps-route-scripts-plan-from-route-data | property | gps route scripts plan from route data. | - | - | - |
| auction-scope-prices-planner-no-hardcoded-identity | property | Auction scope, prices, planner, no hardcoded identity. | - | report-only: Settings hashes are provenance and shape checks, not a frozen value. | - |
| docs-site-first-any-player-intent | identity | Docs: site-first, any-player intent; the repin wrapper must expect the gatekeeper this tree ships. | Fix the doc, or refresh the wrapper constant; a pin advance is the root wrapper's job. | `EXPECTED_GATEKEEPER_SHA256` in `testing/notthott-repin.wrapper.sh` against `sha256(ops/trustgate/trustgate.py)`. The root pin is the boundary; this is a consistency tripwire over two files in this tree. | Rewrite the constant to the gatekeeper's current digest and the lane is green — a benign refresh, proven by the fixture pair `_clean_tree` derives. |
| promote-a-pin-on-main-and-a-page-that-matches-it | property | Promote: a pin on main, and a page that matches it. | - | - | - |
| data-the-census-matches-the-doc | coverage | Data: the census matches the doc. | - | - | - |
| roadmap-projection-matches-the-doc-and-the-matrix | identity | The roadmap projection must describe the document currently committed. | python3 testing/roadmap_snapshot.py --write (after board changes settle). | Document digest is a stale-projection boundary; not semantic equivalence. | HTML comment: REFUSED, same red as changing a promise; --canary observed. |
| claims-every-assertion-names-its-falsifier | coverage | Claims: every assertion names its falsifier. | - | report-only: Hashes identify findings; classes check falsifiers rather than source-byte identity. | - |
| refusals-classified-aged-from-their-own-timestamp-and-visible | property | Refusals: classified, aged from their own timestamp, and visible. | - | - | - |
| torture-stable-defect-keys-sightings-and-a-verified-ledger | identity | A torture receipt must identify the exact corpus it measured. | Re-run python3 testing/torture_probe.py to produce a fresh receipt. | Corpus bytes bind the receipt provenance. | Whitespace in corpus JSON; not run. |
| autonomy-permits-prove-the-four-conditions | identity | Only the reviewed stale ruleset paragraph may receive the narrow permit. | Owner-reviewed replacement of the frozen paragraph and its permit. | The frozen paragraph is the exception ruleset payload. | Comment added to the frozen paragraph; not run. |
| autonomy-loop-iterations-prove-themselves-no-repeated-pair | property | Autonomy loop: iterations prove themselves, no repeated pair. | - | - | - |
| census-one-issue-per-class-two-run-close-capped-cards | property | Census: one issue per class, two-run close, capped cards. | - | report-only: Hashes address deduplicated instances; no fixed byte set is required. | - |
| absences-six-judged-surfaces-each-naming-what-is-missing | property | Absences: six judged surfaces, each naming what is missing. | - | - | - |
| item-sweep-wired-and-not-blind | property | Item sweep: wired, parses, and the gate is not blind. | - | - | - |
| precedence-every-field-has-a-tier-and-the-order-holds | coverage | Precedence: every field has a tier, and the order holds. | - | - | - |
| vendoring-pinned-licensed-counted | identity | The vendor manifest must name the exact licensed files shipped. | Update vendor/MANIFEST.json hashes and fork provenance after review; no owner reseed required. | Licensed file identity is the declared provenance boundary. | Comment in a claimed source file; not run. |
| provenance-one-build-id-or-a-named-refusal | identity | Export metadata must describe the exact client tables read. | Re-export tables and regenerate their metadata with the exporter. | Client table bytes bind export provenance, not row semantics. | Reorder equivalent CSV rows; not run. |
| serving-keep-alive-backlog-item-cache-visitor-address | property | Serving: keep-alive, backlog, item cache, visitor address. | - | - | - |
| card-contract-one-lane-per-path | property | Card contract: one lane per path. | - | - | - |
| worker-env-a-declared-need-resolves-or-is-refused-by-name | property | Worker env: a declared need resolves or is refused by name. | - | - | - |
| merging-prove-a-green-head-then-merge | property | Merging: prove a green head, then merge. | - | - | - |
| changelog-fragments-parse-the-assembled-file-keeps-unreleased | property | Changelog: fragments parse, the assembled file keeps Unreleased. | - | - | - |
| landing-one-lane-oldest-first-every-skip-named | property | Landing: one lane, oldest first, every skip named. | - | - | - |
| auction-report-stress-pinned-replay-refusals-no-hardcode | property | Auction report stress: pinned replay, refusals, no hardcode. | - | - | - |
| auction-lab-forged-scenarios-plan-invariants-mutation-kill-rate | property | Auction lab: forged scenarios, plan invariants, mutation kill rate. | - | report-only: Forge emits provenance hashes; invariant and mutation cases recompute properties. | - |
| pulse-the-loop-artefact-replays-and-its-refusals-are-proven | identity | The loop artefact must match its recorded sources and its own content digest. | Regenerate with python3 testing/loop_export.py; review replay expectation separately. | Artefact digest binds the measured payload. | Reformat JSON object keys without changing values; not run. |
| chat-search-join-view-completeness-golden-item-page | identity | Rendered pages and receipts must remain bound to reviewed bytes and source tables. | site_gates.py --bless CASE then --confirm-diff; python3 wow-site/receipts.py --write for receipt sources. | Goldens and receipt sources are byte boundaries; includes property subchecks. | Comment in a receipt source document; not run. |
| map-the-survey-chart-replays-and-every-route-state-answers | identity | A chart and its source must be the exact artefacts its manifest records. | Rebuild with wow-site/map_render.py and review the hand-written fixture expectation. | Chart and source digests bind map provenance. | SQL comment in the map dump; not run. |
| links-every-internal-link-and-advertised-route-resolves | coverage | Links: every internal link and advertised route resolves. | - | - | - |
| numbers-every-published-number-recomputes-from-the-pinned-build | property | Numbers: every published number recomputes from the pinned build. | - | - | - |
| maps-every-fixed-table-covers-the-build-or-names-the-gap | coverage | Maps: every fixed table covers the build or names the gap. | - | - | - |
| no-model-no-outbound-network-at-request-time | property | No model, no outbound network at request time. | - | - | - |
| chat-intent-every-corpus-case-still-reaches-its-capability | property | Chat intent: every corpus case still reaches its capability. | - | - | - |
| timeline-ledger-deterministic-bytes-assembly-named-refusals | property | Timeline ledger: deterministic bytes, assembly, named refusals. | - | - | - |
| client-build-watcher-probe-report-refuse-without-a-green-diff | identity | A staged read model must describe the exact knowledge base proposed for promotion. | Rebuild the staged read model from the reviewed KB and re-run client_build_promote.py. | Source digest binds the candidate promotion payload. | Repack equivalent SQLite data; not run. |
| hotfix-sweep-verdicts-cascade-partial-rebuild | property | Hotfix sweep: verdicts, cascade, partial rebuild. | - | report-only: Hashes label captures and reports; tests recompute provenance rather than freeze a source. | - |
| client-pages-fetch-what-the-install-never-downloaded-verify-by-d | identity | A decoded client page must match the content key the client root names. | Fetch the page with its actual root content key; no local bypass. | The client content key is the byte boundary. | Re-encode the same decoded bytes; not run. |
| read-model-quest-only-drop-overlay-hash-verified-before-it-write | identity | An imported overlay must be the exact asset its provenance manifest names. | Regenerate the asset manifest digest and re-import after review. | Asset bytes bind imported provenance. | Whitespace in overlay JSON; not run. |
| capability-manifest-every-reachable-capability-has-a-schema-and- | coverage | Capability manifest: every reachable capability has a schema and a route. | - | report-only: Receipts helper is called to build fixtures; census asserts route/schema coverage. | - |
| data-coverage-every-intent-and-family-is-mapped-or-recorded-abse | coverage | Data coverage: every intent and family is mapped or recorded absent. | - | - | - |
| design-system-tokens-contrast-components-and-the-surface-map | property | Design system: tokens, contrast, components and the surface map. | - | - | - |
| cascade-visited-colour-leaks-and-undeclared-literals | property | Cascade: visited colour leaks and undeclared literals. | - | - | - |
| question-corpus-provenance-and-a-capability-path-per-case | coverage | Question corpus: provenance and a capability path per case. | - | - | - |
| gap-ledger-record-predicates-caps-promoter-canaries | identity | A gap record must describe the evidence body actually captured and verified. | Re-capture and verify using wow-learning/promote.py before promotion. | Evidence body and quote digests bind the verification payload. | Whitespace in an evidence capture; not run. |
| issues-every-merge-has-a-home-every-touched-issue-a-record | property | Issues: every merge has a home, every touched issue a record. | - | - | - |
| trust-root-gate-byte-delta | identity | No unreviewed change may alter the code that decides whether main may advance. | Owner reseed: sudo /usr/local/sbin/notthott-repin (no arguments; verifies the advance first); gatekeeper replacement uses ops/trustgate/install.sh --source PATH. | Pinned gate code and ruleset bytes are the trust boundary; delta is informational before merge. | Comment in pinned gate code; not run; pre-merge delta reports rather than vetoes, post-merge authority is separate. |
| limbo-enforcers-queue-watchdog-silent-queue-detection | property | Limbo enforcers: queue watchdog (silent queue detection). | - | - | - |
| limbo-enforcers-stale-card-reaper-stale-card-detection | property | Limbo enforcers: stale-card reaper (stale card detection). | - | - | - |
| limbo-enforcers-hand-step-ledger-duplicate-step-detection | property | Limbo enforcers: hand-step ledger (duplicate step detection). | - | - | - |
| commit-identity-no-trailer-credits-an-address-we-do-not-own | property | A `Co-authored-by` trailer must name an address we control, because GitHub credits co-authors by email; the lane scans the pull request's own commits and a bad address fails it. | - | - | - |
| exploration-capture-names-rects-or-refuses-completeness | property | Every explored fog rectangle is named by the `WorldMapOverlay` join or counted as unresolved, and a zone with unresolved rectangles never claims completeness. | - | - | - |
| signed_set_check | identity | No change to what passing means without the owner. | Owner reseed of the Stage-1 signed set: regenerate and owner-sign patches and signed-manifest.json; then re-pin the trust root. | Workflow, verifier, ruleset and adaptation targets are pinned; numbers_gate data-only re-anchor currently pays the same cost as weakening. | Workflow comment: REFUSED sha256 mismatch, same red as weakening; --canary observed. |

## Worked example: numbers_gate re-anchor

On 2026-12-10 the front door lost its footer. Moving the footer claim anchor
from `/` to `/item/868` preserved the number and its recomputation, but changed
`testing/numbers_gate.py`, a landed target in the signed adaptations. The
`signed_set_check` digest refused with `sha256 mismatch`. It cannot distinguish
that data-only re-anchor from weakening an assertion. Both pay the owner-signed
set regeneration cost. That is the fact this row exposes, not a defect repaired
by this card. The numbers lane remains **property**: it recomputes published
numbers; the identity veto belongs to the separate signed-set supplement.

## Benign-change observations

Reproduce: `python3 testing/gate_intent.py --canary`.

1. `roadmap-projection-matches-the-doc-and-the-matrix`: baseline clean; append
   an HTML comment to the roadmap input; **REFUSED** `doc_sha256` staleness,
   same red as changing a promise. Refreshing the projection is the escape.
2. `signed_set_check`: baseline clean miniature git repository with an actual
   applicable adaptation and matching digests; append a workflow comment;
   **REFUSED** `sha256 mismatch`, same red as weakening the workflow. Owner
   reseed remains the escape. No live manifest or pinned byte is modified.
3. `golden-draft-passes-the-checker`: normal smoke-check CLI on a copied golden
   passes; append a `#` comment to a guide; **REFUSED** `guide hash matches
   evidence`, same red as changing guide content. Re-draft evidence and review
   the fixture to admit the change. The self-test lane uses this same checker.

These are costs, not permission to loosen the gates. Any follow-up must cite its
row and justify the byte boundary or propose a property-preserving escape in the
owning card. This change adds no registry lane or CI command: automatic execution
would modify the signed workflow and is deliberately outside this census card.
