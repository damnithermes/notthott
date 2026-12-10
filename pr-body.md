## What changed

CI hardening on `fix/gates-green`. The four-gate `ci.yml` gains `pipeline`, `portability` and `vendor` jobs (seven total), and the pipeline runs the importer mutation self-test before the live suite. The item-sweep gate lane is wired and not blind: `testing/item_sweep_gate.py` plus its lane in `testing/gates.py`, and the addon wiring it checks (`Sections/ItemSweep.lua`, `Snapshot.lua`, `Commands.lua`, `Notthott.toc`). The item-sweep lane is now a frozen capability entry in `.determinism.toml` with its reason, rather than an unfrozen new file. The character vault's generated runtime state and armory dumps stop being tracked: thirty-five files untracked and gitignored, kept on disk as the vault for testing and assistance; the addon source under `router/notthott/` stays tracked. `wow-sync/router/characters.json` is refreshed.

The two capability scripts gain real proof surfaces, replacing the canned PASS stubs:

- `testing/design_capture.py`: named refusals for malformed `--surfaces`/`--viewports` and missing inputs; `--self-test` 15/15; `--replay` re-captures and requires 6/6 byte-identical probes; `--check-bindings` flips a row in each database and requires the probes to move with restored controls matching; `--header` with source/build/generated_at/content_checked_at/bindings.
- `testing/signed_set_check.py`: real `--replay` over six recorded scenarios (clean green; workflow/ruleset byte flips, unlisted/missing patch, manifest digest removed each red for the named reason); `--check-bindings` flips `workflow_sha256` and requires red naming the workflow; corrected 33/33 planted-defect self-test; `--header`.

The signed set is re-pinned to this branch's `ci.yml` (`76e97aeb...`), the new verifier (`25849a96...`), and a regenerated `gates-enforcer-lanes.patch` that includes the item-sweep lane (patch `89b290e2...`, `testing/gates.py` `b2c08f25...`). The verifier now requires the four ruleset jobs to be present and named while allowing the three gatekeeper-only hardening jobs — the manifest pins the whole `ci.yml` digest, so those jobs are signed by it. `.determinism.toml` retires the two stale frozen entries and freezes `item_sweep_gate.py` with its reason.

Skill-use: deterministic-answers
Script: testing/design_capture.py
Self-test: python3 testing/design_capture.py --self-test
Replay: python3 testing/design_capture.py --replay testing/fixtures/design_capture/replay.json
Fixture source: testing/fixtures/design_capture/replay.json plus the six probe documents in testing/fixtures/design_capture/probes, recorded from a live capture against the committed read model and knowledge base; replay re-captures and requires byte-identical probes
Bindings: python3 testing/design_capture.py --check-bindings
Header: python3 testing/design_capture.py --header

Skill-use: deterministic-answers
Script: testing/signed_set_check.py
Self-test: python3 testing/signed_set_check.py --self-test
Replay: python3 testing/signed_set_check.py --replay testing/fixtures/signed_set_check/replay.json
Fixture source: testing/fixtures/signed_set_check/replay.json, six hand-written scenarios against the landed signed set (clean, workflow byte flip, ruleset byte flip, unlisted patch, missing patch, manifest digest removed)
Bindings: python3 testing/signed_set_check.py --check-bindings
Header: python3 testing/signed_set_check.py --header

Skill-use: adversarial
Attack: a generated vault dump reintroduced into the tree while its .gitignore rule looks correct
Attack command: git check-ignore wow-character/douglas-falcon/.lastsynced wow-character/say-vandelay/wow-armory-say-vandelay.json wow-character/elan-sleazebagano/wow-armory-elan-sleazebagano.log
Attack output: exit 0, prints all three paths as ignored, and `git ls-files --error-unmatch` on each reports not tracked
Forced change: the .gitignore rules and the 35 tracked dumps removed from the index

Verification run on this tree: design-capture self-test 15/15, replay 6/6, bindings PASS, header JSON; signed-set self-test 33/33, check GREEN (7 jobs, 8 patches, 11 targets, 81 mapped scripts), replay 6/6, bindings PASS; item-sweep self-test green; gates-parity self-test green. The determinism ratchet retires the two stale entries and freezes item_sweep_gate.py; both retire lines are in this commit message.