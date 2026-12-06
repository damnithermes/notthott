# Notthott — wow-site

A searchable World of Warcraft: Forever database drawn as a site, with no model
in the loop. This module is the site itself: stdlib HTTP, SQLite FTS5, no
install step.

## Run it

```bash
cd /home/ian/notthott
python3 wow-site/server.py --port 8765
```

Then open <http://127.0.0.1:8765/search?q=thunderfury> or
<http://127.0.0.1:8765/item/19019>.

The two databases default to
`wow-sync/databases/recipes/wow-forever-db/` under `NOTTHOTT_HOME` (or the
repository root). Override with `--read-db` and `--db`.

## What a visitor gets

- **Search** — one form, one results list over items, quests and NPCs. Item
  rows link to item pages and carry hover tooltips.
- **Item page** — the item card (quality, slot, damage, stats, effects, sell
  price, and the client's own icon) plus every recorded source: who drops it,
  who sells it, the quest that rewards it, objects and containers it comes from,
  and the profession that crafts it. Beside the knowledge base the page carries
  what the install itself answers — quality, item level, vendor prices and the
  icon file id, with the build named — or says why it cannot: an id the client's
  table has no row for is labelled unknown and none of its numbers appear, and
  an unreadable table is named as unreadable, never as absence. An id the client
  records no icon for draws a named placeholder instead of art.
- **Tooltip** — `/item/<id>/tooltip` returns the card as an HTML fragment; the
  page's JavaScript fetches it on hover or focus. Same renderer as the page.
- **Addon install** — `/addon` says how to install the addon, in the addon's own
  steps: close the game, copy the `HermesAddon` folder into
  `World of Warcraft/_forever_/Interface/AddOns/HermesAddon`, enable it at
  character select, run `/notthott`, then upload the SavedVariables file. It
  also names the two ways the install goes wrong and where the archive comes
  from. Asking "how do I install the addon" reaches it instead of the menu,
  because this is support for our tool and not a fact about the game.
- **About** — `/about` says who runs this and why. The words live in one TOML
  file a human edits; the portrait is the armory's own render, fetched from the
  snapshot's URL, cropped to the model and cached on the host that syncs it
  (never committed). The line under it repeats the cache's own fetch stamp, so
  the page states the render's age instead of a cadence nothing keeps. Asking
  who runs the site reaches it instead of the menu.
- **Dump upload** — `/upload` takes the `HermesAddon.lua` a player's addon
  wrote, reads it in memory and lists every character in it: level, race and
  class, realm, completed quests, capture time. Nothing is stored and no file is
  written; the reader has no `eval` and no interpreter. `DUMP-UPLOAD.md` is the
  contract — caps, refusal codes, and what the gate holds it to.
- **Leveling plan** — `/plan/leveling?level=48` prices the forward route from a
  level alone: the released guide chain with its XP cost, read from
  `wow-leveling`'s `gps/forge_plan.py` over a subprocess. Add
  `&character=<slug>` and `gps/next_open_quests.py` lists the quests that
  character has not completed, per guide, tagged startable or not. Without a
  quest log the open-quest half is a named `quest_state_required` refusal, never
  another character's completed set: the armory has no quest log, and only an
  addon dump import writes one.
- **Turn-in locations** — `/plan/turnins?ids=3371,4726` resolves where each
  quest is accepted and where it is actually handed in, from end-NPC spawns.
  The hand-in zone can differ from the quest's own zone, which is the whole
  point: the quest's `zone` is where it is granted.
- **Drafted guide** — `/plan/guide/<slug>` serves the guide
  `char_guide.py --char <slug>` drafted as a batch job: `evidence.json` and each
  `.guide` body from `wow-leveling/out/<slug>/`, read-only and bounded. No
  request runs the drafter or writes a folder. No draft yet is a named refusal
  that says which host dependency is missing — `node_missing`,
  `polestar_missing` — or `guide_not_drafted` when the host could draft and the
  job simply has not run.
- **Character page** — `/character/<slug>` reads one `wow-character/<slug>/`
  state folder through `wow-character/STATE-CONTRACT.md`: professions and skills
  with their tier, reputations when a producer persisted them, and the quest log
  with the source that wrote it (`dump` or `armory`). It names the capture time
  from the armory's `lastUpdated` and the import time from `.lastsynced`
  separately, and says the state is cached. An armory-only folder says the
  armory has no quest log instead of printing zero.
- **Purse plan** — `/plan?character=…&race=…&professions=…` asks the auction
  engine what to craft with the purse. The page lists the crafts, the spend,
  the revenue, the profit and each line's share of the book, plus the snapshot's
  age and the "one market, one book" caveat. A refusal (a stale snapshot, an
  unknown profession, a character the market never cached) is a page naming the
  engine's own code. `report=1` on the same route renders the report document
  instead: verdict, headline numbers and the report's `as_of`.
- **Per-craft margins** — `/flips` takes the same visitor fields and lists what
  each scoped recipe is worth per craft: reagent cost, the cheapest and median
  listing, the net at each after the cut, the crafts the purse allows, the
  crafts the reagent book can fill, and the units the output book holds. The
  three caps are printed side by side because they are not the same number.
- **Flip scan** — `/flip-scan` ranks listings that sit far under their median,
  and prints the floor it applied (five listings, 60% of the median, 1g net)
  beside the matches. No visitor fields: it reads one house's book.
- **Vendor watch** — `/vendor-watch` compares vendor prices to the same book and
  shows each flip with its vendor NPC, the vendor price, both listing prices and
  the net after the cut. The vendor source and its age are on the page, and an
  undated price file is a refusal, not a guess.

The site dispatches the engines; it does not price anything itself. Every
number on `/plan`, `/flips`, `/flip-scan` and `/vendor-watch` is the engine's,
drawn as it printed it.

What a visitor does *not* get yet is written down too: `CAPABILITIES.md` lists
every capability the modules can already answer and marks the ones with no route
as `not-yet` beside the card that will build them.

## Gate

```bash
python3 testing/site_gates.py --self-test   # every planted defect must fail
python3 testing/site_gates.py               # search, view, item, character, upload, leveling
python3 testing/site_gates.py --live        # optional: search the live read model

python3 testing/capability_gate.py --self-test  # 9 planted defects must fail
python3 testing/capability_gate.py              # manifest → schema id + route

python3 testing/no_model_gate.py --self-test    # every planted defect must fail
python3 testing/no_model_gate.py                # no model, no outbound network
```

The golden pages are `testing/fixtures/chat-read-model/golden/item-868.html`,
`leveling-48-alliance.html` (the leveling page renders the committed
`testing/fixtures/gps-canary` slice, not the operator's character) and
`plan-canary.html` (the auction plan page renders the pinned auction snapshot).
Changing one is a deliberate change: run `--bless <case>`, read the printed
diff, then put that diff in the PR body. The command refuses a changed line the
case has not declared, and it refuses to write until `--confirm-diff` names the
diff a person read.
