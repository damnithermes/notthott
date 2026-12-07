# lab/chat — design

**Notthott**: a searchable World of Warcraft database with a chat skin bolted on top,
and no model anywhere in the loop. A question goes in, a document comes out, a
renderer draws it.

Spelling is locked: **`notthott`**, double T, because the reference is Thottbot
(T-h-o-t-t-b-o-t) — five of its pages are archived as captures with their
provenance in `lab/design/reference/PROVENANCE.md` — and the joke collapses
with one. The canonical address is
**`notthott.bot`**, verified unregistered on 2026-12-03; the repo, directory and
wordmark all carry the same stem.

This module owns the intent layer, the view layer and the web surface. It never
implements market, quest or routing logic — it dispatches to the commands that
already do, and reads SQLite tables that already exist.

Owner decisions this design encodes:

- **It is a website, not a desktop app.** Earlier planning specified a pywebview
  shell frozen with Nuitka. That is cut: a site removes the binary, the WebView2
  bootstrapper, the macOS notarisation and the SmartScreen warnings in one move.
  Users get a URL instead of an install.
- **Python stays.** The engine is hand-won: 21 module-root scripts plus 10 under
  `gps/`, zero third-party imports, invariants that took the canaries to earn
  (`auction_plan.py:820` already asserts a byte-identical plan for the same cache
  and `--now`). A port is a later decision, made against golden files.
- **No model in the loop.** When a question cannot be matched to a command the
  answer is a menu, never a guess.
- **Search is the product, chat is the overlay.** The database is why anyone
  arrives; the chat is how they stay.
- **Presentation is renderer-neutral.** Jobs emit documents; the view layer maps a
  schema id to blocks; a renderer draws blocks. No job learns what a page looks
  like.

## The seam

Two boundaries carry the whole design, and everything else is plumbing.

**Dispatch.** `ask.py` maps a line of text to `(intent, slots)`. That is the only
place in the system where ambiguity exists. Downstream of it every step is
deterministic: a command runs, a document comes back, a schema id names its shape.
A capability the intent file does not name is unreachable by design.

**View.** `view.py` maps `(schema_id, document)` to a list of blocks. Blocks name
intents — headline, metric row, table, refusal, item-tooltip — never widgets. A
renderer turns blocks into HTML or terminal text. Adding a surface adds a renderer
and touches nothing else.

The contract that holds them together: **a job's JSON is the interface, and its
exit code is its failure vocabulary.** `wow-auction/AH-CONTRACT.md` already
defines the scope resolution order and the refusal codes; this layer reads them
and must never invent a number the document does not contain.

## What already exists

The search engine is not a build item. It is on disk:

| Thing | Where | Count |
|---|---|---|
| `items` / `quests` / `npcs` | `wow-sync/databases/recipes/wow-forever-db/wow_forever.db` | 32,011 / 4,244 / 10,118 |
| `item_sources` — drops and vendors | same | **62,831** |
| `recipes` / `recipe_reagents` | same | 2,349 / 8,041 |
| `db2_spells` / `db2_spell_effects` | same | 32,511 / 43,551 |
| `items_fts` / `quests_fts` / `npcs_fts` | `…/wow-forever-db/wow_read.db` | 32,011 / 4,244 / 10,118 |

`item_sources` is the feature people used Thottbot for: who drops it, who sells it.

**Gotcha, verified.** Those FTS tables are `content=''` — contentless. Selecting a
column returns `NULL` on every row; a `MATCH` query returns hits but no text. The
name has to be joined back on `rowid` to `r_items` / `r_quests` / `r_npcs`. Any
endpoint that touches search must know this or it returns a list of blanks.

## Prices

`wow_ah_sync.py:207` fetches `us.api.blizzard.com/data/wow/ruleset/2/auctions/113`
— the official API, keyed by auction house id. Per-realm support is therefore a
table lookup, not a redesign: add a realm→AH-id map and run the existing job once
per market.

Market analysis is the only part of the site that needs per-user state, and it is
one dropdown. Everything else — items, quests, NPCs, drops, recipes — is
realm-independent and cacheable at the edge.

## A turn

```
turn = (intent, slots, document)
```

There is no dialogue state beyond that triple. Follow-ups are slot overrides on
the last turn, not fresh parses:

| said | resolution |
|---|---|
| "and with 50g?" | last intent `AuctionPlan`, set `budget_g=50`, re-run |
| "why not Alchemy?" | read `skipped`/`candidates` from the last document, no re-run |
| "show the cheap ones" | filter the last document's table |

This is a spreadsheet with a chat skin, and the design says so plainly. It covers
most real follow-ups, cannot fabricate, and needs no language model to work.

## Clarification

Clarification is where the thing feels conversational, and the jobs already supply
the fuel: exit codes, refusal codes and `--scope` output.

| trigger | offered |
|---|---|
| no intent match | the intent menu, as links |
| slot missing | two or three concrete values, not a free-text prompt |
| `missing_snapshot` | refresh now · show what is cached |
| stale snapshot | refresh · plan with stale data (labelled) |
| `unknown_realm` | pick a realm |

Every one of these is a closed question with a known answer set. That is a feature
of a closed domain, not a limitation to apologise for.

## The intent set

Derived from the commands that exist, not invented. Each entry names a command,
its arguments and the schema id of its output.

| Intent | Command | Kind |
|---|---|---|
| plan crafts | `auction_plan.py --budget-g N --json` | query |
| show flips | `all_recipe_flips.py` | query |
| scan dislocations | `wow_blizzard_flip_scan.py` | query |
| vendor watch | `wow_vendor_watch.py` | query |
| what to do next | `next_open_quests.py` | query |
| route cost | `forge_plan.py --level N` | query |
| quest turn-in | `quest_endpoints.py` | query |
| level deviation | `deviation.py` | query |
| what market am I on | `ah_settings.py --scope` | query |
| is my data stale | `wow_db_freshness_guard.py` | query |
| draft my guide | `char_guide.py --char SLUG` | action |
| import a dump | `wow_character_sync.py --dump F` | action |
| refresh prices | `wow_ah_sync.py` | action |

An action never runs without an explicit confirmation turn. A query may run
freely. Commands outside this table are marked `not_chat_facing` in the manifest
and the coverage gate fails if one is neither mapped nor marked, so the bot cannot
quietly ignore half the toolchain.

`recipe_tool.py` lives in `/home/ian/src/wow-tools/recipe-db/`, outside this tree.
v1 answers recipe questions from the `recipes` table and leaves `recipe_tool` as a
`not_chat_facing` row until it is imported.

## Layout

```
wow-site/                    module dir by the AGENTS.md rule
  AGENTS.md                  what this module owns, and what it may write
  CHAT-CONTRACT.md           intents, blocks, refusals, the turn model
  intents.json               the table above, with example phrasings per intent
  ask.py                     text -> (intent, slots); template match, then fuzzy
  engine.py                  run the command, capture document, exit code, provenance
  view.py                    (schema_id, document) -> blocks
  search.py                  FTS5 queries; owns the contentless-join rule
  server.py                  stdlib http.server; /search, /item/<id>, /ask
  render/html.py             blocks -> HTML
  static/                    css, and the item tooltip component
```

`engine.py` is the only file that knows a command is a subprocess. It speaks JSON
and exit codes and nothing else, so the surface could be replaced without it.

## Toolchain

| Piece | Choice | Note |
|---|---|---|
| Server | `http.server` | stdlib; no framework until it hurts |
| Search | SQLite FTS5 | already built and populated |
| Intent parsing | `hassil` | Apache-2.0, template matcher, no model |
| Cards | `Pillow` | MIT-CMU, only if a shareable PNG is ever wanted |

No build system. No packaging. The release is a deployment, not an artifact, which
is the whole reason the desktop plan was dropped.

## Brand

Provisional — proof of concept, not final art.

- **Letters:** navy with a thin gold band across the cap top, then periwinkle, then
  deep navy, then near-black. Hard dark outline, offset hard shadow. Not chrome.
- Palette: `#080E28` `#16215E` `#37479F` `#A8B6EC` `#2B1A05` `#A06C14` `#D2A025`
  `#F0CF63` `#FDF3B0`
- **Type:** Anton or Archivo Black for the wordmark; Uncial Antiqua or MedievalSharp
  for the tagline. All OFL — webfont use requires shipping the licence text.
- **Wordmark:** `NOTTHOTT` — eight glyphs, double T. Every mockup rendered so far
  says `NOTTHOT` and is superseded; re-render the lockup before it goes anywhere.
- **Tagline:** `World of Warcraft Database`, verbatim.
- The gold band must be pinned to the cap box or it paints above the glyphs:
  `background-size: 100% 0.7373em; background-position: 0 0.1483em`.
- **Ornament** (candidate, not shipped): ouroboros icon by Lorc from game-icons.net.
  The pack's SVGs are a white glyph on a black plate (`M0 0h512v512H0z`) — drop
  that path or the icon renders as a filled square.

```
Ouroboros icon by Lorc, from game-icons.net, CC BY 3.0.
```

## Rules the adversarial pass kept

| Gate | Earns its place because |
|---|---|
| `ask --self-test` | every example phrasing must resolve to its own intent; a deliberately broken template must fail |
| coverage | a command neither mapped nor `not_chat_facing` fails the build, so half the toolchain cannot be silently ignored |
| view completeness | every schema id in the manifest maps to blocks; an unmapped id raises rather than dumping raw JSON |
| search-join | a query for a known term returns that term's name, not `NULL` — the contentless-FTS trap, as a test |
| refusal actions | a headless POST of each refusal code asserts the offered actions match the code |
| golden pages | a fixed item id renders byte-identically, so "did I break the item page" is a diff — the pattern `lab/forever` already uses |

Cut after review, with reasons:

- **Desktop packaging.** Nuitka, pywebview, the WebView2 bootstrapper, macOS
  notarisation, $99/yr. A website needs none of it, and this was the entire reason
  the plan changed.
- **A language port.** 21 scripts plus 1,270 lines of gates. The divergence classes
  are real and enumerable (banker's rounding at `ah_settings.py:214`, unstable
  sorts at `all_recipe_flips.py:130`, dict order, Go's JSON HTML-escaping) and a
  parity harness would make it a checklist rather than a gamble — but it is a
  second implementation of logic that already works, bought before the first
  release exists. Recorded so it is not re-argued.
- **An embedding tier (T3).** `all-MiniLM-L6-v2` would add an arch-specific
  quantized blob and a native runtime; a static int8 table is ~8 MB but still buys
  only unenumerated phrasing for a closed domain. Revisit against measured miss
  rates.
- **Accounts, history, multi-user.** Nothing in the toolchain is per-user but the
  operator settings, which `ah_settings.py` already resolves.

## State at design time

- Zero third-party Python imports across the module trees. Stdlib only.
- 21 scripts at the module roots plus 10 under `gps/`. Every auction script has a
  `__main__` CLI, including `ah_settings.py`, `ah_contract.py` and `ah_players.py`
  — so every node has a process boundary and a dispatchable contract.
- `auction_plan.py:892` and `ah_contract.py:761` take `--now`, and
  `auction_plan.py:820` asserts two plans from the same cache are byte-identical.
  The determinism the chat layer relies on is already a tested invariant.
- `wow-leveling/tests/golden/douglas-falcon/` exists with `evidence.json`,
  `pack.json` and `plan.md`; `lab/forever` already runs goldens as a permanent
  parity gate. The pattern is not new here.
- CI runs Linux, Windows and macOS on Python 3.12 with no install step.
- `char_guide.py:349` shells out to `node tools/polestar.js`. The leveling path is
  already polyglot and stays so; the chat layer only dispatches to it.
- **None of the site exists yet.** No server, no routes, no templates.
- The repo is `notthott` at `/home/ian/notthott`. What keeps the old word is the
  domain, not the product: the `wow-*` modules, the `wow_forever.db` dataset and
  the `wow-forever-*` skills. The identity moved in one pass — directory, GitHub
  remote and `NOTTHOTT_HOME` — because the name change is a rename, not a
  migration.

## Hosting

No VPS and no tunnel. An Nginx Proxy Manager already terminates TLS on the LAN,
the firewall already updates a DDNS name, and NPM already issues certificates by
DNS-01 through Cloudflare. The site rides all three:

```
browser → notthott.bot → Cloudflare DNS → DDNS name → NPM :443 → app :port
```

**The catch: the domain is not at Cloudflare yet.** `notthott.bot` was registered at
Namecheap and is served by Namecheap BasicDNS
(`dns1/dns2.registrar-servers.com`). A DNS-01 challenge writes a
`_acme-challenge` TXT record into the zone; Cloudflare cannot write into a zone it
does not host, so certificate issuance fails until the zone moves. Order matters:

1. Add `notthott.bot` as a zone in Cloudflare.
2. Change the nameservers at Namecheap to the Cloudflare pair, and wait for the
   delegation to take effect.
3. Point the NPM token at **account-wide zone resources** —
   `Zone → DNS → Edit` plus `Zone → Zone → Read`, *All zones from an account* —
   then re-paste it into NPM. A zone-scoped token cannot see a zone created after
   it was issued, and that failure reads as bad credentials, which is why a fresh
   token gets minted by hand after every new domain.
4. Point the zone at the existing DDNS name. At the apex that is a CNAME, which
   only survives because Cloudflare flattens root CNAMEs; do not hand-roll an A
   record the firewall cannot keep updated.
5. Only then add the NPM proxy host and request the certificate.

Verified 2026-12-03:

- `.bot` is **not** HSTS-preloaded at the TLD level — Chromium carries `app`,
  `dev`, `page`, `new`, `foo`, `mov`, `bank`, and no `bot`. Nothing hard-locks a
  browser to HTTPS here.
- The public address is `71.244.210.83`, outside `100.64.0.0/10`. Not CGNAT, so
  inbound forwarding works; the DDNS name is what absorbs it changing.

DNS-01 means **`:80` never has to be forwarded** — only `:443` needs to reach NPM.
If Cloudflare proxying (orange cloud) is ever turned on, set SSL mode to Full
(Strict) so NPM's Let's Encrypt certificate is actually validated, or leave the
proxy off.

`server.py` binds a LAN address under a systemd unit and is never exposed
directly. NPM owns TLS, redirects and renewal.

## Build phases

Each phase ends with a green run or it does not land.

0. **Read model served.** One process, `/search?q=` over `wow_read.db`. Gate: a
   fixture term returns its rows with names, not `NULL`. Canary: a query missing
   the rowid join fails the search-join gate.
1. **Search page.** One form, one results list, links to item pages. The first
   thing a person can actually use, and the whole proof of concept.
2. **Item page.** Detail plus `item_sources` — the drops and vendors table — and
   the tooltip component. Gate: golden HTML for a fixed item id.
3. **Chat.** `intents.json` and `ask.py`, dispatching to existing commands. Gate:
   `--self-test`, the coverage canary, and refusal actions.
4. **Realm fan-out.** Realm→AH-id table; run `wow_ah_sync.py` per market. Gate: one
   run produces fresh snapshots for two realms.
5. **Hosting.** The chain is the *Hosting* section above; the phase is ordered so
   the certificate is the last thing that can fail.
   - Add `notthott.bot` to Cloudflare, then move the Namecheap nameservers and wait
     for delegation.
   - Give the NPM token account-wide zone resources and re-paste it.
   - Point the apex at the existing DDNS name as a flattened CNAME.
   - Add the NPM proxy host, request the certificate by DNS-01. `:80` is never
     forwarded; only `:443` reaches NPM.
   - Run `server.py` under systemd on a LAN address.
   Gate: a cold start serves search over `https://notthott.bot` from outside the
   LAN, certificate issued and renewing on its own.

Phases 0–2 are the proof of concept. Chat is phase 3 because it is the fun part,
which is exactly why it should not come first.

## Non-goals

No free-text answer synthesis: an unmatched question produces a menu. No accounts,
no sync, no telemetry, no user writes. No overlay or global hotkey. No desktop
binary. No writes to a neighbour module's `router/` — `engine.py` dispatches to
commands and reads documents.

## Data licensing

Read against the Blizzard Developer API Terms of Use (last updated 2019-10-01)
rather than reasoned by analogy. Not legal advice; the private-server question is
separate from the API question.

**The licence permits a website.** §02 grants the right to implement the APIs in
"services and daemons such as websites and web services", and to "distribute the
Data to end users for their personal use via Your Application". A free site serving
searches sits inside that grant.

**What it forbids:**

| Clause | Requirement | Effect here |
|---|---|---|
| §02.02 | no premium tiers, no pay-to-download, no donation gate before features | the site stays free; a tip jar after the fact is fine, gating is not |
| §02.05 | must benefit the player community; no distributing Data outside the Application | rendered pages yes, bulk data dumps no |
| §02.08 | no ad networks, no using Data to promote products | no ads, ever |
| §02.09 | may not sell, license or transfer the Data | no "download our database" |
| §02.13 | identify Blizzard as the Data source, no implied endorsement, **no Blizzard trademark in the title or URL** | `notthott.bot` is clean; see the tagline note |
| §02.15 | must post a privacy policy | needed before the site is public |
| §02.18 | **maximum 30-day TTL on all Data obtained through the APIs** | stale snapshots must be purged, not merely ignored |

§02.11 lets Blizzard revoke access at any time without notice. That, more than any
written rule, is the real exposure.

**Trademark.** §02.13 bars a Blizzard mark in the *title or URL*, so the wordmark
stays `NOTTHOTT` and the domain stays `notthott.bot`. The tagline
"World of Warcraft Database" is the one grey spot: descriptive, but it is also the
site's identity line. Keep it out of `<title>` and put "not affiliated with
Blizzard Entertainment" beside it.

**TSM is not the precedent it looks like.** TradeSkillMaster's prices come from its
own addon network, and it licenses its own aggregated data — its public-data page
permits use in websites "including paid ones" with the credit "Pricing data from
TradeSkillMaster". That permission is TSM's to give, and it does not extend to Data
pulled from Blizzard's API.

**Which makes it the better route.** TSM publishes plain CSV price feeds and
explicitly sanctions automated access to them — their ToS forbids bots and scrapers
"except through features we provide for that purpose, such as our public pricing
data files". The public-data terms then permit use in "websites and tools, including
paid ones", on four conditions:

| Condition | What it costs us |
|---|---|
| credit "Pricing data from TradeSkillMaster" with a link, wherever prices are shown | a per-price source label in the UI |
| no selling, no republishing in bulk as our own feed | no `/prices.csv` endpoint; item and search pages only — "showing prices as part of your own product is fine" |
| never present as TSM, or as endorsed by TSM | one disclaimer line |
| at most one download per file per update | conditional GET on `ETag`; the region file updates daily |

Verified live rather than from their docs: `forever/us/region/items.csv` returns 200
with `ETag` and `Last-Modified`, 568,968 bytes, columns
`itemId,name,marketValue,historical,avgSalePrice,saleRate,soldPerDay,updatedAt`, and
real rows — item 555 Rough Vulture Feathers at `saleRate` 0.403, `soldPerDay` 7.456.
Commodities are 404 for `forever`, matching their note that commodity files are
Retail-only.

**What TSM actually adds.** Most of the feed is redundant: `name` we have better from
the client data, and `marketValue` and `minBuyout` are computable from raw listings.
The three columns that are not redundant are `avgSalePrice`, `saleRate` and
`soldPerDay`, because they are *velocity* metrics — they cannot be derived from any
single auction snapshot, however often it is taken. Blizzard's API does not expose
them at all, and a site with no scanning population will never accumulate its own.

That is the difference between "cheap right now" and "will actually sell", which is
the only question a flip advisor is worth asking.

**Never blend the two silently.** TSM's `marketValue` is their weighting; ours would
be ours. A page showing one unlabelled number is a bug that gets blamed on us, not
on TSM.

**There is no TSM API.** `api.` and `app.tradeskillmaster.com` do not answer, and the
public-data root 404s with no index. The CSV files *are* the integration surface;
anything else is their desktop app talking to their own backend.

**So the helper-app paths get cut.** `db_paths.py` carries three TSM sources, and
`import_runs` shows which were ever real:

| source | used with | verdict |
|---|---|---|
| `public_csv` | real feed, runs 2/4/5 | keep |
| `appdata` | `wow-stub` fixture only, run 1 | cut |
| `savedvariables` | `wow-stub` fixture only, run 3 | cut |

Cutting costs nothing measurable and removes two liabilities: `AppData.lua` and the
addon SavedVariables are produced by TSM's desktop app under its service terms, not
published as pricing files, so automating them is the thing their ToS forbids rather
than the thing it permits. They are also a brittle Lua parse.

The freshness those paths promised is available legitimately anyway: **realm** files
refresh roughly every three hours, against a daily **region** file. This tree only
uses region because it has no Forever realm slugs — that gap, not the helper app, is
the real reason the data is a day old.

**The Blizzard side rests on an undocumented namespace.** `blizzard_forever.py` calls
`/data/wow/ruleset/{id}/auctions/{house}` with namespace `dynamic-forever-us`, so
those auction-house ids are Forever and not retail. But the file's own header records
the behaviour as *community-verified* (wowdb.dev/forever-api, checked 2026-11-23)
"because Blizzard's official docs do not list Forever namespaces". §02 licenses the
APIs Blizzard publishes; §02.11 lets it withdraw everything else without notice.

Which is the argument for making TSM's feed the public price source and keeping the
Blizzard key as local-only tooling.

## Verdict format

Every gate exits non-zero on failure and prints `case`, `expected`, `got` and the
artifact path. A clean run prints one line per gate and the fingerprint: runner
commit, `intents.json` sha256, database build id, engine version.
