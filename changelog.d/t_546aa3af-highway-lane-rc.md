### Fixed

- **A highway lane now stops at its first failing line.** `testing/highway.py` ran each lane as a newline-separated shell list, which reports only its last command's status, so a `--self-test` that went blind could hide behind a plain run that passed (#336). Each lane now runs under `set -e` and names the line it stopped on.
- **The three reds the fail-fast lane exposed are fixed.** The gps lane's `NOTTHOTT_HOME` carried an unexpanded GitHub Actions token; the executor now resolves it to the checkout root. `ah_contract.check_writes` read the sanctioned `nulls` reason map as drifted fields, which broke `absent.py --self-test` and `auction_plan.py --self-test`; the field-set check now ignores that metadata channel while still refusing a real extra or dropped field.
