### Fixed

- The vendor watch's documented freshness bound matches the engine again.
  `wow-auction/AH-CONTRACT.md`, `testing/refusal_census.py` and the `/gaps`
  freshness read still named 25 minutes after the engine moved to 70, so the
  census filed `age-arithmetic` every hour against a page that was reporting
  its own correct bound. All three now state 70, with the hourly-sync reason
  the engine's constant carries.
