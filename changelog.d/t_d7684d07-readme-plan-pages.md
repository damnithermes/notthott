### Fixed

- `README.md` told visitors that leveling plans, auction purse plans, per-craft
  margins and flip scans "run as scripts but are not pages", and that the
  modules behind them were "not pages yet". All four are served routes
  (`/plan/leveling`, `/plan`, `/flips`, `/flip-scan`) in
  `wow-site/CAPABILITIES.md`, so the front page now names them as pages, keeps
  the CLI commands as the terminal form of the same modules, and points at the
  two rows that really are `not-yet`.
