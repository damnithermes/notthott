### Fixed

- `ops/trustgate/install.sh` installs the gatekeeper from `origin/main`'s blob
  instead of copying the checkout's working tree, so a checkout on a lane branch
  or behind trunk can no longer install an older gatekeeper. The transcript names
  the source sha256, the installed sha256, and a `WARNING:` when the checkout's
  own copy differs from `origin/main`; the installed bytes are asserted equal to
  the resolved source. `--dry-run` now runs unprivileged and writes nothing, so
  an operator can see exactly which blob root would install before granting root;
  `--source PATH` installs a deliberate pre-merge build and says the bytes are
  not `origin/main`'s. Two self-test cases (G22, G23) hold both paths.
