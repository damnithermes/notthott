### Removed

- The design-permit lane fence. Owner ruling 2026-12-08: no fences, determinism
  kept. `testing/merge_pr.py` no longer carries `UI_FENCE`, the root-owned
  `/etc/notthott/design-permit` machinery, the standing CSS carve-out or
  `lane_refusals`; `testing/trust_root.py` loses `--permit-design`. Merges are
  governed by the required checks alone. The determinism ratchet, the ruleset
  checks and the trust-root tripwire are untouched.

### Added

- `testing/repin_trust_root.py`: the verified re-pin. It refuses to write the
  trust-root manifest unless the drift `--check` reports equals exactly the
  pinned files changed by commits that reached `origin/main` since the manifest
  was written, each of those commits came through a pull request with all-green
  check runs, and the checkout is clean at `origin/main` — and it names the
  violation otherwise. It is itself pinned by `trust_root.py`.

### Fixed

- `testing/trust_root.py --check-bindings`: the probe compared finding *counts*
  from two different manifests against two different nonexistent roots, so
  equal counts (the real case: manifest with a null ruleset pin) misfired as
  "the manifest path does not reach the comparison". The probe now flips one
  pinned digest and requires the findings to change at exactly that file.
