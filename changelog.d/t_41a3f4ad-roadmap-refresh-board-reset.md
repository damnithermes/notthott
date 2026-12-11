### Fixed

- **The roadmap snapshot names the board it was rebuilt from.** The notthott board was reset on 2026-12-11 and its five live cards recreated from the archive, which left `wow-site/data/roadmap.json` pointing at the pre-reset board (`f596e271…`) and `testing/roadmap_gate.py --check-board` red on `board-fingerprint` alone. `testing/roadmap_snapshot.py --write` re-derives the fingerprint (`a1ccfd96…`) and the stamp; no roadmap item moved and no state changed.
