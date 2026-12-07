# v1.0 parity: the not-yet rows, decided one by one (t_a230b7de)

Recorded 2026-12-07 against `origin/main` at ad9654250. Every row below was
`not-yet` on an archived card, which left `testing/roadmap_gate.py
--check-board` red for a reason no edit to the snapshot could fix: the board
no longer held the card as live work. The decision rule from WORKFLOW.md is
shipped, explicitly out of scope with its evidence, or blocked with what
unblocks it. A row may not stay `not-yet` with an archived card.

## The mechanism change

`done` and `archived` board statuses have no roadmap state, in all three
places the vocabulary lives, and now fail by name instead of by absence:

- `testing/roadmap_snapshot.py` — `build()` refuses a `done` card with
  "the matrix was not updated" (unchanged) and an `archived` card with "the
  board no longer holds it as live work; flip the row or point the matrix at
  a live card" (new, with its own canary in `--self-test`, 12 canaries).
- `testing/roadmap_gate.py` — `check_board_cards` names both the same way;
  the board-status canary now plants an archived card and requires the
  explicit wording.
- `wow-site/shape.py` — the four `ROADMAP_STATES` are unchanged; the comment
  records that `done`/`archived` deliberately have no state there.

No status was mapped to a guessed state. The snapshot
(`wow-site/data/roadmap.json`) was regenerated in the same change, as the
extend-plus-regenerate ruling requires; its board fingerprint will drift
again as the board moves, which is the by-design behaviour of that check.

## Decisions per row

### Repair cost on an item — still blocked, repointed at this card

The row stays `not-yet`, now on t_a230b7de (live). The client's
`DurabilityCosts` and `DurabilityQuality` export cleanly, but build
1.60.1.71139 carries no per-item max durability, so a vendor repair charge
cannot be computed from client data. The CMaNGOS durability extract joined
onto `r_items` (PR #271) does not change that conclusion for the item page:
displaying a computed repair cost still needs the view work, which lands
after PR #272 (the t_131008be D-fixes) merges, because that PR owns the
`wow-site/view.py` lane. Unblock: per-item max durability from a source the
data-precedence ladder accepts, then the display, then this row flips.

### Price and supply on an item — shipped, claim reduced to the window

Flipped to `shipped` as a CLI-first row (`wow-auction-price-supply/1`, no
route) on the strength of `wow-auction/router/scripts/wow_price_supply.py`
(PR #269), consumed by `testing/price_supply_gate.py`. The shipped claim is
the reduced one from that PR: cheapest listed unit price in the single
current snapshot, beside its listing count, snapshot stamp, age and scope.
The capability cell wording is unchanged byte for byte because
`docs/roadmap.md` must name the exact cell; the entry-point text narrows the
claim to the window. Dated history (“what it has sold for”) remains blocked:
the snapshot cache is replaced wholesale on sync and no dated rows are
kept, so no series can exist until the sync retains dated row-sets keyed by
`retrieved_at` with a named retention window. Until then no sold-for,
movement or central-tendency claim may be printed for this capability.

### Drop heatmap — already shipped, no change

Flipped in PR #270 and already `shipped` in the matrix; its roadmap item
carries no card, so the archived intake card never reached the gate. Listed
here so the five-row accounting is complete.

### Vendor watch — shipped

Flipped to `shipped`. PR #268 vendored the TSM vendorItems reader in-repo
(`wow-auction/router/scripts/tsm_vendor.py`), so the screen no longer
depends on HUD skill scripts that are not installed on this host: it answers
from a dated book and prices, or refuses `missing_dependency` by name and
path. The old row text claiming the refusal was the standing state is gone.

### Stats dashboard — still to build, repointed at the live card

Stays `not-yet`, now on t_d7e65215 (triage), which owns the page: every
figure linked to the route that proves it, reconciled to the named snapshot,
with an explicit empty state. The archived intake card t_a323f301 is no
longer named anywhere in the matrix.

## Matrix diff, in one place

- repair cost: `not-yet t_91222e2b` → `not-yet t_a230b7de`
- price and supply: `not-yet t_17e3c92d` → `shipped` (`wow-auction-price-supply/1`, CLI-first)
- vendor watch: `not-yet t_bf7fd299` → `shipped` (`/vendor-watch`)
- stats dashboard: `not-yet t_a323f301` → `not-yet t_d7e65215`
- drop heatmap: shipped already, untouched

`wow-site/data/receipts.json` was rebuilt after the matrix edit
(`python3 wow-site/receipts.py --write`), as `site_gates.py` requires.

## What remains

- Phase B of t_a230b7de: the repair-cost display in `wow-site/view.py` after
  PR #272 merges, then the repair row flips. This card stays live until then
  because the repair row now names it.
- Dated price history: blocked on sync retention (above), no live card; the
  revisit trigger is the sync keeping dated snapshot row-sets.
- The stats dashboard page, owned by t_d7e65215.
