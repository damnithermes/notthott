### Changed

- **The demo serves `origin/bleeding-edge`; the pin is a freeze.** The owner
  ruled he needs a named always-latest ref he can watch and Dwight's testing
  can run on. The land tick merges one green PR per fifteen minutes and then
  fast-forwards `origin/bleeding-edge` to `main` (merging main in when Dwight's
  commits are on the branch; never force, never auto-resolved). With no pin the
  deploy tick serves the edge; `testing/promote.py` pins a commit to freeze the
  demo, and removing the pin returns the host to the edge, never to `main`
  directly. `promote.py` now promotes against the demo ref (so a tested Dwight
  sha is promotable), treats a no-pin host with a stale notes page as drift
  rather than as a lost promotion, and `--show` compares the served commit with
  the edge when unpinned. Docs: `docs/branching.md` gains *The demo ref* and a
  supersession banner; `docs/serving.md`, `WORKFLOW.md`, `CONTRIBUTING.md`,
  `.hermes.md` and `docs/qa/autonomy/PROTOCOL.md` follow. Host-side: the land
  tick calls the new `notthott-edge-sync.sh` after a merge, and the deploy tick
  serves the edge by default.
