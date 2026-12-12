# Data contract: sound, reproducible, honest about absence

This contract builds the precondition for changing process lanes; **it demotes
nothing**. Field ownership remains in `docs/data-precedence.md`. All four cases
below exist in this tree; none is deferred. They are executable witnesses, not a
claim that every field of every page has already been audited.

## Authority

**Cubert's ruling, 2026-12-10 (verbatim from card t_b7baee68):**

> The demotion of process lanes to reports is approved only after these gates exist and have each gone red on a planted defect at least once. Quote that ruling in `docs/data-contract.md`. Nothing in this card demotes anything; it builds the precondition.

## The three promises

1. **Sound** — a rendered value comes from the tier that owns it, and the tier's bytes are the ones claimed.
2. **Reproducible** — a number recomputes from a recipe in the repo, on a named build, without the running client.
3. **Honest about absence** — a "cannot be found" claim carries the sources searched, the query, and each source's pin; and an absence is one of four named verdicts, never silence.

These are obligations. Their present executable coverage and escape hatches are
explicit below; a passing fixture is never evidence that a host-only check ran.
The named build is 1.60.1.71139. No recipe here needs a running game client.

| Promise | Case and enforcing gate | Escape hatch / coverage boundary |
|---|---|---|
| Sound: tier | `python3 testing/precedence_gate.py --tier-selection` runs the real quest-cache ranking producer, writes its selected completion into a scratch read DB, and renders the real quest page. Installed and older cache disagree; higher only is required anywhere in the HTML. | One field, quest completion prose; not a universal producer audit. Static matrix checks alone do not prove selection. `--producer` and `--module` are explicit mutation-test inputs, not production authority overrides. Other item conflicts still have migration work; this card does not flip their sources. |
| Sound: bytes | Lane `contract-independent-sqlite-anchor`: `python3 testing/numbers_gate.py --provenance-anchor` checks the two files the pages read against independent, committed pins in `testing/fixtures/data-contract/anchors.json`. The client-tables sqlite is compared by sha256. The read model is compared by canonical content: per table, every row and every column in rowid order, with only the volatile meta keys (`built_at`, `objectives_checked_at`, `hotfix_stale`) dropped from `read_model_meta`; the `built_at` column on the `r_*` tables is pinned as data, so a build that restamps it is a deliberate change needing a reviewed re-pin, not a hidden schedule. | Missing databases exit 3, naming both paths, never PASS. `--record-anchor` rewrites the pins and is a reviewed commit, not a verification; `--home` / `NOTTHOTT_CONTRACT_HOME` selects the data tree (falling back to `NOTTHOTT_HOME`); `--anchor` is an explicit test override. Why content and not bytes for the read model: the hotfix sweep writes its ledger into `read_model_meta` between builds, so a whole-file byte pin would go red after every hotfix run; per-table content pins the data rows, and only `read_model_meta`'s own volatile keys are dropped. A deliberate rebuild still needs review of new digests and new pins in one commit, and a pin is not a proof of the builder's scientific correctness. The existing CSV provenance check remains separate. |
| Reproducible | `python3 testing/numbers_gate.py --live-stats` recomputes 34 live stats claims from their SQL and named build; `python3 testing/mapping_gate.py --verify` re-derives all six mapping families from KB/read DB, rather than replaying the recorded inventory. | Fixture numbers still run separately. A missing live read DB refuses; mapping verification exits 3 when data is absent. `--only` narrows the numbers audit and is not full evidence. `--read-db` / `--home` explicitly select data. `--record` updates the mapping baseline, so a recording alone is not verification. |
| Honest absence | `python3 testing/precedence_gate.py --absence-evidence` recomputes the offline search recipe and checks the rendered page carries every source, query and full pin. `python3 testing/absence_gate.py` separately holds the four census verdicts and wording. | The search covers all tables ending in `_loot_template`, `npc_vendor`, and KB `item_sources`, not every table/column in the KB or every possible acquisition method. Missing dump or KB exits 3 by name. Missing per-item evidence is a named refusal, never the old global claim. `--record-path`, `--dump`, `--kb`, `--module` are explicit audit inputs. |

## The four cases and their negative controls

1. **Tier selection:** `python3 testing/precedence_gate.py --tier-selection --self-test`.
   Reverse the producer's ranking (lower only), then plant both values and
   neither value in separate renderer copies. Every child gate exits 1 with
   `tier-selection`; the clean producer-to-page run exits 0.
2. **Live reproducibility:** `python3 testing/numbers_gate.py --contract-self-test`
   uses an independently opened copy as the live DB, inserts one item, requires
   `stats/records/items` red, and confirms the untouched fixture still agrees.
   `python3 testing/mapping_gate.py --verify --self-test` records a synthetic
   build, verifies it green, changes a database quality row without changing the
   recording, then requires verification red.
3. **Independent provenance anchor:** `python3 testing/numbers_gate.py --contract-self-test`
   plants the cases a byte-pinned read model cannot survive. A hotfix-sweep meta
   rewrite (fresh `built_at` and hotfix ledger keys in `read_model_meta` only)
   stays green with the pins untouched. One moved `r_items` row goes red naming
   the table. The client sqlite's bytes move while the digest it records for its
   own CSV source does not, and that goes red separately. A missing database
   exits 3 instead of passing. The real host run checks both databases; the
   normal CSV self-digest cannot satisfy either check.
4. **Absence evidence:** `python3 testing/precedence_gate.py --absence-evidence --self-test`
   recomputes a fixture search, then separately changes a recorded hit, drops a
   source from the page, and adds a matching row to the dump. Each child gate
   exits 1 by the corresponding reason. The live recipe and export check run
   independently of these synthetic controls.

The four registry lanes are `contract-tier-selection`,
`contract-live-reproducibility`, `contract-independent-sqlite-anchor`, and
`contract-absence-evidence` in `testing/gates.py`; `highway --full` runs them.
All four lanes are sealed (never cached), including host-only reads whose bytes
are not in the checkout. Commands within these lanes use `&&`, so an early refusal cannot be hidden by a
later successful command. Data-host requirements are intentional: a bare clone
cannot certify live exports and must remain unverified, not turn absence of the
49 GB client into a green witness. The highway receives nonzero status on those
refusals. CI stages the world dump from the local archive in a run-owned scratch
directory and sets `NOTTHOTT_CONTRACT_HOME` without changing the general fixture
home used by the other lanes. No process lane has been deleted, skipped, or changed to a report.

## A recorded search, not a frozen sentence

The committed record `wow-site/data/absence-search.json` is the exported body of
`loot_vendor_diff.py --absence --export`. It contains the original item 273112
and the whole class of KB items with no `item_sources` row: the recipe derives
the class with `NOT EXISTS`, not a hand-maintained id list. Source-level verdicts
mean:

| Verdict | Meaning | Census code |
|---|---|---|
| not held by this source | The source does not hold the table. | `missing-table` |
| held with zero rows | The table exists and is empty; it is not missing. | `zero-rows` |
| held and unread | The source holds rows but this reader has not read them. | `holds-unread` |
| held and read | The reader ran the recorded query over held rows. | `holds-read` |

A held table can have zero **matching** rows and still be `held and read`.
The count of matches is recorded separately. A hit defeats a source-specific
absence; it does not manufacture a joined source row or a drop chance. The page
prints these measured searches, not "absent from every pinned source". If no
record covers the item, it says no per-item dump search is claimed. In particular,
the previous claim that every KB table and column was searched is withdrawn:
this recipe does not prove that broader claim.

Reproduce the record and check the keyed export (paths supplied by the operator):

```bash
python3 wow-sync/router/scripts/loot_vendor_diff.py --absence --dump "$NOTTHOTT_WORLD_DUMP" --kb "$KB" --export --root "$EXPORT_ROOT"
python3 wow-sync/router/scripts/loot_vendor_diff.py --absence --dump "$NOTTHOTT_WORLD_DUMP" --kb "$KB" --export --check --root "$EXPORT_ROOT"
python3 testing/precedence_gate.py --absence-evidence --dump "$NOTTHOTT_WORLD_DUMP" --kb "$KB"
```

The export body's source pins are full SHA-256 values of the dump and KB. The
record's equality check covers the item class, inventory, queries, pins, row
counts, matches and verdicts. The page check covers every searched source,
including a source added to the recipe later; it does not rely on a second
hand-written list of twelve sources.

## Re-baselining and evidence

The first live mapping verification refused an old recording: it predated the
source overlay and current quest prose. The recording is regenerated from the
same independently pinned sqlite used above, then verified again; this is a
visible baseline repair, not a new inference about mappings. The record does not
alter page data. Planted red and clean green output, the host commands and the
other card gates are carried on the PR for t_b7baee68.
