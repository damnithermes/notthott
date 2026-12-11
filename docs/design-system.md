# The design system

This is the document a rendering card is judged against. It states rules, not
intentions: every rule below names the thing that checks it, and a rule nothing
can check is not in here.

**Base:** `origin/main` `2891f26` (2026-12-04). **Checked by:**
`testing/design_gate.py` (five rules, `--self-test` plants each). **Owner
rulings it encodes:** a Bootstrap behaviour layer under a 2006 skin; the five
ship-bar criteria; the 1.0 scope is the shipped routes plus item sets, spells,
NPC maps and richer search.

Three facts about this tree constrain everything here and none of them are
negotiable in a skin decision: **stdlib Python, no build step, server-rendered
HTML byte-compared against committed goldens.** A framework that needs Node to
produce its CSS is out for that reason alone; a framework that needs JavaScript
to produce its markup is out for the same reason. `lab/chat/FRAMEWORK.md` holds
the full comparison, the alternatives and the measurements behind the ruling.

## 1. The project map

Nine modules. Five own surfaces, three own data that a surface reads, and one
(`wow-assistant`) owns neither — it is agent tooling and a visitor never reaches
it, which is why it is not a row here.

| module | surfaces it owns | data source behind each | gate that proves it |
|---|---|---|---|
| `wow-site` | `/ask`, `/chat`, `/item/{id}`, `/item/{id}/tooltip`, `/quest/{id}`, `/npc/{id}`, `/npc/{id}/map`, `/addon`, `/about`, `/thanks`, `/upload`, `/talents/{class}`, `/roadmap` | `wow_read.db` (`r_items`, `r_quests`, `r_npcs` and the three contentless FTS tables); `wow_forever.db` (`items`, `item_sources`, the `db2_` tables); `wow-character/<slug>/` state folders; `wow-timeline/data/timeline.json`; `wow-talents/data/talents-<build>.json`; the pinned Forever world dump's `creature` spawns and the client tables' `UiMap`/`UiMapAssignment` rectangles, read by the offline chart builder into the gitignored map cache; `docs/roadmap.md` and its projection `wow-site/data/roadmap.json`; `wow-site/content/*.toml` | `capability_gate.py` (route → schema probe), `site_gates.py` (six byte-compared goldens, escaping, search order, refusal codes, the talents page's tier span, the roadmap page's states), `map_gate.py` (the chart cache, its pins and its three absence states), `no_model_gate.py` (no model, no outbound network at request time) |
| `wow-sync` | `/search`, `/character/{slug}` | the read model it builds (`wow_read_build.py`) over `wow_forever.db`, and the character folder `wow_character_sync.py` writes | `capability_gate.py`, `site_gates.py` (search order, the contentless-join case), `import_stress.py` (the importer) |
| `wow-leveling` | `/plan/leveling` (twice: chain, and chain plus open quests), `/plan/turnins`, `/plan/guide/{slug}` | `data/route-levels.json`, the guide packs, `forever-db/data/quest.jsonl` from the polestar checkout; `wow-leveling/out/<slug>/` for a drafted guide | `capability_gate.py`, `site_gates.py` (the leveling golden) |
| `wow-auction` | `/plan`, `/plan?report=1`, `/flips`, `/professions`, `/flip-scan`, `/vendor-watch` | the pinned snapshot in `ah_cache.db`, the TSM CSV feed, `router/settings/defaults.json` for house and cut | `money_contract.py`, `auction_stress.py`, `capability_gate.py` (the plan golden) |
| `wow-timeline` | `/timeline` | `data/timeline/<build>.json` ledgers, assembled into `data/timeline.json` | `capability_gate.py`, `site_gates.py` (the timeline golden) |
| `wow-talents` | none — it owns the talent document and its score | `data/talents-<build>.json`, built from the client's `Talent`, `TalentTab`, `NumTalentsAtLevel`, `Spell`, `SpellEffect` and `SpellName` tables | `wow-talents/build.py --check`, `wow-talents/tests/test_talents.py` |
| `wow-character` | none — it is the state contract | `STATE-CONTRACT.md`; `wow-character/<slug>/` written only by the importer | `capability_gate.py` (declared non-capability), `site_gates.py` (the character page's own cases) |
| `wow-learning` | none — it is the gap ledger | `snapshot/gaps.json`, `repairs.json` | `learning_gate.py` |

The surface table is the machine-readable half of the map: one row per route the
router can draw, carrying the schema id the router draws and the golden that pins
its bytes. `testing/design_gate.py` reads it and fails when the router can draw a
schema the table does not have, or when the table names a schema the router
cannot draw. A surface whose capability is `not-yet` (the page is built, its data
is absent on this host) keeps its row and its route, gets no receipt, and appears
by name and card in `wow-site/data/receipts.json`'s `pending` block instead.

| surface | route | schema id | module | golden |
|---|---|---|---|---|
| front door: wordmark, one permanent tagline, one centred 580px field (fluid on mobile); no nav, notices or footer before input | `/` | `search-results` | `wow-site` | — |
| ask the door | `/ask?q={q}` | `ask-menu` | `wow-site` | `ask-thunderfury.html` |
| conversation column | `/chat` | `chat-page` | `wow-site` | — |
| search results | `/search?q={q}` | `search-results` | `wow-sync` | — |
| item detail | `/item/{id}` | `item-page` | `wow-site` | `item-868.html` |
| item hover card | `/item/{id}/tooltip` | `item-tooltip` | `wow-site` | — |
| item set detail | `/set/{id}` | `set-page` | `wow-site` | `set-1.html` |
| spell detail | `/spell/{id}` | `spell-page` | `wow-site` | `spell-1022.html` |
| quest detail | `/quest/{id}` | `quest-page` | `wow-site` | — |
| NPC detail | `/npc/{id}` | `npc-page` | `wow-site` | — |
| NPC map | `/npc/{id}/map` | `npc-map-page` | `wow-site` | — |
| leveling chain | `/plan/leveling?level={level}` | `leveling-plan` | `wow-leveling` | `leveling-48-alliance.html` |
| turn-in locations | `/plan/turnins?ids={ids}` | `quest-endpoints` | `wow-leveling` | — |
| route and open quests | `/plan/leveling?level={level}&character={slug}` | `leveling-plan` | `wow-leveling` | — |
| drafted guide | `/plan/guide/{slug}` | `drafted-guide` | `wow-leveling` | — |
| purse plan | `/plan?character={player}&race={race}&professions={professions}&realm={realm}` | `wow-auction-plan/1` | `wow-auction` | `plan-canary.html` |
| plan verdict | `/plan?report=1&character={player}&race={race}&professions={professions}&realm={realm}` | `wow-auction-report/1` | `wow-auction` | — |
| per-craft margins | `/flips?character={player}&race={race}&professions={professions}&realm={realm}` | `wow-auction-flips/1` | `wow-auction` | — |
| professions | `/professions` | `wow-auction-professions/1` | `wow-auction` | — |
| flip scan | `/flip-scan` | `wow-auction-flip-scan/1` | `wow-auction` | — |
| vendor watch | `/vendor-watch` | `wow-auction-vendor-watch/1` | `wow-auction` | — |
| addon install | `/addon` | `addon-install` | `wow-site` | — |
| build timeline | `/timeline` | `timeline-page` | `wow-timeline` | `timeline.html` |
| talent trees | `/talents/{class}?level={level}` | `talents-page` | `wow-talents` | — |
| about | `/about` | `about-page` | `wow-site` | — |
| credits | `/thanks` | `thanks-page` | `wow-site` | `thanks.html` |
| how an answer is made | `/how` | `how-page` | `wow-site` | — |
| page construction proof | `/prove` | `prove-page` | `wow-site` | `prove-item.html` |
| known gaps | `/gaps` | `gaps-page` | `wow-site` | — |
| roadmap | `/roadmap` | `roadmap-page` | `wow-site` | — |
| stats dashboard | `/stats` | `stats-dashboard/1` | `wow-site` | — |
| the loop's own record | `/pulse` | `pulse-page` | `wow-site` | — |
| upload a dump | `/upload` | `dump-plan` | `wow-site` | — |
| character | `/character/{slug}` | `character-page` | `wow-sync` | — |

Two schemas are infrastructure, not surfaces: `not-found` and `unavailable` are
drawn by the router for any path and any module failure, and both appear in
section 4 as components (error state) rather than as rows. The not-yet capability
(repair cost, `t_771213be`) has no row here because it has no route; it enters
this table on the commit that gives it one.

**A card that cannot be placed on this map is not work.** Either it names a
module and a surface above, or it adds a row to this table (and to
`wow-site/CAPABILITIES.md`) in the same commit. Capture work that no surface
reads is not on the map either; section 5 says where that line is.

## 2. The ship bar

Five criteria. Each names how it is checked, and the measured state today, from
the tree at `2891f26` — not from an intention.

### 2.1 Every capability is reachable in ≤2 clicks from `/ask` or search

*Checked:* the manifest and the intent table are compared by
`ask.audit_manifest`, which fails when a shipped row has no intent. The click
count is then read off the two doors, not counted by hand.

*Measured:* 24 shipped capability rows, 23 schema ids, 23 visitor intents (the
24th row is `/ask` itself — the door names no answer of its own). `audit_manifest`
returns no problem, so every capability except the door is one menu row on
`/ask` — a link when the route takes no value from the visitor (`/about`,
`/timeline`), otherwise the menu's example phrasing (`item 19019`, `what next at
43`); a phrasing that does not say every slot the route takes is answered with
the missing field named, never a value invented. One link to `/ask` from
`/search` puts any of them at two clicks. A menu row for a route with an
unfilled slot carries no `href` at all.

*Re-counted after `/roadmap` was added:* 25 shipped capability rows, 24 schema
ids, 24 visitor intents, and `audit_manifest` still returns no problem. The page
is both a nav link and a menu row, so it is one click from `/ask` and two from
`/search`, and no row without a route is counted.

*The gap this measurement found, which no earlier card had:* `/search` is the
only page that links to `/ask`. Every other document page — `/item/{id}`,
`/quest/{id}`, `/timeline`, `/about`, `/plan/leveling`, all of them — carries one
link, the wordmark, back to `/`. So the budget holds **from the two doors** and
fails from everywhere else, because there is no navigation. That is why `nav` is
a component in section 4 and not decoration: without it the first criterion is a
claim about two pages.

The measurement, stated so it can be repeated: every shipped route in the
manifest was fetched with the gate's own probe values. Eighteen answered 200 and
were read for `href="/ask"`; the six that need a configured market answered the
engine's refusal page (409) and were read at that page, which also carries no
link to the doors. All 24 carry no `nav`.

*Second gap, measured the same way:* the site has no `<nav>` landmark at all. The
shell is `header.site`, `main.page`, `footer.site`. A visitor arriving on an item
page by search engine has no route into the rest of the site except the brand
link. **Closed in `t_a1f970aa`**: the shell now carries `nav.site__nav` with `/ask`
and `/search` and a skip link to `#main`, and the post-change measurement in 2.2
is the proof.

### 2.2 Keyboard-reachable, visible focus, AA contrast, real landmarks

*Checked:* per component, as an acceptance list (section 4 gives each component
its own a11y line). In a browser, not by reading CSS: Tab through the page and
read the computed outline of the focused element; compute contrast from the token
pairs; count landmarks in the DOM.

*Measured in the browser at `2891f26`* (`/ask`, Chromium, 390×844):

- Tab order reaches the wordmark, the search input, the submit button, then the
  menu links — 13 tabbables, all in DOM order.
- Every one of them matches `:focus-visible` and resolves to `outline: 2px solid
  rgb(51, 102, 153)` with `outline-offset: 1px`. The focus ring is real, not
  declared and dropped by a later rule.
- Landmarks at `2891f26`: `header`, `main`, `footer` — and **no** `nav`, no skip
  link. That was the failing state; the re-measurement below is the fix.
- Contrast: the four required pairs pass (ink on page 14.59, ink on zebra 15.24,
  `#369` on page 5.31, focus ring on page 5.31). The audit found six small-text
  pairs in the shipped stylesheet, the input border, and the quality names the
  tooltip draws on its own navy, all under their minimum. `t_e2f2eb63` fixed
  every one against every surface it lands on; 3.6 carries the pairs and the
  arithmetic, and the table is now 30 rows rather than 23 because the tooltip's
  background joined it.

*Re-measured after `t_a1f970aa`* (`/ask`, `/chat`, `/item/868`; Chromium;
1280×800 and 390×844; the same probe, with the HTTP cache disabled so a stale
`tokens.css` cannot answer for the new one):

- Landmarks: `header`, `nav[site]`, `main`, `footer` on all three pages. `/chat`
  also carries the turn document's own `footer`, which is a content block inside
  a turn and not a page landmark — a defect of the turn renderer, recorded on
  this card and left for its own.
- Tab order at 1280 on `/chat`: wordmark, **skip link**, `Ask`, `Search`, the
  clear button, the turn's links, the footer's source link, the composer — the
  nav and its skip link come before `main`. Every stop resolves to `outline: 2px
  solid rgb(51, 102, 153)`, `outline-offset: 1px`, `box-shadow: none`.
- The nav's ring needed the one named override in 3.7's tenth row: 5.3.3 declares
  `outline: 0` and a hardcoded blue `box-shadow` on `.nav-link:focus-visible`.
- The skip link is 1×1 and clipped until focused, then inline at 99×19 px with
  the same ring; it is the second tab stop on every page.
- Everything the criterion names is otherwise unchanged: body type, table cell
  padding, control chrome and the page focus ring are identical to the
  pre-change measurement at both widths. Page height grows by exactly the nav
  line, 23.94 px, on every page — the parity table is on the card.

### 2.3 390px is first class and measured

*Checked:* `document.documentElement.scrollWidth` against `window.innerWidth` in
a 390×844 emulation; **equal**, not "looks fine".

*Measured:* `/ask`, `/search?q=thunder`, `/item/868`, `/chat`, `/timeline`,
`/plan/leveling?level=43` — 390/390 on all six. Body type drops to 12px below
640px by media query, table cell padding to `2px 4px`, and the comment grid
collapses to one column.

Acceptance for any migrated surface: the same two numbers, recorded on the card.
A surface measured at 1280 only is not measured.

### 2.4 Every surface has empty, error and unknown states

*Checked:* the three states are named per surface in the card that ships it, and
`site_gates.py` holds the ones that exist as documents (a refusal code per case,
an empty page per case). A state that cannot be produced by a document is a
markup defect, not a copy defect.

The three states, with the shipped copy that satisfies them:

| state | means | shipped answer |
|---|---|---|
| empty | the source answered, and the answer was nothing | `/chat`: "Nothing asked yet. Every answer is a page this site already draws…"; `/timeline`: `timeline__empty` when a build carries no changes; `/flip-scan`: the filter found nothing, said in those words — not that the book holds no mispricing |
| error | a source could not be read | `unavailable` schema; `/item`: "The game client's item table could not be read" (distinct from "has no row for this id") |
| unknown | the source has nothing to say about this subject | `not-found` schema; `/item`: "The game client's item table has no row for this id in build …"; a level-only leveling request answers `quest_state_required` rather than borrowing an operator's quest log |

### 2.5 An unknown answer always hands the visitor a next step

*Checked:* `site_gates.py` asserts the offered actions per refusal code, and the
`/ask` menu is compared to the intent table on every run.

*Quoted from the shipped copy* (`wow-site/view.py`, `ask_menu`):

- Nothing matched: *"Nothing here reads “{line}” as a question this site
  answers."* — followed by the table *"What a visit can reach"*, every intent in
  manifest order, each a link. The refusal is a menu, never a guess.
- One field missing: *"That reads as {capability}, but it needs {fields}.
  Nothing was filled in to get past it."* then *"Say just “{value}”: the question
  is kept for the next line, so nothing has to be repeated."*
- Two intents fit: *"“{line}” fits more than one answer ({names}), and this page
  will not pick one for you."* then the candidates as links, with the search that
  turns a name into an id offered beside them.

A new surface inherits the rule, not the wording: an unmatched answer is a menu
of things the site can actually draw, and every row of it is reachable.

### 2.6 Bytes per page are recorded, not capped

*Checked:* recorded per surface on the card that changes it, beside the previous
value, with a regression guard. The ship bar adds **no cap of its own** — a cap on
a page that must show 62,831 drop rows is a cap on the data, not on the design.

One cap already exists and stays where it is: `testing/site_gates.py` fails a
three-turn chat page over 64,000 B and the shell assets it names over 64,000 B.
That is a regression guard on the page with the most machinery behind it, not a
design budget, and it is deliberately not extended to the other surfaces.

*Measured at `2891f26`* (bytes of HTML; the six goldens are the committed bytes,
the rest are a live fixture server):

| surface | HTML bytes |
|---|---|
| `/item/{id}` | 7,448 |
| `/quest/{id}` | 9,924 |
| `/thanks` | 11,219 |
| `/about` | 2,524 |
| `/ask` | 2,345 |
| `/chat` | 2,200 |
| `/search` | 2,181 |
| `/upload` | 2,219 |
| `/addon` | 5,126 |
| `/npc/{id}` | 2,950 |
| `/plan/leveling` | 2,091 |
| `/plan/turnins` | 1,612 |
| `/plan/guide/{slug}` | 1,773 |
| `/timeline` | 108,121 |
| `/plan` | 3,496 (golden) |
| six market routes and `/character/{slug}` | not recorded: they need a configured market or a character folder; record on the first card that serves them from a fixture |

The per-page constant, shared by all of them: three stylesheets 24,218 B raw /
7,409 B gzip (`style.css` 10,551, `theme-2006.css` 10,398, `tooltip.css` 3,269)
and three scripts 10,473 B raw / 4,151 B gzip (`tooltip.js` 3,121, `chat.js`
4,915, `timeline.js` 2,437) — 34,691 B raw / 11,560 B gzip for all six. The AA
pass in `t_e2f2eb63` added 608 B of CSS: the tooltip's quality block is 619 B
and `theme-2006.css` lost 11.

`site_gates.py`'s own number is smaller on purpose and is not a second opinion:
its `chat-media` case counts the four files a chat page loads directly
(`style.css`, `tooltip.css`, `tooltip.js`, `chat.js` = 21,856 B) and not
`theme-2006.css` or `timeline.js`, because it is answering "what does this page
pull", not "what does the skin cost". A migration card reports the full constant
and the page.

Bootstrap 5.3.3 for comparison: 232,803 B / 30,777 B gzip CSS and 80,721 B /
23,700 B gzip JS as a bundle — which is why the implementation card ships
per-component JS, and why the byte number is recorded per surface: that constant
is about to get heavier and everyone should see it.

*Re-measured after `t_a1f970aa`*, same three pages, same method, page plus every
same-origin asset it links:

| surface | HTML bytes | total transferred | gzip |
|---|---|---|---|
| `/ask` | 2,345 → 2,681 | 29,076 → 271,617 | 9,375 → 43,723 |
| `/chat` (one turn) | 3,768 → 4,686 | 35,414 → 279,457 | 11,755 → 46,609 |
| `/item/{id}` | 7,448 → 7,784 | 34,179 → 276,720 | 10,772 → 45,118 |

The per-page constant became: Bootstrap 5.3.3 `bootstrap.min.css` 232,803 B raw /
30,858 B gzip, vendored whole and byte-identical to the npm release
(`vendor/MANIFEST.json`), plus `tokens.css` 9,402 B raw / 3,386 B gzip. The
hand-written sheets did not change. So a page went from 9.4 KB to 43.7 KB gzip:
the machinery, priced. It is served `immutable` for a year because the pin is the
contract, so a returning visitor pays for it once; a fresh visitor pays 34 KB
gzip more than before. The HTML grows by 336 B on every page (the nav, the skip
link and two stylesheet links), and the other surfaces carry the same asset
constant — their own HTML grows by that 336 B plus whatever their markup gained.

`site_gates.py`'s own number is smaller on purpose and is not a second opinion:
its `chat-media` case counts the four files a chat page loads directly
(`style.css`, `tooltip.css`, `tooltip.js`, `chat.js` = 21,237 B) and not
`theme-2006.css` or `timeline.js`, because it is answering "what does this page
pull" of the hand-written skin. Since `t_a1f970aa` it also prints the vendored
stylesheet's size and the page's whole weight, and it fails if a `/vendor/`
stylesheet the page links is not a file `vendor/MANIFEST.json` hashes. The 64 KB
caps above stay on the hand-written four. A migration card reports the full
constant and the page.

## 3. Tokens

Every token is a CSS custom property with a `--nt-` prefix, declared once in
`wow-site/static/tokens.css` and consumed by both the theme and the skin over
Bootstrap. Values are **units of one kind per scale**: px for type and space, hex
for colour, no rem for either — the 2006 look is a fixed-density look, and a rem
scale is the first thing that makes a 13px page render at 16px on a machine whose
owner changed a browser default.

### 3.1 Type

| token | value | used for |
|---|---|---|
| `--nt-font-sans` | `Verdana, Tahoma, "DejaVu Sans", sans-serif` | everything but code |
| `--nt-font-mono` | `Menlo, Consolas, "DejaVu Sans Mono", monospace` | `code`, `pre.command`, `pre.guide` |
| `--nt-type-base` | `13px` | body |
| `--nt-type-mobile` | `12px` | body below 640px |
| `--nt-leading` | `1.45` | body |
| `--nt-type-h1` | `20px` | page heading (17px below 640) |
| `--nt-type-h2` | `13px` | section heading, with a 1px rule under it |
| `--nt-type-h3` | `13px` | sub-heading |
| `--nt-type-small` | `11px` | `small`, meta, footer |
| `--nt-type-table` | `12px` | table body (11px below 640) |
| `--nt-type-th` | `10px` | table head, uppercase, `letter-spacing: .05em` |
| `--nt-type-wordmark` | `21px` | `NOTTHOTT`, weight 700 |

### 3.2 Space

One scale, in px, no step larger than the next by more than a factor of two:
`--nt-space-1` 2px, `-2` 4px, `-3` 6px, `-4` 8px, `-5` 10px, `-6` 12px, `-7` 14px,
`-8` 16px, `-9` 18px, `-10` 28px, `-11` 32px. Page: `--nt-page` 1080px,
`--nt-gutter` 16px. Table cells: `--nt-cell-pad` `2px 6px`, `--nt-cell-pad-mobile`
`2px 4px`.

### 3.3 Colour

| token | value | where |
|---|---|---|
| `--nt-paper` | `#f4f1e8` | page |
| `--nt-panel` | `#fbfaf4` | raised block: notice, comments, composer |
| `--nt-band` | `#e9e4d6` | table head, block banner |
| `--nt-shell` | `#efebe0` | site header and footer |
| `--nt-zebra` | `#f8f6ef` | even table rows |
| `--nt-row-hover` | `#efeadb` | table row hover |
| `--nt-fill` | `#ffffff` | control fill |
| `--nt-rule` | `#b5ad99` | the 1px rule that separates blocks |
| `--nt-hair` | `#d9d2bf` | the fainter 1px between rows and comments |
| `--nt-cell` | `#d4cdbb` | table cell grid |
| `--nt-ink` | `#1f1f1f` | body text |
| `--nt-ink-muted` | `#666666` | small print, meta |
| `--nt-ink-th` | `#444444` | table head text |
| `--nt-link` | `#336699` | links, focus ring |
| `--nt-link-hover` | `#1a4d80` | link hover and focus |
| `--nt-link-visited` | `#664488` | visited links |
| `--nt-wordmark` | `#16215e` | the navy wordmark |
| `--nt-gold` | `#8a5a2b` | banner label, the accent rule on a notice |
| `--nt-good` | `#2f6b2f` | a positive score |
| `--nt-bad` | `#a03030` | a negative fact |
| `--nt-focus` | `#336699` | focus ring (same ink as a link, on purpose) |
| `--nt-control-border` | `#767676` | input and button boundary |
| `--nt-q-poor` | `#6b6b6b` | quality 0 |
| `--nt-q-common` | `#1f1f1f` | quality 1 |
| `--nt-q-uncommon` | `#177717` | quality 2 |
| `--nt-q-rare` | `#0064c4` | quality 3 |
| `--nt-q-epic` | `#8f2bd6` | quality 4 |
| `--nt-q-legendary` | `#a8560f` | quality 5 |
| `--nt-q-artifact` | `#966000` | quality 6 |
| `--nt-q-heirloom` | `#0070a0` | quality 7 |

The quality colours are the game's own hues, darkened until they pass AA on
cream. They are canon at the hue, ours at the lightness — that is the whole
concession the joke needs. Each tier gets its own: epic is violet and legendary
is warm orange, because the colour is the only channel that carries the tier
and two tiers on one hue is a false claim about the game. The tooltip is the one
surface that cannot take that lightness (its card is `#080e28`), so it repeats
each hue lighter and audits the result rather than inheriting a colour it cannot
show — one class per rule, same rule.

### 3.4 Borders, focus, density

| token | value |
|---|---|
| `--nt-border` | `1px` |
| `--nt-accent` | `3px` (notice and `pre` left border) |
| `--nt-radius` | `0` |
| `--nt-focus-width` | `2px` |
| `--nt-focus-offset` | `1px` |
| `--nt-cell-pad` | `2px 6px` |
| `--nt-table-margin` | `12px` |

There is no shadow token and no gradient token: both are forbidden by the brief,
and a token that exists to be zero is a licence to use it.

### 3.5 The Bootstrap mapping

The skin overrides Bootstrap **by variable**, in `tokens.css`, loaded after
Bootstrap's stylesheet. This is the load-bearing table: a selector that
out-specifies Bootstrap is a review defect, and the gate can see one (rule 1
proves every name below resolves; rule 5 refuses a bare `!important`).

The right-hand names were enumerated from the Bootstrap **5.3.3** release
(456 distinct `--bs-` variables). The pin landed in `t_a1f970aa`:
`vendor/bootstrap/bootstrap.min.css`, sha256 `3c8f27e6…`, MIT, from the npm
tarball whose sha512 the registry publishes — `vendor/MANIFEST.json` records both
the per-file sha256 and that tarball digest. `design_gate` re-proves every name
in the table against the vendored file (446 variables defined, every name here
resolves), so a version bump that renames one turns CI red instead of turning a
page ugly.

| `--nt-` token, or the component it styles | → Bootstrap variable |
|---|---|
| `--nt-paper` | `--bs-body-bg` |
| `--nt-panel` | `--bs-tertiary-bg` |
| `--nt-band` | `--bs-secondary-bg` |
| `--nt-shell` | `--bs-secondary-bg` |
| `--nt-rule` | `--bs-border-color` |
| `--nt-hair` | `--bs-border-color-translucent` |
| `--nt-cell` | `--bs-table-border-color` |
| `--nt-zebra` | `--bs-table-striped-bg` |
| `--nt-row-hover` | `--bs-table-hover-bg` |
| `--nt-ink` | `--bs-body-color` |
| `--nt-ink-muted` | `--bs-secondary-color` |
| `--nt-link` | `--bs-link-color` |
| `--nt-link-hover` | `--bs-link-hover-color` |
| `--nt-font-sans` | `--bs-font-sans-serif` |
| `--nt-font-mono` | `--bs-font-monospace` |
| `--nt-type-base` | `--bs-body-font-size` |
| `--nt-leading` | `--bs-body-line-height` |
| `--nt-border` | `--bs-border-width` |
| `--nt-radius` | `--bs-border-radius`, `--bs-border-radius-sm`, `--bs-border-radius-lg` |
| `--nt-focus` | `--bs-focus-ring-color`, `--bs-focus-ring-width`, `--bs-focus-ring-opacity` |
| `--nt-gutter` | `--bs-gutter-x` |
| `--nt-ink` (headings) | `--bs-heading-color` |
| button chrome | `--bs-btn-bg`, `--bs-btn-color`, `--bs-btn-border-color`, `--bs-btn-border-width`, `--bs-btn-border-radius`, `--bs-btn-padding-x`, `--bs-btn-padding-y` |
| link underline | `--bs-link-decoration` |

Three tokens have **no Bootstrap variable**, and saying so is part of the map:

- `--nt-link-visited` — Bootstrap 5 has no visited-link variable. One plain
  `a:visited` rule carries it. Not an override, not a fight: nothing else
  declares it.
- `--nt-cell-pad` — the table cell padding in 5.3.3 is a literal
  `padding: 0.5rem 0.5rem` on `.table > :not(caption) > * > *`; `.table-sm` is
  `0.25rem`. Our 2px/6px is neither, so this is one named selector override of
  that rule (see 3.7).
- `--nt-ink-th`, `--nt-gold`, `--nt-good`, `--nt-bad` and the quality colours —
  semantic colours with no `--bs-` equivalent; they are consumed by our own
  selectors and by `--bs-` derived ones where a Bootstrap component needs them.

### 3.6 Contrast, computed

Every pair below is computed from the two hex values by the gate
(`testing/design_gate.py`, relative luminance per WCAG 2.x) — the ratio in prose
is not trusted, and the table carries no ratio column at all. 4.5:1 for text at
any size we use (13px is not large text); 3:1 for the focus ring and control
boundaries, which are non-text.

| pair | foreground | background | minimum |
|---|---|---|---|
| ink on page | `#1f1f1f` | `#f4f1e8` | 4.5 |
| ink on table zebra | `#1f1f1f` | `#f8f6ef` | 4.5 |
| ink on band | `#1f1f1f` | `#e9e4d6` | 4.5 |
| ink on panel | `#1f1f1f` | `#fbfaf4` | 4.5 |
| link on page | `#336699` | `#f4f1e8` | 4.5 |
| visited link on page | `#664488` | `#f4f1e8` | 4.5 |
| hovered link on page | `#1a4d80` | `#f4f1e8` | 4.5 |
| muted ink on page | `#666666` | `#f4f1e8` | 4.5 |
| table head ink on band | `#444444` | `#e9e4d6` | 4.5 |
| gold banner label on panel | `#8a5a2b` | `#fbfaf4` | 4.5 |
| good score on its tint | `#2f6b2f` | `#eef4ea` | 4.5 |
| bad on panel | `#a03030` | `#fbfaf4` | 4.5 |
| wordmark on shell | `#16215e` | `#efebe0` | 4.5 |
| uncommon on page | `#177717` | `#f4f1e8` | 4.5 |
| rare on page | `#0064c4` | `#f4f1e8` | 4.5 |
| epic on page | `#8f2bd6` | `#f4f1e8` | 4.5 |
| legendary on page | `#a8560f` | `#f4f1e8` | 4.5 |
| poor on page | `#6b6b6b` | `#f4f1e8` | 4.5 |
| artifact on page | `#966000` | `#f4f1e8` | 4.5 |
| heirloom on page | `#0070a0` | `#f4f1e8` | 4.5 |
| focus ring on page | `#336699` | `#f4f1e8` | 3.0 |
| focus ring on panel | `#336699` | `#fbfaf4` | 3.0 |
| focus ring on control fill | `#336699` | `#ffffff` | 3.0 |
| control boundary on page | `#767676` | `#f4f1e8` | 3.0 |
| common name on tooltip | `#e6eafb` | `#080e28` | 4.5 |
| uncommon name on tooltip | `#3fae3f` | `#080e28` | 4.5 |
| rare name on tooltip | `#4a9eff` | `#080e28` | 4.5 |
| epic name on tooltip | `#bd7bff` | `#080e28` | 4.5 |
| poor name on tooltip | `#9d9d9d` | `#080e28` | 4.5 |
| artifact name on tooltip | `#d68a00` | `#080e28` | 4.5 |
| heirloom name on tooltip | `#2f9fd0` | `#080e28` | 4.5 |

Computed, in order: 14.59, 15.24, 12.98, 15.76, 5.31, 6.77, 7.69, 5.08, 7.67, 5.61, 5.75,
6.78, 12.47, 5.04, 5.14, 5.34, 4.72, 4.68, 4.86, 5.31, 5.74, 6.00, 4.02,
15.88, 6.65, 6.91, 6.74, 7.02, 6.79, 6.33. Every one clears its minimum.

Why the tooltip is in this table. A quality class paints in three places: the
item page's `h1.page-title`, a chat turn's `h3.turn__title`, and the name line
inside the card — the first two on cream. In a table it rides on
`<a class="q-x item-link">`, and `a.item-link { color: inherit }` out-specifies
it, so a result row shows ink and a separate quality column carries the word —
which is why the recorded `#6b6b6b` and `#966000` still hold (4.72, 4.68 on the
page) and why no hover row darkens under them. The card is
the hard case: on `#080e28` the ink quality is 1.15:1 and every cream value is
between 3.16 and 3.60, and no hex clears 4.5 against both `#f4f1e8` and
`#080e28` — a value would need luminance ≥0.206 for the card and ≤0.158 for the
paper, so the window is empty. The card carries its own lightness per hue, and
those seven pairs are in this table instead of an exception being written
around them.

**What the stylesheet shipped, and what `t_e2f2eb63` changed.** The left columns
are the defects in `wow-site/static/theme-2006.css` at `2891f26`; the right
columns are what the CSS carries now. Every literal below is a colour value and
nothing else moved in the three stylesheets; the pre-fix numbers are the reason
each row exists.

| token or rule | was | computed | needs | now | computed |
|---|---|---|---|---|---|
| `--faint` | `#8a8a8a` | 3.06 | 4.5 | removed as a text colour; `var(--muted)` `#666666` carries the five rules that used it, in `theme-2006.css` and `style.css` | 5.08 |
| `--uncommon` | `#1e8f1e` | 3.72 | 4.5 | `#177717` | 5.04 |
| `--rare` | `#0070dd` | 4.26 | 4.5 | `#0064c4` | 5.14 |
| `--epic` / `--legendary` | `#a335ee` | 4.32 | 4.5 | `#8f2bd6` | 5.34 |
| `.q-poor` | `#9d9d9d` | 2.40 | 4.5 | `#6b6b6b` | 4.72 |
| `.q-artifact` | `#b06a00` | 3.79 | 4.5 | `#966000` | 4.68 |
| input and button border | `#8f8f8f` | 2.86 | 3.0 | `#767676` | 4.02 page, 4.54 field fill, 3.00 pressed button |

`--legendary` was a second literal tuned to the same hue as `--epic`; it now
reads `var(--legendary)` in the rule and the token, which is the same colour
with one place to change it. The tooltip's seven quality colours are new rules in
`tooltip.css` rather than values on a token, because that file owns the card's
inside: they are the only selectors this card added, and 3.6 lists each one as a
pair so the gate checks them like any other.

Decorative rules — the table cell grid `#d4cdbb` (1.40) and the block rule
`#b5ad99` (1.98) — are **not** in that list and must not be: WCAG 1.4.11 applies
to boundaries that carry meaning (a control's edge, a focus indicator), not to a
separator that only draws a line. The meaning in a table is carried by the head
band, the zebra and the text contrast, all of which pass. Pretending otherwise
would buy a heavier-looking table and nothing else.

### 3.7 The undo inventory

This is the real cost of the joke, and it belongs in the document rather than in
a migration surprise: Bootstrap brings opinions that 2006 turns off. Each row
names the mechanism that removes it, and each mechanism is either a variable
(cheap, and what the gate checks) or a named selector override (a review item).

| Bootstrap brings | 2006 says | removed by |
|---|---|---|
| corner radius `.25rem`/`.375rem`/`.5rem` on every control and panel | square | `--bs-border-radius`, `--bs-border-radius-sm`, `--bs-border-radius-lg`, `--bs-btn-border-radius` set to `0` |
| box shadows on popovers, dropdowns, focus rings | none | `--bs-box-shadow`, `--bs-box-shadow-sm`, `--bs-box-shadow-lg` set to `none` |
| `1rem` body type, `2.5rem` headings | 13px body, 20px h1 | `--bs-body-font-size`, `--bs-body-font-family`, `--bs-heading-color`; heading *sizes* in 5.3.3 are rules, not variables, so one `h1, h2, h3` block names them |
| system UI font stack | Verdana/Tahoma | `--bs-font-sans-serif` |
| gradient buttons and navbar | flat | `--bs-gradient: none` |
| `0.5rem` table cell padding | `2px 6px` | one named selector override of `.table > :not(caption) > * > *` (no variable exists in 5.3.3) |
| focus ring as a `box-shadow` | a 2px outline with 1px offset | `--bs-focus-ring-width`, `--bs-focus-ring-color`, `--bs-focus-ring-opacity`; the outline property itself is one rule |
| `nav-link`'s focus ring: `outline: 0` plus `box-shadow: 0 0 0 .25rem rgba(13,110,253,.25)` | the same 2px outline, no glow | one rule on `nav.site__nav .nav-link:focus-visible`: no variable reaches either declaration. `.btn:focus-visible` and `.form-control:focus` have the same shape, and their cards add their own |
| underlined-by-default links turned off | no underline until hover | `--bs-link-decoration: none`, restored on hover and focus |
| `1rem` gutter grid | 16px gutter, 1080px page | `--bs-gutter-x` |

Eight of the ten rows are removed by variables. Of those, two also need one
named rule each beside the variable (heading *sizes and weight*, and the
`outline` property itself, which is not a variable). Two rows are pure selector
overrides, because 5.3.3 has no variable for either: table cell padding, and the
nav link's focus ring — the row this card found while implementing the nav. A
further row from a later card goes in this table in the same commit: the count is
the cost estimate.

### 3.8 Measured against the reference

The skin imitated a memory. Nothing in this tree was a capture of the site it
imitates, so the lineage `Thottbot → memory of Thottbot → theme-2006.css →
tokens.css → mockups` had no artefact at any hop. `lab/design/reference/` puts
one there: five whole pages captured from the Internet Archive at real size
(1280px viewport, 1x, full page), each with the six provenance fields — file,
source URL, capture instant, snapshot id, sha256, archivist — recorded in
`PROVENANCE.md` and enforced by the measuring tool before it measures anything.
The captures are reference-only analysis artefacts: not linked from a page, not
copied into `wow-site/static/`, never served.

The instrument is `testing/design_reference.py`. It reads the captures, the
computed-style probes written when each page was rendered, this tree's tokens
and §3.1's type table; it decodes the PNGs with the standard library, so it
needs no build step and no imaging dependency. A capture with no provenance row
and a capture whose sha256 disagrees with its row are both refused by name, and
so is a probe sidecar whose hash no longer matches its row — the type, density
and link numbers are read from those sidecars, so a hash over the pixels alone
would let a forged number into the report while every capture still checked out.
`--self-test` plants all three defects and requires each refusal.

```
$ python3 testing/design_reference.py
Thottbot reference vs this skin
  5 captures, 54,708,800 pixels, 5 provenance rows, every sha256 matches
  source: lab/design/reference/captures   tokens: wow-site/static/tokens.css   type: docs/design-system.md §3.1
  visited colour read from thottbot-1-20070619.css

PALETTE   top 8 colours by pixel count, nearest --nt-* token
  colour     share  token                 token hex      dE
  #ffffff   74.69%  --nt-fill             #ffffff      0.00
  #ffff88    9.46%  --nt-hair             #d9d2bf     50.41
  #cccccc    4.65%  --nt-cell             #d4cdbb      9.86
  #dddddd    0.97%  --nt-shell            #efebe0      7.66
  #000055    0.74%  --nt-wordmark         #16215e     21.28
  #282828    0.66%  --nt-ink              #1f1f1f      4.36
  #aaaaaa    0.46%  --nt-rule             #b5ad99     11.39
  #0000ff    0.23%  --nt-q-epic           #8f2bd6     42.15
  mean dE of the top 8: 18.39

TYPE RAMP   reference median vs docs/design-system.md §3.1
  role                reference                               ours                                        delta
  family              arial, garamond, helvetica              Verdana, Tahoma, "DejaVu Sans", sans-s      +0.00 shared families
  body size           16.00                                   13.00                                       +3.00 px
  body line box       22.00                                   18.85                                       +3.15 px
  page title size     16.00                                   20.00                                       -4.00 px
  table cell size     14.40                                   12.00                                       +2.40 px
  table head size     14.40                                   10.00                                       +4.40 px

DENSITY   reference median vs the dense table in theme-2006.css
  property                  reference       ours            delta
  row height                24.00           22.40           +1.60 px
  cell padding, vertical    2.00            2.00            +0.00 px
  cell padding, horizontal  2.00            6.00            -4.00 px
  cell border width         1.00            1.00            +0.00 px
  cell border colour        #dddddd         #d4cdbb        +11.33 dE
  head fill                 #aaaaaa         #e9e4d6        +22.30 dE
  table edge                2.00            0.00            +2.00 px

LINK / VISITED   reference CSS colour vs the link tokens
  property          reference   ours        delta
  link colour       #0000ff     #336699     +109.62 dE
  visited colour    #000088     #664488      +45.84 dE

SUMMARY   one number per property
  palette      mean dE of the top 8 colours: 18.39
  type ramp    largest size delta: 4.4 px
  density      row-height delta: 1.6 px
  link         link 109.62 dE, visited 45.84 dE
```

What the numbers say, including where they contradict the memory:

- **Type is the widest gap, and it is ours, not the archive's.** The reference
  body is 16px Arial with a 22px line box; ours is 13px Verdana at 18.85px. We
  are three pixels *denser* than Thottbot and a whole family away — the house
  scale is a decision this project made, not a thing the archive shows. The
  table text is closer (14.4 against 12), and the table head is the outlier at
  four and a half pixels: the reference never shrank its headings, it only
  upper-cased them.
- **Row density is nearly right; the difference is sideways.** Row height 24.0
  against 22.4, the same 1px cell border, the same 2px vertical padding — and
  6px horizontal padding against the reference's 2px. A row of ours is the same
  height and a third wider per cell; the skin is roomier across, not taller.
- **The cream is our invention.** 74.69% of the archived pixels are `#ffffff`;
  the reference page is white, its panels `#cccccc`, its table heads `#aaaaaa`.
  Our paper `#f4f1e8` and band `#e9e4d6` are warmer than anything the archive
  paints: the pastiche's palette is a rendering of the era, not a sample of it.
- **Links are the one place accessibility wins outright.** The reference links
  are `#0000ff` and its visited links `#000088` — saturated, identical in
  lightness, no contrast concession. Ours are `#336699` and `#664488`, 109.62
  and 45.84 dE away, because 3.6 requires AA on cream. The distance is the
  accessibility work, priced.
- **The bevel was real.** `table.report` in the archived sheets paints a 2px
  grey/white bevel on every table edge; ours paints none. The `cosplay`
  direction in `lab/design/README.md` was not exaggerating that detail, it was
  restoring it — which is why that direction has to be rejected on restraint,
  not on accuracy.

The six-field table, the archived stylesheets read for the visited colour, and
what the archivist could not recover (52 of the Thunderfury page's 61 images are
404 in the archive) are in `lab/design/reference/PROVENANCE.md`.

## 4. The component contract

Eleven candidate components; one is cut, ten are specified. A component is in
this document because a shipped or planned surface uses it, and it says which.

**Cut: tabs.** A tab strip needs JavaScript and a roving tabindex to be correct,
it hides every panel but one from a no-JS render, and it hides all of them from
search and from a printer. The only place it was proposed — switching result
kinds in richer search — is served by a row of links with `?kind=` on them, which
is the `nav` component, works without script, and is addressable. It is deleted
rather than specified: a component with no surface using it is deleted.

**Shipped: `nav` and `dialog`.** Both were the implementation card's scope and
both landed with the Bootstrap pin (`t_a1f970aa`): the nav in the shell
(`render/html.py`), the dialog as the platform's own modal on `/chat`. The gate
still prints the count of rows carrying no card, so the next debt is visible
rather than inferred; it is zero.

| component | surfaces | evidence | status |
|---|---|---|---|
| card | `/item/{id}`, `/about`, `/thanks`, `/ask` | `class="comments"` | shipped |
| dense table | `/search`, `/item/{id}`, `/quest/{id}`, `/npc/{id}`, `/plan/leveling`, `/plan/turnins`, `/plan/guide/{slug}`, `/plan`, `/flips`, `/professions`, `/flip-scan`, `/vendor-watch`, `/timeline` | `table.results` | shipped |
| tooltip / hover card | `/item/{id}`, `/search`, `/quest/{id}` | `wow-tooltip__name` | shipped |
| form control | every surface: one shell omnibar submits to `/go`; `/` centers it in the header; `/chat` retains its conversation composer | `form.search` | shipped |
| nav | every surface (the shell) | `nav.site__nav` | shipped |
| dialog | `/chat` (confirm the clear) | `dialog.chat__clear-dialog` | shipped |
| empty state | `/chat`, `/timeline`, `/search`, `/flip-scan` | `chat__empty` | shipped |
| error state | `/item/{id}`, `/plan`, `/character/{slug}`, any path | `_notice` | shipped |
| refusal / unknown block | `/ask`, `/plan`, `/upload`, `/plan/guide/{slug}` | `data-refusal` | shipped |
| roadmap list | `/roadmap` | `.roadmap__items` | shipped |

### card

*Markup:* `<section class="comments">` with a `.comments__banner` carrying a
`.comments__name`, a `.comments__note` and a right-aligned `.comments__count`,
then a list of `.comment` rows. Any raised block is this shape: banner, body,
hairline between rows.
*Bootstrap:* `card` (or `border` + `bg-body-tertiary` when the banner is ours).
*Inherits:* nothing that needs JS. The banner is a heading by association
(`aria-labelledby` already points at `.comments__name`).
*Tokens:* `--nt-panel`, `--nt-band`, `--nt-rule`, `--nt-hair`, `--nt-gold`,
`--nt-ink-muted`, `--nt-radius` (0), `--nt-space-*`.
*Surfaces:* `/item/{id}`, `/about`, `/thanks`, `/ask`.

### dense table

*Markup:* `<div class="table-scroll"><table class="results">` with `thead` →
`th` (uppercase, 10px, `--nt-band`) and `tbody` → `td`, wrapped so a wide table
scrolls inside its own box instead of the page. Zebra on even rows, hover on the
row under the pointer.
*Bootstrap:* `table`, `table-sm`, `table-striped`, `table-hover`,
`table-bordered`; `.table-responsive` replaces `.table-scroll`.
*Inherits:* `scope` on `th` and a `caption` when the table is not the only thing
in its section — the one a11y behaviour a table must own itself, and it already
does.
*Tokens:* `--nt-type-table`, `--nt-type-th`, `--nt-ink-th`, `--nt-cell`,
`--nt-cell-pad`, `--nt-band`, `--nt-zebra`, `--nt-row-hover`.
*Surfaces:* the thirteen listed above — this is the component with the most
surfaces and the tightest density requirement (2px/6px, not 8px/8px).

### tooltip / hover card

*Markup:* `<div class="wow-tooltip">` as the `/item/{id}/tooltip` document, and
the same markup in a positioned box for the hover behaviour; `.wow-tooltip__name`
carries the quality class. `tooltip.css` owns the inside and is deliberately not
2006 — it imitates the game's own card.
*Bootstrap:* none inside; the box uses `popover` for positioning, `--bs-*` for
nothing else.
*Inherits:* `role="tooltip"` + `aria-describedby` from the link that opens it,
Escape to dismiss, and it must be reachable by keyboard focus as well as hover
(`tooltip.js` already opens on focus).
*Tokens:* `--nt-border`, `--nt-radius`, `--nt-ink`, the `--nt-q-*` quality
colours.
*Surfaces:* `/item/{id}`, `/search`, `/quest/{id}`.

### form control

*Markup:* `<form class="search" role="search" method="get">` with a `<label
class="field-label" for>` per field, an input or textarea, and a submit button.
One form per intent slot; a form that carries a previous question carries it in
hidden fields, so the question is not retyped.
*Bootstrap:* `form-control`, `form-label`, `btn` — with the button's own
variables flattened rather than its classes restyled (3.5 names every one).
*Inherits:* label association, the visible focus ring, `aria-live` announcement
for the answer the form produces.
*Tokens:* `--nt-fill`, `--nt-control-border`, `--nt-focus`, `--nt-type-base`,
`--nt-radius` (0).
*Surfaces:* `/search`, `/ask`, `/chat`, `/upload`.

### nav

*Markup:* `<nav aria-label="site">` inside `header.site`, holding the two doors
(`/ask`, `/search`) and nothing else; a skip link to `#main` as its first child.
Two links is the whole site's structure, and it is the fix for 2.1's measured
gap.
*Bootstrap:* `nav-link`, plus `visually-hidden-focusable` on the skip link. Not
`navbar`: its only added value is the collapse machinery, which is JavaScript and
a hamburger button, and a two-link nav needs neither.
*Inherits:* the landmark, the tab order, the focus ring. No JS, no hamburger, no
menu to trap.
*Tokens:* `--nt-ink`, `--nt-link`, `--nt-focus`, `--nt-type-small`,
`--nt-shell`.
*Surfaces:* the shell of all 23 — which is why it is first in the implementation
card's order, not last.
*Shipped:* `render/html.py`'s shell emits `nav.site__nav` with the skip link,
`/ask` and `/search`; `tokens.css` themes it through the link's own variables
(`--bs-nav-link-padding-x`, `--bs-nav-link-padding-y`, `--bs-nav-link-color`,
`--bs-nav-link-hover-color`, plus a font size), so no selector competes with a
Bootstrap one. The nav sits in `header.site`, before `main`, so it is in the tab
order before the content.

### dialog

*Markup:* native `<dialog>` with a heading, one sentence and two buttons
(confirm, cancel). Opened by `showModal()`, closed by Escape or the cancel
button, focus trapped by the platform and returned to the trigger on close.
*Bootstrap:* none — 5.3.3 has no dialog component and its modal needs its own
JS bundle. A native dialog inherits `::backdrop`, focus containment and Escape
for free, which is the native-first rule in `lab/chat/FRAMEWORK.md`.
*Inherits:* everything the platform gives: focus trap, Escape, inert background,
`aria-modal` via `showModal`.
*Tokens:* `--nt-panel`, `--nt-rule`, `--nt-radius` (0), `--nt-focus`.
*Surfaces:* `/chat`, for the clear-history control that is already a JS-only
affordance (the button renders `hidden`). No other surface needs a modal, and a
surface that wants one must justify not being a page.
*Shipped:* `render/html.py` emits `dialog.chat__clear-dialog` inside the chat
column, with a `method="dialog"` form; `chat.js` calls `showModal()` on the
existing clear button and reads `returnValue` on close, which is the whole
script. No Bootstrap modal file is vendored and none is loaded — the
native-first check is recorded in `vendor/README.md`.

### empty state

*Markup:* a paragraph with a modifier class (`p.chat__empty`,
`p.timeline__empty`, `p.notice` with a `--link`), stating what is empty and what
would fill it.
*Bootstrap:* `text-body-secondary` plus the paragraph.
*Inherits:* nothing; the copy is the component.
*Tokens:* `--nt-ink-muted`, `--nt-type-base`.
*Surfaces:* `/chat`, `/timeline`, `/search`, `/flip-scan`.

### error state

*Markup:* the `not-found` and `unavailable` documents, and a `notice` block above
a section whose source could not be read. The wording distinguishes "could not be
read" from "has no row", because those are different facts about the world.
*Bootstrap:* `alert alert-warning` semantics without its palette.
*Inherits:* `role="alert"` only when the error replaces a same-page result;
otherwise the page heading carries it.
*Tokens:* `--nt-bad`, `--nt-panel`, `--nt-rule`, `--nt-gold`.
*Surfaces:* `/item/{id}`, `/plan`, `/character/{slug}`, `/search`.

### refusal / unknown block

*Markup:* `<div class="refusal" data-refusal="{code}">` wrapping a `p.notice`,
plus — always — the next step: a form that completes the missing slot, or a table
of links to what the site can draw. `data-refusal` carries the engine's code so
the gate can assert the offered actions per code.
*Bootstrap:* none; it is a notice plus a table, both of which are already
specified above.
*Inherits:* the `role="status"` region on `/ask`, so the refusal is announced
once.
*Tokens:* `--nt-panel`, `--nt-gold`, `--nt-bad`, `--nt-rule`.
*Surfaces:* `/ask`, `/plan`, `/upload`, `/plan/guide/{slug}`.

### roadmap list

*Markup:* one `<section class="roadmap__theme" data-roadmap-theme="{key}">` per
theme in the doc's order, each an `<h2 class="roadmap__title">`, the theme's
outcome as `p.roadmap__outcome`, then `<ul class="roadmap__items">`. An item is
`<li class="roadmap__item" data-roadmap-state="{state}">` carrying the matrix's
words in `span.roadmap__capability`, the state as a word in
`span.roadmap__state`, and — only when shipped — its route as
`a.roadmap__route`. Not doing is a separate `section.roadmap__not-doing` with a
`dl.roadmap__reasons`.
*Bootstrap:* none; it is a definition list, not a table, because a roadmap item
is a term and a state rather than a row of comparable cells.
*Inherits:* the `h2` level from the page's own heading, and nothing that needs
JavaScript: the whole page is in the static HTML.
*Tokens:* `--nt-hair`, `--nt-panel`, `--nt-gold`, `--nt-ink-muted`; no new
tokens.
*Surfaces:* `/roadmap`.

## 5. The growth set

The four surfaces the owner added to 1.0. Each names the data that would answer
it — a table that exists, or `no source` and the capture that would have to
happen first. **Anything with `no source` is a capture question, not a UI
question**, and no card should render a page for it before the capture lands.

Rows are quoted from `wow_forever.db` at `2891f26` (row counts measured by
`select count(*)`), except the NPC maps spawn counts, which come from the pinned
Forever dump named in that row.

| surface | data source | capability row it adds | components it reuses |
|---|---|---|---|
| **item sets** | `db2_item_sets` — 545 rows: `set_id`, `name`, `required_skill`, `required_skill_rank`, `item_ids_json`; `db2_item_set_spells` — 1,505 rows: `set_id`, `threshold`, `spell_id`, `spell_name`. Piece names join `items` on the ids in `item_ids_json` (verified: set 1 "The Gladiator" carries six ids, set 41 "Dal'Rend's Arms" two) | `an item set — its pieces and what wearing 2/4/6 unlocks`, schema `set-page`, route `/set/{id}` | card, dense table, nav. The threshold rows are a dense table; the pieces are a table of item links with quality colours |
| **spells** | `db2_spells` — 32,511 rows: `spell_id`, `name`, `subtext`, `description`, `duration_ms`, `cooldown_ms`, `base_level`, `max_level`, `category_name`, `dispel`, `mechanic`; `db2_spell_effects` — 43,551 rows joining items through `effect_item_id` | `a spell — what it does, its ranks, what grants it`, schema `spell-page`, route `/spell/{id}` | tooltip/hover card (the spell card is the item card's shape), dense table (effects), nav. No new component |
| **NPC maps** | `npcs` carries `zone` and nothing spatial (10,118 rows, 9 columns); `db2_maps` has 78 map records and `db2_areas` 9 columns, neither with coordinates; `db2_creatures` carries classification and type, not a spawn point. A position lives in the pinned Forever world dump `TDB_full_world_forever_2026_10_14.sql` (sha256 `3357f624…76d341`), the build-time cache outside git that tier 2 of `docs/data-precedence.md` already names for spawn positions: its `creature` table carries `map`, `position_x`, `position_y`, `position_z`, `orientation`, measured 2026-12-05 at 79,422 spawn rows over 7,950 creature ids and 39 maps | `where this NPC stands, on the map`, schema `npc-map-page`, route `/npc/{id}/map` — shipped (`t_0396ed2d`): the survey chart and the pin overlay are drawn by `wow-site/map_render.py` from this row's own dump and tables; the addon half of the frame (`t_1a2c6248`, pins through the client map API) is not built | card, nav; the map frame is the only new thing: a chart drawn from data the tree holds, plus a marker overlay |
| **richer search** | the three contentless FTS tables already served (`items_fts`, `quests_fts`, `npcs_fts` in `wow_read.db`), plus one new FTS build for `db2_spells` (the same `content=''` + `rowid` join pattern, so the existing rule carries over), plus `db2_item_sets.name` | `search everything the database knows — items, quests, NPCs, spells, sets — and filter by kind`, schema `search-results` extended with a `kind` slot (no new schema; the same document, a narrower result set) | form control, dense table, nav (the `?kind=` links), empty state |

Two consequences worth stating plainly, because they are the difference between a
backlog and a plan:

- **NPC maps need no capture, only a frame.** The spawn table is already held: the
  pinned Forever dump's `creature` table answers `id`, `map` and the position
  (79,422 rows, placing 72.4% of the 10,118 NPCs), and `UiMapAssignment.csv` from
  the client tables carries the world-to-pixel transform for the overworld and the
  three battlegrounds. What is missing is the map image: no redistributable WoW map
  art exists, so the site frame is a survey chart drawn from the spawn rows
  themselves, labelled as our reading of the data. The site half is built
  (`t_0396ed2d`): the chart is a shaded pixel per spawn point on the zone's own
  rectangle, and the pins are the same rows over it. `/npc/{id}`
  says which zone the NPC is in, and an NPC with no recorded spawn is its own third
  state — never a zone-centroid dot, the exact thing section 2.4 calls an unknown
  state rendered as if it were an answer.
- **Richer search needs no capture at all**, only an index build for spells. It
  is the cheapest of the four and the one that changes the most pages, because
  every result row already exists as a link.

## 6. The era/modern seam

The line, stated once: **structure and chrome stay era; interaction and
accessibility go modern.** A 2006 page can be restored rather than imitated, but
only if the two halves are named. Chrome means what a visitor recognises — the
cream paper, the Verdana 13px set, `#369` links, the 1px rules, the dense
`2px 6px` table, the gold banner label, the comment block's banner-and-hairline
shape, the voice. Interaction means what a body expects in 2026 — a focus ring it
can see, a dark scheme when the OS asks for one, a target a thumb can hit,
numerals that line up, and no motion when the reader asked for none. Skinning one
onto the other by selector is the failure this section exists to prevent; the
difference belongs in a layer, and the layer is variables first.

The layer is shipped as `wow-site/static/tokens-modern.css`, linked last
(after `tooltip.css`); the lab copy it was drafted in is `lab/design/tokens-modern.css`.
It does exactly five things:

| the layer adds | mechanism | why it cannot live in the era sheets |
|---|---|---|
| radius and a hairline | `--nt-radius` 4px feeding `--bs-border-radius-sm` 3px, `--bs-border-radius` and `--bs-border-radius-lg` 6px, the xl/xxl steps at 6px; `--bs-border-width` 1px; `--bs-border-color-translucent` the era's `--nt-hair` in both schemes | the era sheet cannot round a Bootstrap component without out-specifying it; the variables are 5.3.3's own |
| a focus ring in both schemes | `--nt-focus` remapped inside `prefers-color-scheme: dark`, plus `outline` on `:focus-visible` for the components whose ring 5.3.3 hardcodes as a `box-shadow`, and the higher-specificity compound states (`.btn.active:focus-visible` and friends) so the ring is not out-specified | `outline` and the focus `box-shadow` are properties, not variables; the dark value has no home in a sheet that has no dark block |
| native dark mode | `color-scheme: light dark` and one `@media (prefers-color-scheme: dark)` map that carries the `--nt-` palette **and the skin's own names** — `--paper`, `--ink`, `--muted`, `--link*`, `--rule`, `--hair`, `--cell`, `--band`, `--panel`, the tier colours — so the page goes dark and not just the `--nt` surfaces | the era sheets deliberately carry no scheme block of their own (their header says so), and a toggle would be script the site does not have |
| a 44px target floor | `--nt-hit` on nav links, `button`, `.btn`, `[role="button"]`, `.btn-close` | density is the era look; a target floor is a different axis and must not change type or padding to buy it |
| tabular numerals, and silence under reduced motion | `font-variant-numeric: tabular-nums` on table cells; `transition: none; animation: none` in `prefers-reduced-motion: reduce` | neither property is a Bootstrap variable, and both are absent from the era sheets by omission rather than by decision |

Three rules hold the layer honest, and each is checkable. It carries **no
important flag** — it wins by being last and by variable value, so a rule that
lost is visible instead of buried. It **changes no light-mode colour**: every
value either reproduces the shipped look or lives inside the dark block (the
one variable that differs from the pre-seam sheets, `--bs-border-color-translucent`,
now carries the era's own hair in both schemes). And it
**migrates nothing**: `style.css` and `theme-2006.css` keep every surface they
own today. Most of their literal colour declarations now read `--nt-*`
tokens — 18 in `theme-2006.css` and the timeline shadow in `style.css` — so
the dark block can reach them; 4 tokens with no existing home were added with
their dark readings. The 13 literals the design system keeps outside the
palette (`/about`'s ink, prose, signature and dissolve; the comment avatar
disc and rate box) stay hardcoded, each named in `testing/style_gate.py`'s
`LITERAL_EXEMPTIONS`. The two hardcoded `border-radius: 0` on inputs and
buttons are deleted. `lab/design/literals.py` counts `style.css` 8,
`theme-2006.css` 23, `tooltip.css` 27 (dark by design). Light mode did
not move: `testing/site_gates.py`'s `quality-colours` and `about-page` cases
resolve those tokens, and a 31-declaration Chromium computed-style probe
compares every changed declaration against the shipped sheets.

One record-keeping note: where this document quotes `--nt-radius` as `0` —
the token table in §3.4, the undo inventory, the per-component cards'
`Tokens:` lines — that is the sheet's value before the layer. The layer turns
the knob to the 3/4/6 scale; the sheet itself still sets `0`, and the two are
one setting at different stages.

The evidence is a comparison, not a preference. `lab/design/README.md` carries
three directions of the same item page and the same `/pulse` page —
`restored` (era chrome, modern manners; recommended), `archive-2026` (era banner
and headings over a Bootstrap re-layout of the body), and `cosplay` (the control,
too 2006 on purpose) — each openable from disk with no server and no build step,
each loading only Bootstrap 5.3.3, `tokens.css` and the layer. In Chromium every
keyboard stop computes a 2px ring (`#336699` light, `#9cc8ff` dark) with no
`box-shadow`; the ring clears 3:1 on all five surfaces in both schemes
(5.31–6.00 light, 8.19–10.25 dark, computed by `lab/design/contrast.py` from the
token files rather than typed); nav links, buttons and the close control measure
44px; every table cell computes tabular figures; and all six pages are 390px
wide without overflow. `archive-2026` is the expensive one: re-laying the body
re-wraps all 22 surfaces and re-baselines the six byte-compared goldens, so it is
the direction to refuse with a number rather than an opinion.

Two things this section does not do. It does not migrate a surface — that is a
later card, and its first commit deletes the literals above. And it does not
move `/pulse`: that page is `t_d719d13e`'s, the mockups draw it from the receipt
seam already fixed in `docs/qa/autonomy/WATCHDOG.md` §2 and §5, and the sample
rows are labelled fixture data because they are.
## 7. Player-voice edge cases and torture probes

The era/modern seam is a design decision. What follows are player-voice
readings, edge cases, and torture probes from the power-user QA seat. This is
not a score sheet and it is not a ruling. It is evidence that Cubert and Leela
may or may not weigh in on.

### 7.1 The radius/translucent hairline question

**Does a 3-6px radius and a translucent hairline border read as 2006 era or as
modern to a player of that era?**

**Answer from a 2006 player perspective:** Modern. Not "slightly modern," not
"authentic tweaks." Flat-out modern.

- **2006 WoW had zero-radius everything.** Thottbot, Wowhead's classic UI,
  UI-Editor screenshots from 2006, even the game's own frame XML—square
  corners, hard edges. Zero. A 3px radius is subtle enough that it might pass
  for "a little smoother" to a modern eye, but to a player who navigated
  Thottbot's search with a 13px Verdana type and a 1024×768 monitor, any
  rounding at all reads as "not the thing I learned." It's not about
  precision—it's about muscle memory. Your thumb expects a hard corner to
  click; a rounded edge is a different affordance.

- **The translucent hairline is a modern smoothing technique.** The era's
  `#d9d2bf` was used at full opacity as a hairline between rows and comments.
  A translucent version (`rgba(217, 210, 191, 0.65)`) reads as "I tried to
  make it softer" to a 2006 player, not "I stayed true to the palette." The
  era used hard edges even on thin separators—no drop shadow, no blur, no
  alpha fade. What you call a "refined hairline" they call "modern try-hard."

**Where the sanctioned layer trips the layout gate:**

The modern layer (`tokens-modern.css`) sets:

```css
--nt-radius: 4px;
--bs-border-radius-sm: 3px;
--bs-border-radius: var(--nt-radius);  /* 4px */
--bs-border-radius-lg: 6px;
```

If a component is marked `era=true` (structure/chrome stays era), the layout
gate flags `borderRadius > 0.5px` as `era-radius`. The sanctioned layer
intentionally rounds Bootstrap components, but those components' era-ness
would trip the gate.

The skin layer also sets:

```css
--bs-border-color-translucent: var(--nt-hair);  /* #d9d2bf at full opacity */
```

The modern layer's dark block redefines `--nt-hair`, so the dark reading
follows. But if a component is marked `era=true`, a translucent border
(`rgba(217, 210, 191, 0.65)`) would be flagged as `era-alpha-border`.

**Conclusion (voice only, no ruling):** The modern layer's radius and
translucent hairline are **modern UI techniques** that contradict the
"chrome stays era" rule if the components carrying them are marked as era.
The skin layer can either:

1. **Mark components as era and accept square corners + hard edges** (true
   pastiche, but modern interactions like focus rings and dark mode still go
   modern per the seam), or
2. **Mark components as modern** and accept the 3-6px radius and possible
   translucent borders (no gate flags, but also no 2006 chrome).

The document says "structure and chrome stay era," but the modern layer
intentionally rounds Bootstrap components. That's the seam's edge case—the
"interaction going modern" half is clear, the "chrome staying era" half
collides with the modern layer's radius scale.

---

### 7.2 Player-voice torture probes (real phrasing, real player expectations)

**Probe 1: "The buttons look weird. Are we on the new site?"**

> I clicked around a bit and noticed the buttons have rounded corners. I know
> Wowhead has that rounded look on their new site, but this is supposed to be
> the old-school Thottbot clone. The search input has rounded corners too.
> Is this a new theme, or did I accidentally hit a "modern UI" toggle? I
> keep looking for a "v1.0" or "classic mode" switch and can't find it.

**Probe 2: "The table separators look faint, like they tried to smooth it"**

> I'm looking at the search results table and the row dividers look
> translucent—not solid like they used to be. The old Thottbot had these
> crisp #d9d2bf hairlines between rows, solid and clear. This one looks
> like someone took a 70% opacity eraser to them. Is this intentional, or
> did a bug slip in? It makes the table feel "modernized" which is not what
> I came for.

**Probe 3: "The card corners look too smooth for 2006"**

> I'm looking at the item detail page comments section and the card has
> rounded corners. Thottbot's comment cards were square—zero radius,
> hard corners. This looks like the new WoW interface or something from
> MMO-Champion's modern site. Is there a way to get back to the sharp,
> square edges? I find it distracting when the chrome doesn't match the
> era I'm expecting.

---

### 7.3 Edge cases at the seams

**Boundary level: 0px vs 1px radius on very small controls**

A 1px radius on a 24px-tall button is visually negligible (sub-pixel on most
displays), but the gate's `> 0.5px` threshold catches it. A 2006 player would
not notice the difference, but the gate flags it. Is this a false positive
the gate should ignore?

**Version twins: Bootstrap vs hand-written components**

Bootstrap buttons (`.btn`) inherit the radius from the modern layer. The
hand-written `theme-2006.css` buttons have `border-radius: 0` explicitly
declared. The gate sees the computed `borderRadius` of the rendered element,
not the source. If Bootstrap components are marked `era=true`, they trip the
gate; if the hand-written buttons are marked `era=true`, they pass (0px).

**Fake aggregates: Hover vs focused state borders**

The era used `outline: 2px solid #369` on focus. The modern layer adds the
same ring. But a 2006 player would expect the outline to be the only focus
indicator—no box-shadow glow, no border colour change. If the modern layer
adds a `box-shadow` to the focus state (even `none` to override Bootstrap's
default), is that a modern interaction (allowed) or a chrome change (forbidden)?

**Dark mode paradox: The translucent hairline in dark scheme**

The modern layer redefines `--nt-hair` in dark mode as `#353941`. If a
component is marked `era=true`, and its border uses `var(--nt-hair)` in dark
mode, is the dark-mode `#353941` considered "era" (same name, same purpose)
or "modern" (different value, translucent adaptation)? The gate sees the
computed alpha of the actual colour.

---

### 7.4 What this list is NOT

- **It is NOT a score.** No number is being tallied. The gates report; the
  ruling is Cubert's.
- **It is NOT UX guidance.** This file does not dictate what the visitor sees.
  Leela owns the surface.
- **It is NOT a to-do.** These are edge cases, not tasks. Some may be
  non-issues; some may become card requirements.

---

### 7.5 Recommendations for the seam

The power-user QA seat's read on where to draw the line:

1. **Keep component-level era/modern marks accurate.** If a component is
   "chrome stays era" (card, comment block, dense table), mark it `era=true`
   and accept square corners + hard edges. If a component is "interaction
   goes modern" (focusable elements, modal dialogs), mark it `era=false`
   and let the radius scale and focus ring logic apply.

2. **Do not mark Bootstrap components as era if the modern layer rounds them.**
   The modern layer's radius scale (`3px/4px/6px`) is modern UI practice,
   not 2006 chrome. Let Bootstrap components inherit modern status.

3. **The focus ring is interaction, not chrome.** It goes modern on every
   element regardless of the component's era mark. The gate should not flag
   the focus ring's box-shadow (if any) because focus is interaction, not
   chrome.

4. **Translucent borders on era-marked components are a gate defect, not a
   skin defect.** If the modern layer wants to use `rgba(--nt-hair, 0.65)`
   on an era-marked component, that's the skin layer's call, not the gate's.
   The gate should either (a) be updated to ignore alpha on `--nt-hair`
   specifically, or (b) the skin layer should avoid translucent borders on
   era-marked components.

---

**End of player-voice section.**
