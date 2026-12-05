### Added

- **The site's four owner-voiced blurbs are content files.** Why a refusal is an
  answer (`wow-site/content/refusals.toml`, under the ask menu's
  no-single-answer states), what happens to an uploaded dump
  (`wow-site/content/upload.toml`), why the addon is read-only
  (`wow-site/content/addon.toml`) and why the auction book is thin
  (`wow-site/content/market.toml`) are TOML a person edits and the pages show
  verbatim. The system strings they replace are gone from `view.py`, so an edit
  to a file changes its page; `testing/site_gates.py` (`voice-copy`, with a
  planted defect in `--self-test`) fails a page that drifts from its file. The
  ask and plan goldens were re-frozen for the new copy.

