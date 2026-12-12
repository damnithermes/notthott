### Fixed

- **The roadmap snapshot catches up with tonight's board work.** Seven cards moved on 2026-12-11 after the last projection: four closed, one created, one parked in `scheduled`, one blocked on the owner's reseed. The census refreshes this file in the run that moves the board, and a board moved by hand never passes through it, so `testing/roadmap_gate.py --check-board` was red on `board-fingerprint` alone. `testing/roadmap_snapshot.py --write` re-derives the fingerprint (`0a8637f3…` → `7714e71b…`) and the stamp; no roadmap item moved and no state changed.
