This folder is for keeping all of the WoW Forever auction house data, recipes, and scripts.

- **A visitor supplies, the server owns.** The visitor supplies the character,
  realm, faction-or-race and professions; the server owns the house, the ruleset
  and the cut. A plan is one house's snapshot against one character's known
  recipes — **one market, one book** — never a figure that spans economies.

- **"What is the best N-gold play?" is `auction_plan.py --budget-g N`**, never a
  hand-rolled query. It carries the depth ledger (one mutable book per reagent,
  no stack spent twice) and the sales cap (a plan may only sell the book's fast
  band). `all_recipe_flips.py` answers the other question — what each recipe is
  worth per craft — and its `max_crafts` is a *purse* cap; `depth_crafts` and
  `book_units` are the market ceilings beside it.
- **Money is `ah_money.py`.** `1g = 10,000c`. Do not re-derive the split inline;
  `testing/money_contract.py` requires every formatter in the tree to round-trip
  the same values, so a unit slip anywhere turns the pipeline red.
