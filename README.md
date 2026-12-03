# wow-forever

Toolchain and data for World of Warcraft: Forever. It turns an addon's captured
character state into a leveling guide that respects what that character has
already done, and keeps the market and recipe data beside it.

Nothing here is tied to one faction, realm or ruleset: the importer reads the
faction, race and region the armory reports, and the guide runner accepts either
faction. What is specific today is the *data and settings* — the committed
character folders and the market defaults belong to one operator's US Alliance
Normal account, and are configuration, not architecture.

The goal is that everything here is deterministic and script-run, so a frontend
can drive it without a model in the loop. The scripts already produce identical
bytes for identical inputs and pinned data; the guardrails that prove it live in
`lab/` and `.github/workflows/ci.yml`.

## Layout

| Path | What lives there |
|---|---|
| `wow-sync/` | imports character state from a HermesAddon dump or the armory, and the recipes for refreshing data |
| `wow-leveling/` | the guide runner (`char_guide.py`), its fuzz/torture suites, and the checker |
| `wow-character/` | character state folders and `STATE-CONTRACT.md`, which is the interface every consumer reads |
| `wow-auction/` | market side: price sync, flips, vendor watch |
| `wow-assistant/` | skills that route dumps and data refreshes |
| `lab/` | the lab that verifies the pipeline, and the design for the SQLite storage move |
| `testing/` | importer mutation suite and the portability checks |
| `RELEASES/` | what each toolchain snapshot pinned and verified |

Module boundaries are a contract, not a convention — `AGENTS.md` → **Modules**
lists what each one owns and may write, and `testing/portability.py` fails when a
module reaches into a neighbour's `router/`.

## Run it

```bash
# 1. import a dump (one file can hold several characters)
python3 wow-sync/router/scripts/wow_character_sync.py --dump HermesAddon.lua

# 2. draft a guide for one character
python3 wow-leveling/router/scripts/char_guide.py --char douglas-falcon

# 3. check the draft against its evidence
python3 wow-leveling/router/scripts/smoke_check.py --dir wow-leveling/out/douglas-falcon
```

Paths resolve from the location of the script, so the tree runs wherever it is
cloned; `WOW_FOREVER_HOME` overrides the root if you keep the data elsewhere.
Guide drafting also needs a polestar checkout at `wow-leveling/router/polestar`
(vendored upstream, not redistributed here) and Node.

## What is not in this repository

The game client (49 GB), the vendored polestar and shortest-path-forever clones,
the recipe database caches, generated guides, and the 20 MB dump corpus used by
the lab. Each is reproducible or fetched; the lab's corpus is pinned by
`lab/storage-0.2/fixtures/dumps.sha256`.

## Verification

Repository policy — issues, labels, commits, review and the gates — is in
[`CONTRIBUTING.md`](CONTRIBUTING.md). Open work is tracked in
[issues](https://github.com/damnithermes/wow-forever/issues); if it is not an
issue, it is not tracked.

- `python3 testing/import_stress.py` — 30 importer mutation checks.
- `python3 wow-leveling/router/scripts/smoke_check.py --dir wow-leveling/tests/golden/douglas-falcon --self-test` — proves the checker fails on planted defects.
- `python3 testing/portability.py` — no literal home paths, no CRLF artifacts, no cross-module `router/` reaches.
- `lab/storage-0.2/run_lab.py` — the SQLite prototype, parity against the live files.

## License

GPL-3.0. The addon fork under `wow-character/router/hermes-addon` derives from
GPL-3.0 upstream; see `NOTICE` there for attribution.
