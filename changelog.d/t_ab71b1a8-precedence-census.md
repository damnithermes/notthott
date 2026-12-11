### Fixed

- **The precedence document no longer says the pinned export lacks tables it holds.** Five wrong absence claims, verified against `wow-sync/databases/polestar/data/sources/client-tables/index.json`: `ItemArmorQuality`/`ItemArmorShield` "not in the export" (100 rows each, plus `ItemArmorTotal` 100); `ItemDamage` "not in this export" (nine `ItemDamage*` tables, eight with 100 rows and `ItemDamageAmmo` with 1,000); "no `ItemSet` table" (545 rows, `ItemSetSpell` 1,505) at `spell.grants`, `set.name`, `set.pieces` and `set.bonuses`; "there is no `ItemSet`, `ItemSetSpell` or `Spell` table" (`Spell` 32,143 rows); and `QuestObjective` "not extracted" (held with `rows: 0`). The corrected lines name the census table and state that no reader reads the held rows; `QuestObjective` now says the export holds the table with zero rows. No reader was wired and no matrix tier moved.

### Added

- **A census resolution rule for the ladder's absence claims.** `testing/precedence_gate.py` rule 4 resolves each `census:<Table>` citation in the new claim register against the index, with four verdicts and one sentence each: missing table, zero rows, rows present but unread, rows present and read. A claim with no citation is a finding, not a default pass. `python3 testing/precedence_gate.py --self-test` plants one contradiction per verdict plus a wrong sentence and an uncited claim (20 planted defects caught).

- **The zero-rows verdict in `testing/absence_gate.py`.** Four fixture pages render one sentence per census verdict; a fixture that prints "no table" for a table the census holds with zero rows, or one that names no table, turns the gate red by case name. Both are planted as canaries in `--self-test` (12 planted defects caught).

### Changed

- **Gate evidence, before and after the doc correction.** With the new rule on the uncorrected document, `python3 testing/precedence_gate.py` exited 1 with 15 violations: no claim register, four verdict gaps, and ten `census-uncited` claims at `docs/data-precedence.md:106,107,108,115,123,125,126,128,151,407`. After the correction it exits 0 with `PASS - every rendered field has a tier, the order holds, each answer surface names its tier, and every absence claim agrees with the census`; `absence_gate.py` and `docs_gate.py` stayed green throughout.
