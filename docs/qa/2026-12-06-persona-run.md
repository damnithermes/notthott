# Persona run — 6 tasks, 3 personas, 5 December 2026

What ran: the six tasks in `lab/persona/tasks.json`, played by the three personas
in `lab/persona/personas.json` against the served site on `http://127.0.0.1:8080`
(deploy `.served-commit` = `7ca41e6`), with every claim checked against the client
build `1.60.1.71139`.

Why it matters: the site's own gates ask whether a route answers. This run asks
whether a player can get the answer out of it, and the answer was "not always".

Result: **10 findings over 6 tasks** — 7 `dead-end`, 2 `wrong-genre`, and 1
`answer-contradicts-source` that the site and the client build disagree about.

| task | persona | site steps | answer path | link probes | findings |
|---|---|---|---|---|---|
| `returning-thunderfury` | returning-2006 | 4 | 4 | 3 | `answer-contradicts-source`, `dead-end` |
| `returning-onyxia` | returning-2006 | 3 | 3 | 25 | `dead-end`, `wrong-genre` |
| `fresh-next-hour` | fresh-60 | 3 | 3 | 0 | clean |
| `fresh-attuned` | fresh-60 | 3 | 3 | 5 | `dead-end`, `wrong-genre` |
| `operator-orb` | operator | 3 | 3 | 1 | `dead-end` |
| `operator-professions` | operator | 3 | 3 | 0 | `dead-end` |

## The recorded session, end to end

`docs/qa/persona/2026-12-06-returning-2006-returning-thunderfury.json` is the full
record: every step, the page body, the links found, the probes, and the findings.

The returning 2006 player's task: *"where does thunderfury actually drop, and what
do I have to be doing to get it?"* — done when the item page names the quest, the
quest page names the NPC, the Archive is underneath, and the client build confirms
the page drew the item the player meant.

| # | action | path | status |
|---|---|---|---|
| 1 | landing | `/` | 200 |
| 2 | type | `/suggest?q=thunderfury` | 200 (3 rows: spell, item, quest) |
| 3 | click | `/item/19019` | 200 |
| 4 | follow | `/quest/7787` | 200 |

Three entity links were probed from those pages; all answered 200.

The same path played in a real browser (the half a script cannot claim):

| step | what Chromium showed |
|---|---|
| `/`, typed `thunderfury` | the list opened: **SPELL** Thunderfury · **ITEM** Thunderfury, Blessed Blade of the Windseeker · **QUEST** Rise, Thunderfury! |
| clicked the ITEM row | landed on `/item/19019`, card says *Item Level 80 · Requires Level 60* |
| typed `onyxia` in the box on `/item/19019` | **no list node at all** — the page loads `tooltip.js` only |

![the front page suggests](persona/assets/01-front-page-suggest-works.png)
![the item page does not](persona/assets/02-item-page-suggest-dead.png)

## The three findings, with both sides

### 1. `answer-contradicts-source` — the page's own sentence disagrees with the build it credits

On `/item/19019`, under the provenance line *"Game client · game client build
1.60.1.71139"*, the page prints:

> Showing 1 of the 1 items with this model the knowledge base holds; **the client names 3.**

The client's own reader, asked for the same item, prints:

```json
{"models": [{"id": 19019, "resolved": true, "display_id": 30606,
             "items": [19019, 171470, 230224, 289294], "total": 4}]}
```

Run:

```bash
python3 -S wow-sync/router/scripts/client_items.py --document --id 19019
```

The client names **4** items with that model, this one included. The page subtracts
the item itself from the client's total (4 − 1 = 3) but not from the knowledge
base's count (1 of 1), and then attributes the subtracted number to the client.
A player reading "1 of 1 … the client names 3" cannot tell how many items share
the model, and the number under the client's name is not the client's number.

![the sentence and its attribution](persona/assets/03-same-model-block.png)

The same block, one row above, shows a second face of the same ambiguity: the row
is named `Thunderfury, Blessed Blade of the Windseeker` and says **Item level 45**
while the card at the top of the page says **Item Level 80**. Both are faithful to
their own client rows (`19019` is 80; `289294` is a scaled duplicate at 45), so the
defect is the sentence's arithmetic and its attribution, not the numbers.

The control check on the same page — the card's `Item Level 80` against
`items.0.item_level` — stayed silent, which is what a rule that can say "clean"
looks like.

### 2. `dead-end` — the search box is drawn on every page and the reader loads on one

The owner found this by using the site; the harness found it seven times. Every
page draws `<form class="search">` with `aria-autocomplete="list"` and a
`#suggest-list` node; `/static/suggest.js` is included on `/` and `/search` and
nowhere else. Typing produces nothing, on every entity page:

| page | search form | `suggest.js` | typed, list appears |
|---|---|---|---|
| `/` | yes | yes | yes |
| `/item/19019` | yes | **no** | **no** |
| `/quest/7787` | yes | **no** | not tested in browser |
| `/npc/10184` | yes | **no** | not tested in browser |
| `/ask?q=…` | yes | **no** | not tested in browser |
| `/professions` | yes | **no** | not tested in browser |

Seven `dead-end: suggest-reader-absent` findings across the six tasks. `#187` is an
open pull request titled *"the search box suggests on every page, not just the
front page"*; it is not merged, and the deploy still does not carry it.

### 3. `wrong-genre` — the natural-language door answers a different question

The fresh 60 asks *"am I attuned for Molten Core?"*. `/ask` answers:

> Nothing here reads "am i attuned for molten core" as a question this site answers.

and then lists what it can do. The site **can** answer it: `/search?q=attunement`
returns `Attunement to the Core` as a quest (level 60, Molten Core) and as a spell.
So the door the player was told to use ("Ask a question in plain words") neither
answers nor says it holds no attunement data — it answers a different question.

The done-condition was written before the run: *"the ask door either names the
attunement step or says plainly that attunement is not recorded."*

### 4. `wrong-genre` — the creature page draws no Archive

The returning 2006 player expects a Thottbot-shaped page: tooltip, source line,
comments underneath. `/npc/10184` (Onyxia) draws none:

| page | Archive drawn |
|---|---|
| `/item/19019` | yes |
| `/item/12811` | yes |
| `/quest/7787` | yes |
| `/npc/10184` | **no** |
| `/npc/3239` | yes |
| `/spell/21992` | yes |
| `/set/519` | yes |

`comments.block()` returns `None` when no template is eligible for the page's own
facts or no roster member's voice matches one, and the page then draws nothing at
all — so the player cannot tell "no comments yet" from "this page has no Archive".
On the game's most-commented creature that is the worst possible page to show it.

## The scoreboard: the owner's friction against the harness's

| the owner's report (from using the site as a player) | the harness |
|---|---|
| `/item /quest /npc` autocomplete dead outside `/` | reproduced: 7 `dead-end: suggest-reader-absent` |
| commenters missing on `/npc` and `/spell` | half reproduced: `wrong-genre` on `/npc/10184`; `/spell/21992` now draws an Archive |

2 of 2 owner frictions are in the harness's output. That is the bar: a persona
that walks the site and reports nothing is too gentle, and that is a finding about
the harness, not the site.

## What the harness found nothing wrong with (and checked)

Silence is only worth something if it is measured. The same build was compared
field by field against the knowledge base the site reads:

| comparison | rows | disagreements |
|---|---|---|
| item `quality` | 19,377 | 0 |
| item `item_level` | 19,377 | 0 |
| item `sell_price` | 19,377 | 0 |
| item `buy_price` | 19,377 | 0 |
| item `inventory_type` | 19,377 | 0 |
| item `name`, whitespace-normalised | 19,377 | 0 (7 KB names carry a trailing or double space) |
| zone name for a shared area id | 54 | 0 |
| entity links probed from the six hunts | 34 | 0 non-200 |

The site's item facts are not drifting from the build. The contradiction above is
in a sentence about a count, not in the data.

## Replaying this

```bash
# offline: the same rules over the same recorded facts must give the same findings
python3 lab/persona/check.py --replay docs/qa/persona/2026-12-06-returning-2006-returning-thunderfury.json

# live: re-drive the recorded path against the site
python3 lab/persona/drive.py --replay docs/qa/persona/2026-12-06-returning-2006-returning-thunderfury.json \
    --base http://127.0.0.1:8080
```

The offline replay was run once and the live re-drive twice during this session;
each reported `3 finding(s) … same set on a second run`, and both live runs
reported `0 page(s) changed since the record`.

`docs/qa/persona/runs.json` is the per-task summary the table above was generated
from. The other five records are not committed: re-create any of them with
`drive.py --task <id> --out /tmp/<id>.json`.

## Blind spots

- No oracle for drop rates, spawn points or quest text: the client tables in this
  tree carry items, icons, models and two UIMap tables only.
- The harness cannot judge whether a page feels like 2006. It does not pretend to.
- `lab/` is invisible to `testing/process_watchdog.py`'s proof gate; see
  `lab/persona/README.md`.
