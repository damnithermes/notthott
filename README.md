# notthott.bot

A website for **World of Warcraft: Forever** players. Ask it what an item is,
who drops it, what your character has already done, or what to craft with the
gold you have — and get an answer computed from captured game data.

**There is no model anywhere in the loop.** Every page is built from pinned data
by scripts that produce identical bytes for identical inputs. A search page that
guesses is worse than no search page, so the site never guesses: an unmatched
question is a menu, never a paragraph.

## What a visitor can do today

| You ask | What you get |
|---|---|
| "what is Thunderfury" | one search over items, quests and NPCs — `/search?q=` |
| "where does it drop, who sells it" | the item page: quality, slot, damage, stats, effects, sell price, and every recorded source — drops, vendors, quest reward, objects, containers, the profession that crafts it — `/item/{id}` |
| "what's that item on hover" | the same card as a fragment, fetched on hover or focus — `/item/{id}/tooltip` |
| "here is my addon dump" | `/upload` reads the `HermesAddon.lua` the **Notthott.bot Addon** wrote and lists every character inside it: level, race and class, realm, completed quests, capture time. Read in memory, persisted nowhere |
| "what has my character done" | `/character/{slug}`: professions and skills with their tier, reputations, and the quest log, each labelled with the source that wrote it and the time it was captured |

**Also served today.** Leveling plans (`/plan/leveling`), purse plans (`/plan`),
per-craft margins (`/flips`) and flip scans (`/flip-scan`) are pages, not just
scripts: each draws its module's own answer, and a `/plan` or `/flips` request
that leaves the visitor's character, professions or faction unset refuses
`settings_incomplete` rather than pricing the operator's default market.

Two rows are still `not-yet` — repair cost on an item, and the vendor-watch
screen — and `/gaps` lists both with the card that will build each.
[`wow-site/CAPABILITIES.md`](wow-site/CAPABILITIES.md) is the manifest of what a
visit can reach; `testing/capability_gate.py` fails CI when a row drifts from
what the routes actually answer.

## Captured, never live

Character state arrives through two doors, and every page says which one opened:

- the **armory**, which reports gear, professions and reputation, and stamps
  `lastUpdated` — but has no quest log;
- a **dump** from the Notthott.bot Addon, the only thing that carries completed
  quests and reputations.

Both land as files in `wow-character/<slug>/`, described by
[`wow-character/STATE-CONTRACT.md`](wow-character/STATE-CONTRACT.md). Nothing is
fetched while a visitor waits, and no page calls a week-old capture fresh: the
capture time and the import time are labelled separately, and missing data is
reported as missing instead of being rendered as an empty list.

The market side keeps the same rule. Prices carry their source and their age,
and `recipes.db` refuses to compute a margin from an unverified or stale recipe.

## Modules

One repository, a module per concern, with the boundaries written down in
[`AGENTS.md`](AGENTS.md) rather than assumed. Each module owns its code, its
recipes and its tests.

| Module | Owns |
|---|---|
| `wow-site/` | **the site** — search, item pages, character pages, the dump upload. Stdlib HTTP and SQLite FTS5: no install step; a third-party copy is allowed only through `vendor/` |
| `wow-timeline/` | the patch ledger: per-build change records diffed from client exports, and the timeline document the site draws |
| `wow-sync/` | importing character state from a dump or the armory, building the read model, and the data-refresh recipes |
| `wow-character/` | the state folders and `STATE-CONTRACT.md`, the interface every consumer reads |
| `wow-leveling/` | guide drafting, quest endpoints, the open-quest walk |
| `wow-auction/` | prices, flips, purse plans, vendor watch |
| `wow-assistant/` | skills that route the modules for an agent; a visitor never reaches it |
| `testing/` | the gates that keep the above honest |
| `vendor/` | third-party copies carried in-tree, pinned and licensed in `vendor/MANIFEST.json` |

Module boundaries are a contract, not a convention: `testing/portability.py`
fails when a module reaches into a neighbour's `router/`.

The addon fork lives at `wow-character/router/hermes-addon` — TOC title
"Notthott.bot Addon", `/notthott` in game. It derives from GPL-3.0 upstream;
attribution is in the `NOTICE` beside it.

## Run it

```bash
python3 wow-site/server.py --port 8765
# http://127.0.0.1:8765/search?q=thunderfury
# example character page: http://127.0.0.1:8765/character/douglas-falcon
```

No install step and no dependency file. The databases resolve under
`NOTTHOTT_HOME`, or the repository root; override with `--read-db` and `--db`.
Paths resolve from each script's own location, so the tree runs wherever it is
cloned.

To put a character in front of the site, import a dump — one file can hold
several characters:

```bash
python3 wow-sync/router/scripts/wow_character_sync.py --dump HermesAddon.lua
```

### The CLI harness

The pages are the surface; the modules behind them also run from a terminal, for
a batch job the site reads back or a check without a browser:

```bash
python3 wow-leveling/router/scripts/char_guide.py --char douglas-falcon
python3 wow-auction/router/scripts/auction_plan.py --budget-g 500
```

Guide drafting needs a polestar checkout at `wow-leveling/router/polestar`
(vendored upstream, not redistributed here) and Node on the host.

Market identity is a setting, never a literal: the committed defaults belong to
one operator's Alliance Normal house, and a plan is one market's book — never a
figure that spans economies.

## Gates

Each gate plants defects in a throwaway tree and fails unless they turn it red,
because a gate that cannot be shown to fail guards nothing.

- `testing/ask_eval.py` — every phrasing the intent corpus carries still reaches
  the capability it names; `--self-test` plants a third-party import beside a
  local sibling module and requires only the dependency to be named.
- `testing/capability_gate.py` — every capability a visit can reach resolves to a
  schema id and a route that answers with it.
- `testing/site_gates.py` — the site's contract: pages, search order, escaping,
  the upload's caps and refusal codes, and a byte-compared golden item page.
- `testing/numbers_gate.py` — every number a seeded page prints recomputes from
  the pinned build. A claim table carries each published string, the SQL that
  produces it and the build; a page must print the pinned text and the
  recomputation must render the same bytes, a printed count must match the rows
  drawn under it, and a percentage or thousands-separated count that is neither
  claimed nor allowlisted with a reason turns the run red. The build is pinned,
  so a client bump fails here instead of quietly re-measuring old claims.
- `testing/no_model_gate.py` — the claim every page repeats: no model and no
  outbound network at request time. It refuses a network or model import in the
  request path (`urllib.request`, `socket`, `http.client`, `openai`, …), a
  socket or DNS call, a shell string, and an external program where a script in
  this repository belongs; every `subprocess` dispatch must build its argv from
  `sys.executable` on a path that resolves inside the checkout.
- `testing/design_gate.py` — the design system's tables are true: every
  documented `--bs-` name exists in the pinned release, every documented colour
  pair clears its contrast floor when recomputed, every component is shipped or
  named as pending, and the surface table agrees with the router.
- `testing/docs_gate.py` — the site-first intent cannot drift back into a single
  operator's tool.
- `testing/claims.py` — every assertion in the living docs names its falsifier, by
  class: a design lineage needs its checked-in reference artefact, a comparative
  number needs its source, a route claim needs the capability manifest, and a
  prose rule needs the gate that checks it. The findings the tree already carries
  are `docs/qa/CLAIMS-DEBT.md`, and the audit refuses an unlisted finding as well
  as a row deleted while its sentence is unchanged.
- `testing/import_stress.py` — the importer survives mutated and malformed dumps,
  and refuses them with named codes instead of partial state.
- `testing/learning_gate.py` — the gap ledger's committed mirror is a valid
  record set (schema, digests, dedupe, state machine, caps) and, with `--live`,
  agrees with the open issues.
- `testing/merge_pr.py` — the only merge path: the head must be open, clean and
  every check's latest run on it green, and a change that already landed is
  refused as a duplicate. `--self-test` drives the decision through a fake `gh`
  and requires a red, pending, unstable, duplicate or moved head to refuse.
- `testing/portability.py` — no literal home paths, no CRLF artifacts, no module
  reaching into a neighbour's `router/`.
- `testing/refusal_census.py` — a route that refuses must be visible: every
  refusal classified (a bare `/plan` or `/flips` must refuse
  `settings_incomplete`), every stale age recomputed from the page's own
  snapshot id against the documented bound, a `/roadmap` that may not advertise
  a rotting route as shipped, and one `/gaps` line per stale dependency carrying
  the live age and the refresh command. `--live` reads the running site;
  `--monitor` is the same census as a check the owner can schedule.
- `testing/serve_gate.py` — the process behind the reverse proxy: TCP_NODELAY, a
  listen backlog above five, an item page that does not start an interpreter per
  request, and a log line that names the visitor rather than the proxy.
- `testing/vendor_gate.py` — every tracked file under the scope roots recorded
  in `vendor/MANIFEST.json` (`vendor/` and the addon fork today) is claimed by a
  manifest entry, hashes to its recorded sha256, and names a version, a licence
  and an upstream URL; a recorded clone present on disk sits at its pinned `HEAD`
  commit, and an absent one is a named skip carrying the recorded sha.
  `vendor/README.md` states what the scope covers. The same gate holds the origin
  classes: a tracked client-art render, a render cache that stopped being ignored,
  a `client` row with no build id / file data id / attribution, and an image
  committed under `wow-site/static/` each fail by name.
- `testing/addon_release.py` — the addon TOC, its packaging and its attribution.

Gate counts are deliberately not written down here; they move with every canary.

## What is not in this repository

The game client, the vendored guide and pathfinding checkouts, the recipe
database caches, generated guides, and the dump corpus the lab uses. Each is
reproducible or fetched; the lab's corpus is pinned by
`lab/storage-0.2/fixtures/dumps.sha256`.

Two data sets deserve naming, because the pages read them and the tree does not
carry them. The **client tables** (`ItemSparse`, `Item`, the appearance and
customisation tables) are Blizzard's exports, read from a local install; the
**Forever quest dumps** (`quests.json`, `quest-facts.json`, …) are the private
server's. The read model carries the facts the pages show; the bytes stay on
the machine that has the install. `python3 wow-sync/router/scripts/client_items.py
--cache-build` reads a local export once and writes the per-build SQLite cache
the item page uses, and `wow_read_build.py` imports the quest dump into the
read model — both are what a checkout without the data does instead. Git
ignores both paths, and `testing/vendor_gate.py` fails a build that tracks one
(see `ATTRIBUTION.md`). The gates themselves run on the fixture build under
`testing/fixtures/client-build/`, so a fresh clone is green with no install.

## How it got here

The public history starts at a single commit, so the week that produced it is
written down instead: [`docs/history.md`](docs/history.md) counts the commits,
the days and the lines from the development mirror, and
`lab/history/build_history.py` regenerates it so the page cannot drift from the
record.

The commits themselves are in a private archive,
`damnithermes/notthott-dev`, opened on request. The public tree is the working
repository: a clone of it needs nothing from the archive, and no fork inherits
the old history.

## Contributing

Repository policy — issues, labels, commits, review and the gates — is in
[`CONTRIBUTING.md`](CONTRIBUTING.md). Open work is tracked in
[issues](https://github.com/damnithermes/notthott/issues); if it is not an issue,
it is not tracked.

## License

AGPL-3.0. Notthott is a network service, so the Affero clause is the point:
anyone who runs a modified Notthott must offer its source to the people using
it. That is why the repository is AGPL rather than GPL — a closed fork of the
site would otherwise be legal and would never send improvements back.

Two parts carry their own upstream licences and keep them:

- `wow-character/router/hermes-addon` derives from a GPL-3.0-or-later addon;
  see `NOTICE` there for attribution. Combining it with AGPL code is permitted
  by GPLv3 §13, and the addon is still distributed under its own terms.
- The polestar quest/NPC tables behind the leveling fixtures are GPL-3.0, with
  their derived layer under CC BY 4.0; see the fixture README.

Who can keep the site running if the maintainer stops, and what they would
need, is written down in [`SUCCESSION.md`](SUCCESSION.md).
