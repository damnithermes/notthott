# chat-read-model fixture

The live read model (`wow-sync/databases/recipes/wow-forever-db/wow_read.db`)
and its source database are gitignored, so `testing/site_gates.py` runs on this
committed pair:

- `read.db` — both shapes in one file: the read model (`r_items`, `r_quests`,
  `r_npcs`, `read_model_meta`, and contentless `items_fts` / `quests_fts` /
  `npcs_fts`) and the tables the item page needs (`items`, `npcs`, `quests`,
  `item_sources`).
- `golden/item-868.html` — the frozen item page. A byte diff means the item
  page changed; that is a reviewed change, not a refresh.
- `golden/plan-canary.html` — the frozen `/plan` page. Its document comes from
  the *auction* fixtures (`testing/fixtures/auction-report/`), materialised into
  a temp cache by `testing/auction_plan_fixture.py` with `--now` pinned ten
  minutes after the snapshot stamp, which is what makes the age on the page a
  constant. A diff means the plan page (or the planner's document) changed.
- The screens beyond the plan (`/flips`, `/flip-scan`, `/vendor-watch`) use the
  same materialised market, plus two rows `site_gates.py` plants in the snapshot
  (a dislocation and a vendor item) and the dated vendor-price file
  `auction_plan_fixture.py` writes into the data root. They have no golden page:
  their cases assert content and the refusal paths, not bytes.
- `build.py` — rebuilds `read.db` with the same rows.

Rows are synthetic but shaped like production. They deliberately include one
NULL-named item (the live model has 7,500), two Thunderfury variants so exact
match ordering is exercised, one item (4242) whose source rows are stored
deliberately out of order so the drop/vendor sort is observable, and at least
one row for each source kind (`drop`, `vendor`, `quest`, `object`, `container`,
`crafted`).

## Rebuild

```bash
python3 testing/fixtures/chat-read-model/build.py
python3 testing/site_gates.py --bless item-golden
python3 testing/site_gates.py --bless item-golden --confirm-diff item-golden.diff
python3 testing/site_gates.py
```

Changing the fixture or the golden is a gate change: it needs a PR, and the
diff should say why the page changed. A golden is never dumped: `--bless`
prints the diff, refuses a line the case does not declare, and writes only when
the confirmed file holds that exact diff.
