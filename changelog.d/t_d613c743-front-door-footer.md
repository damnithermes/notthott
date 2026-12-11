### Changed

- The front door's footer is two lines: the read-model count and the Blizzard disclaimer. The build and gate receipt stays on the pages that prove how the site is made (`/how` and `/prove`) and on result pages such as `/item/868`; `numbers_gate.py` still pins `home/read-model` on `/`, so the count line and the signed set are untouched.
- A receipt's date is checked against the read model's own `built_at` in `read_model_meta`, so a rebuilt read model whose stamp disagrees with the printed date goes red by name instead of being silently agreed to.

### Fixed

- The front door no longer ends on our file layout: `grep -c "testing/"` on its HTML is 0, while `/item/868` keeps the one receipt line it had.
