# Four refusals: what the corpus is right about, and what we own

The intent corpus carries four `failure-state` cases that expect the menu
(`testing/fixtures/chat-intent-corpus/cases.json`). This file records the
decision for each: whether the site holds the data, whether a player really
asks it, and what the smallest honest answer is.

Measured before deciding. Two findings overturn the framing the card started
from:

1. **None of the four reaches the menu today.** All four resolve to
   `ambiguous None candidates=['item', 'quest']`
   (`python3 testing/ask_eval.py`, cases 59, 64, 69, 74). The parser is not
   refusing these lines; it is claiming an item-or-quest entity it does not
   have. A false ambiguity is worse than a menu, because it invites the visitor
   to pick a page that cannot answer them.
2. **Layering exists in Forever.** The case-delete branch does not fire. See
   row 3 for the client-side evidence.

## The table

| case | a player really asks it? | does the data exist? | verdict | owner |
|---|---|---|---|---|
| `state-menu-best-professions` | Yes — E07 is the published title *"Best Professions in WoW Forever - Tier List for Power and Gold"* (mobalytics, 2026-10-29, `quote_scope: title`). G02 (reddit) asks the gold half in a player's own words. | **Half.** 15 professions, 2,349 recipes, and every per-craft row already carries its `profession`. No tier, no power weighting, no recommendation, anywhere. | **Build the gold half, refuse the ranking** | wow-auction (engine), wow-site (row + template) |
| `state-menu-respec-cost` | Yes — F02, forum thread 2436131, captured 2026-12-02: *"I went to respec and it was still 5g? At level 25, I have 1 whole gold on me right now, but I was told the respec cost drops 1 tier weekly? Is that not the case?"* Note this is a **policy** question, not the "how much does a respec cost" the card paraphrased. | **No.** `STATE-CONTRACT.md` carries `specs`/`specsByPoints` and no money field; no table holds a respec price; the client exposes no talent-respec cost getter (only `ConfirmTalentWipe`; `C_ArtifactUI.GetRespecCost` and `C_TradeSkillUI.*Respec` are other systems). | **Documented "we do not answer this"** | none — the menu is the answer |
| `state-menu-layers` | Yes — G01, forum thread 2431144, 2026-11-27: *"Can I get a different layer or whatever we're calling them this time? … There are about 150 alliance players and another 30 to 40 Horde players in the zone killing these mobs."* | **The mechanic exists; the data does not.** The Forever client (1.60.1, build 70862) fires `ShardTransfer`, `ShardTransferImminent` and `ShardTransferCancelled` and exposes `UnitInPartyShard`. No API exposes layer membership, layer count, or a way to request one, and no dataset here carries a layer. | **Keep the case. Documented "we do not answer this"** | none — the menu is the answer |
| `state-menu-addon-install` | **Invented** — no `source`, no quote, so it is not observed demand. It is a support question about our own tool, which makes it the one row we are obliged to answer rather than refuse. | **Yes.** `wow-character/router/hermes-addon/README.md` has the whole install: close the game, copy `HermesAddon` into `World of Warcraft/_forever_/Interface/AddOns/HermesAddon`, enable it at character select, `/notthott`, then the SavedVariables path to upload. | **Build the page** | wow-site (surface) |

## Row 1 — best professions

`all_recipe_flips.py` already prices every recipe of a scoped profession and
every row carries `"profession"` (line 123), so "which profession's crafts
clear the most on this house" is an aggregation of numbers the engine already
computes, not new pricing. What blocks it is the input, not the maths: the
screen iterates `cfg["player"]["professions"]` (line 76) and refuses
`no_player_snapshot` without a snapshotted character, so a visitor who has not
uploaded cannot ask. The build is a market-wide mode — the same shape
`/flip-scan` already has, taking no character.

What no amount of data settles: *best*. A tier list weighs gold against
levelling speed, raid utility and PvP, and the site holds none of that. The
answer is the gold ranking plus a plain statement that it ranks gold only.

**Landed.** `/professions` draws `wow-auction-professions/1` from
`wow-auction/router/scripts/profession_economics.py`, which prices every recipe
the index carries through `all_recipe_flips.screen()` and projects the per-craft
rows by profession. No character is read: the visitor asking what to take has no
recipes yet, so the screen is market-wide (the shape `/flip-scan` already had).
A profession is ranked only when its best craft clears a positive margin and the
output book holds two crafts' worth of units; one listing can absorb a craft, so
the floor counts units, not listings, and a thinner book is a lead rather than a
recommendation. The refusal sits above the table on the same page: the page
ranks gold and says in words that power — levelling speed, raid utility, PvP —
is in no dataset here. The corpus case `state-menu-best-professions` now expects
`matched profession_gold`, and `testing/site_gates.py` `professions-page` renders
two profession selections from the fixture and the "best" line through `/ask`.

## Row 2 — respec cost

The question a player typed is about the cost's decay schedule, and the answer
varies with server policy and hotfixes. A hand-written policy page would go
stale silently, which is the failure `AGENTS.md` names ("never call cached data
live"). Nothing in the read model, the state folders or the client's Lua API
holds the number. The menu is the honest answer, and the case's `known_blind`
label comes off when the parser refuses it — not before.

## Row 3 — layers

The corpus's own note (`lab/chat/question-corpus/README.md`, trap class 6)
already says layer state is state the data cannot see. The evidence above
sharpens it: Forever shards players, and players notice. What it does not do is
give the site anything to say. Deleting this case would teach the parser that a
live mechanic is a non-question, which is the defect the card was trying to
avoid in the other direction.

## Row 4 — addon install

The gap between "we have an addon" and "a visitor can find out how to install
it". No `/addon` route exists. The upload form asks for *"HermesAddon.lua from
your game folder"* and never says where the addon comes from, and
`testing/addon_release.py --build` writes `dist/Notthott.bot-Addon-<version>.zip`
that CI builds and nothing publishes. A page that says "copy the folder" with
no folder to copy is half an answer, so the card carries one product decision:
where the archive lives.

Module boundary: `portability.py` fails a path that reaches into another
module's `router/`, so `wow-site` may not read the addon's README at request
time. The page's text belongs in `wow-site`, with a gate asserting the three
load-bearing facts (folder name `HermesAddon`, the `_forever_/Interface/AddOns`
path, the `/notthott` command) still match the addon's README.

**Shipped.** `/addon` draws `addon-install` from `wow-site/view.py`, the intent
`addon_install` reaches it (the corpus case `state-menu-addon-install` now
expects `matched addon_install` and no longer carries `known_blind`), and
`testing/site_gates.py` `ask-addon` holds the page to this README's facts and
their order. Nothing is published to download, so the page names the README's
own `addon_release.py --build` command and says so instead of inventing a URL;
that is the product decision this row left open, taken plainly rather than
answered with a link that would 404.

## The cards this decision asks for

| proposed card | module | why |
|---|---|---|
| A question is not a name: scaffolding lines get the menu, not an item/quest ambiguity | wow-site | `ask.py` `_bare_candidates()` treats any 1-6 token line as name-shaped; `META_WORDS` covers interface words only. This one rule is why all four cases miss. |
| Profession economics: rank professions by net margin on one house, market-wide | wow-auction | Aggregates `all_recipe_flips` rows by `profession` with no player snapshot; adds the `/professions` row and its intent template. |
| Addon install page: `/addon` tells a visitor how to install Notthott.bot Addon | wow-site | The install text exists in the addon's README; the site ships it as manifest row `addon-install`, served at `/addon` by `wow-site/server.py` with `wow-site/view.py` `addon_install()`. |

Sequencing matters: the parser rule lands first and puts three of the four on
the menu, the install page flips `state-menu-addon-install` from `menu` to
`matched` `addon_install`, and the economics screen does the same for
`state-menu-best-professions` only for its gold half.

**Landed.** `ask.py` `_bare_candidates()` now asks whether the line reads as a
name before it offers the item page and the quest page. A scaffolding word
(`professions`, `respec`, `layer`, `install`, `addon`, `quest`, `level`) rules
the line out wherever it sits, and so does a first word that opens a question
(`do`, `how`, `can i`, `the`); a quoted line (`"the deadmines"`) overrules the
opener, because quoting is how a visitor says "this is a name". The three lines
that used to land on a false item/quest tie now reach the menu
(`state-menu-best-professions`, `state-menu-respec-cost`, `state-menu-layers`),
each with `known_blind` off. The guard rails are corpus cases in the same file,
because a fix that silences real ambiguity looks like success: `thunderfury` and
`quel'serrar` stay ambiguous, `state-ambiguous-two-word-name` keeps a bare
two-word name ambiguous, and `state-menu-bare-scaffolding-word` fails if a single
scaffolding word (`layer`) ever claims both pages again. `ask.py --self-test`
carries the same table, plus a canary that plants a template claiming a
scaffolding line and requires the check to go red.
