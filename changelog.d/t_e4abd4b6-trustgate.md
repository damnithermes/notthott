### Added

- **A root-owned gatekeeper is the trust root now.** `ops/trustgate/trustgate.py` is installed once at `/usr/local/lib/notthott/trustgate.py` (root:root 0555) and becomes the only trust code that runs with privilege. It verifies the served tree against `/etc/notthott/trust-root.sha256` (schema 2: version, timestamp, main sha, ruleset fingerprint, per-file digests, its own digest), writes only through an atomic replace, and records every halt, clear, pin and refresh in `/var/lib/notthott/audit.log` as a hash-chained row. A root systemd timer runs `guard` every 15 minutes and writes a heartbeat that `verify` requires to be younger than 40 minutes, so a dead timer cannot look healthy.

- **`testing/trustprobes.py` is rewritten as a capability** (self-test, replay, bindings, header) with fourteen probes: ten run offline against the shipped validator and audit chain, four read the installed host state (`root:root 0555` gatekeeper, non-writable state dir, live verify, timer heartbeat). Blocked live probes report `PENDING-INSTALL`, never a pass.

### Changed

- **A gate-byte change is pinned automatically when it arrived through the gate.** `guard` walks `main` from the pinned sha and requires each commit to be the merge commit of a pull request whose head passed `pipeline`, `portability (static)` and `vendor (no client art in version control)`. A change that satisfies that is pinned and the audit row names the policy change; a change that does not is a halt naming the commit. This removes the `sudo python3 testing/trust_root.py --write` step that every determinism retirement used to pay, and it removes the halt that the old re-pin tripped by construction.

- **The CI trust lane reports a delta instead of comparing digests pre-merge.** A gate change is inside the PR's own diff, so the old comparison was red for every gate PR and stalled the lane until the owner re-pinned by hand. The lane now names the pinned paths the PR changes, proves the mechanism (`trustgate.py self-test`), and leaves the authoritative comparison to the post-merge gatekeeper. The rename is carried by an explicit dated permit in `testing/gates_parity.py`, so every other rename still refuses.

- **`testing/trust_root.py --write` is retired** and refuses with a pointer to the gatekeeper; `--delta` replaces the pre-merge comparison. **`testing/land.py` refuses to land** when the gatekeeper is not installed or does not verify: absence is a refusal, not a warning.

- **Verified locally:** `trustgate.py self-test` 20/20; `trustprobes.py --self-test`, `--replay` (8/8) and `--check-bindings` pass; `gates_parity` 57 steps = 57 lanes with one permitted rename; `land.py --self-test` PASS; `trust_root.py --self-test` 9/9; `determinism.py --ratchet` 72/72 frozen, 0 refusals. **Not yet done:** the install (`sudo bash ops/trustgate/install.sh`) has not been run. Until it is, `land.py` refuses to land and the live probes report `FALSIFIED`/`PENDING-INSTALL` rather than `HOLDS`.
