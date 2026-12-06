# lab/persona — a player, not a prober

The site had 93 gate canaries and 29 route probes before this harness existed, and
neither could see the two defects the owner hit by *using* the site: the search
box stopped suggesting outside `/`, and `/npc` drew no Archive. Both were
invisible because those checks ask "does the route answer", never "can a player
get the answer out of it".

This harness is the second question. Three personas with different vocabularies
play six tasks against the served site, recording every step. Then they check
each claim the site makes against the client build, and report what disagrees —
with both sides quoted.

```
lab/persona/
  personas.json   three players: a fresh 60, a returning 2006 player, an operator
  tasks.json      six goals, each with a done-condition written before the run
  drive.py        the player: walks the task's ladder, records the hunt
  check.py        the adjudicator: five findings, each carried by a source
  README.md       this file: the rule, the scoreboard, and the blind spots
docs/qa/persona/  session records and the run summary
  (the report itself is a dated record: docs/qa/2026-12-06-persona-run.md)
```

## The rule that keeps this from being a closed loop

**The harness may not use its own knowledge of the game as a source.**

A persona that "just knows" Thunderfury drops in Molten Core proves nothing about
the site. A persona that reads the site's claim and then checks it against the
client build proves everything about it — which item the page drew, what the
build says that item is, and whether the page's sentence agrees.

Practically:

- every check names `source: {kind: client_items, id: N, path: items.0.item_level}`
  and the harness runs `wow-sync/router/scripts/client_items.py --document --id N`
  — the same reader the site calls — then reads that JSON path;
- a contradiction quotes the page's own words *and* the build's value, so a
  reviewer can disagree with either;
- a task's ladder names routes, never answers. If the harness knew the answer it
  would not have to hunt, and the hunt is the evidence.

## The five findings (a closed set)

| finding | evidence | why it is not an opinion |
|---|---|---|
| `answer-contradicts-source` | the page says X, the client document says Y for the same item | the source is outside both the site and this harness |
| `left-the-site` | a hunt step with `kind: outside` while the site answered the route | the recorded path shows where the player went |
| `dead-end` | an entity link that answers ≥400, or a search box whose suggestion reader the page did not load | the target is fetched, not judged |
| `took-too-many-steps` | the task declared N site steps, the hunt recorded M > N | both numbers are in the record |
| `wrong-genre` | a done-condition written before the session did not match the pages read | the condition is fixed before the player moves |

Two notes on the boundaries, because they are where a gate starts lying:

- **A documented refusal is not a dead end.** The site answers `409` with
  `data-refusal="settings_incomplete"` on purpose; `testing/live_read.py` already
  reads that as an answer. Only a status with no `data-refusal` counts.
- **`dead-end` has an affordance half.** "A link or autocomplete row that goes
  nowhere" includes a page that draws the search box and does not load
  `/static/suggest.js`: the affordance is there, the reader is not, and typing
  produces nothing. It is reported as `dead-end: suggest-reader-absent:<path>`.
  The card's five names are the vocabulary; inventing a sixth for this would be a
  rule change, so the sub-kind is documented here instead.

## Running it

```bash
# the gate: planted defects refused by name, a clean task passes
python3 lab/persona/check.py --self-test

# the basis of every answer the gate gives
python3 lab/persona/check.py --check-bindings
python3 lab/persona/check.py --header

# play one task against the served site and write the record
python3 lab/persona/drive.py --task returning-thunderfury --out /tmp/t1.json

# judge a record without re-fetching (offline, deterministic)
python3 lab/persona/check.py --record /tmp/t1.json
python3 lab/persona/check.py --replay /tmp/t1.json

# re-drive the recorded path against the site (the second run)
python3 lab/persona/drive.py --replay /tmp/t1.json --base http://127.0.0.1:8080

# the same ladder as a browser script, for the half a person plays by hand
python3 lab/persona/drive.py --plan returning-thunderfury
```

From a git worktree, point the data root at the checkout that has the client
tables (they are gitignored, so a fresh worktree has none):

```bash
NOTTHOTT_HOME=/home/ian/notthott python3 lab/persona/drive.py --task operator-orb --out /tmp/orb.json
```

Exit codes: `0` rows, `1` the gate refused / the replay drifted, `2` usage, a
named gap, or an unreachable site.

## Two replays, and what each one proves

- `check.py --replay` re-runs the rules over the record's own recorded facts.
  Same record + same rules ⇒ same findings. It is a **rule** regression gate: it
  goes red when a rule changes what it says, not when the site changes.
- `drive.py --replay` re-drives the recorded paths against the base URL. It is a
  **site** regression gate, and it also reports which pages changed since the
  record (`N page(s) changed since the record`).

Neither one claims a script can judge whether a page *feels* like 2006. That is
the owner's leg of the scoreboard, and it is not scriptable — which is exactly
why it is the outside referent.

## The scoreboard

The harness is only as good as the friction it reproduces. The owner reported two
defects from using the site as a player; both are in the run report, and the
personas hit both:

| the owner's friction | the harness's finding |
|---|---|
| `/item /quest /npc` autocomplete dead outside `/` | 7 `dead-end: suggest-reader-absent` across the six tasks' pages |
| commenters missing on `/npc` and `/spell` | `wrong-genre` on `returning-onyxia`: the creature page draws no Archive |

A persona that walks the site and reports nothing is a finding about the
**persona**, not about the site. When the owner's notes and the harness disagree,
the harness is the thing that is too gentle.

## Known blind spots

- **`lab/` is invisible to the proof gate.** `testing/process_watchdog.py` matches
  `testing/*.py` and `wow-*/router/scripts/*.py` only, so a pull request that
  touches only `lab/` must carry a `Skill-use: not-applicable` line, and its gates
  are quoted in the handoff rather than run by CI. If this instrument is promoted
  to a CI step, it moves to `testing/` with repo-relative input paths.
- **The client oracle is the item table.** `client_items.sqlite3` carries items,
  icons, models and the two UIMap tables. A page claim about drop rates, spawns or
  quest text has no oracle there; those stay unverified rather than checked
  against memory.
- **A page set that only the browser can see is inferred from markup.** The
  suggestion-reader rule reads `form.search` and `/static/suggest.js` in the
  recorded body. The run report also contains the browser evidence that the
  inference is right (typing on `/item/19019` produced no list node).
- **One persona's done-condition is one player's expectation.** That is the
  point, but it is also why the done-condition is written before the run and
  quoted in the finding.

## Adding a task

1. Write the goal as the persona would say it, and the done-condition as
   patterns a page actually prints — not adjectives.
2. Write the ladder as routes the player clicks, and set `answer_path` to the
   number of site steps the answer was reachable in.
3. Add `checks` only where a claim can be checked against the build; an
   unverifiable claim is left alone, never guessed.
