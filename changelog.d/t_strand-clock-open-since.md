### Fixed

- **`board-stranded` measures time in the queue, not time since the card was made.**
  The finding read `created_at`, so a card opened hours earlier that a dead worker
  had just handed back (`reclaimed`), or one un-parked, reopened or sent back for
  changes a minute ago, was reported as a long stall the moment it returned to
  ready — and a card older than 30 minutes could never read clean again.
  `testing/board_health.py` now takes the clock from the board's own transition
  events (`open_since`), and only falls back to `created_at` when no such event
  exists.
