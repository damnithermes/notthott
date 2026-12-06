# Claims — every assertion names its falsifier, by class

The question this document answers is the owner's: *"How do we make sure you find
those gains without me?"* Every defect of the 2026-12-05 session was found by
reading, and each one was a claim this repository made about itself without
naming what would prove it false: a design lineage with no reference artefact, a
number presented as measured with no source, four served routes called "not
pages", and rules stated in prose with nothing to check them. Four classes catch
those four shapes. One question sits behind all of them: **does this sentence
name what would prove it false?** The first of those four, the design ancestry,
now has its artefact in `lab/design/reference/`; the rest are the debt below.

The set is closed on purpose. An open set becomes "we should check everything",
and a gate that checks everything becomes a diary. A new class is a policy change
that lands with its own checker, its own refusal name and its own canary in
`testing/claims.py --self-test`, not a line in a list.

## The four classes

**lineage.** A sentence that names a product or site as an inspiration or
ancestor — `inspired by`, `in the style of`, `pastiche`, `the reference is`,
`named after`, `imitates`, `lineage`, `like <ProperNoun>` — is extracted with its
paragraph. It passes when the same paragraph names a checked-in reference
artefact (a path that exists in the checkout), or when the document carries a
provenance table whose row names an existing file. The worked example is
`lab/design/reference/PROVENANCE.md`: five dated captures with a six-field table,
which is why the design document's Thottbot lineage now passes. The refusal is
`lineage-without-artefact`, raised by `check_lineage`.

**number.** A sentence containing one of the closed comparatives `faster`,
`cheaper`, `shorter`, `slower` immediately followed by `than` or `by`, plus a
quantity (a unit-bearing number, a percentage, or `twice`/`half`), is extracted.
It passes when the same sentence carries `source:` or a backticked tool path.
The refusal is `estimate-unmarked`, raised by `check_number`. The comparative
list is deliberately short: `larger` and `wider` are geometric facts a table can
prove, and adding them turned a type-scale rule into a false debt row on the
first run. If a performance claim needs a new word, add it with a measurement
that shows the class still finds the old defect.

**route.** A sentence that asserts a route is served — `page`, `served`, `route`,
`endpoint`, `draws`, `dispatches`, `site` beside the token — or asserts that it
is not, using `not a page`, `no route`, `not served` or a 404. It passes when the
route appears in the capability manifest's own route column
(`wow-site/CAPABILITIES.md`), or when the paragraph carries a `not-yet` marker or
a card id naming when the page lands. A negative claim is checked the same way in
reverse: a sentence saying a route is not a page while the manifest ships it is
refused, because the two cannot both be true. The refusal is
`route-not-in-manifest`, raised by `check_route`. A token is treated as a route
only when a route word sits beside it, so an in-game slash command in a table row
is not a site claim, and a token that resolves to a path in this tree is a file,
not a URL.

**rule.** A sentence in `AGENTS.md` or `CONTRIBUTING.md` containing `must`,
`never` or `always` is extracted. It passes when it cites the gate that enforces
it — a `testing/*.py` path or `.github/workflows/ci.yml` — or when it marks
itself a convention. The refusal is `rule-without-gate`, raised by `check_rule`.

The rule checker requires a citation rather than a lexical match against the
gate's docstring, and that is a deliberate deviation from the card that asked for
"a file under `testing/` that names the rule in its docstring". A shared-word
test cannot tell coverage from coincidence: measured on this tree, a three-shared-
word threshold accepted `testing/absence_gate.py` as the coverage for a rule
about printing credentials, and accepted `testing/agy_verdict.py` for the module
boundary rule that `testing/portability.py` actually enforces. A gate that
enforces a rule without the sentence saying so is still a rule whose falsifier
the sentence does not name; the debt list is the honest place for it until the
sentence cites the gate or calls itself a convention.

## The baseline, and why it is not an allowlist

The four checks find real defects on the first run — the baseline below has 37
rows at the time of writing. So the tree carries `docs/qa/CLAIMS-DEBT.md`,
generated once by `python3 testing/claims.py --write-debt` and committed. The
audit is green when the tree's findings are exactly the debt file's rows:

- a finding with no row is refused as `unlisted-finding`;
- a row whose finding is gone is refused as `debt-stale` — remove it;
- a row deleted from the file while its finding remains is refused as
  `debt-dropped`, by comparing against the debt file at the merge base with
  `origin/main`. That comparison is what makes a shrinking debt file as red as a
  widened stop-list: the file cannot get shorter than the tree.

Removing a row is only legitimate after the sentence is fixed. `--write-debt`
regenerates the file from the findings it actually sees, so it cannot drop a
live row; the failure mode it cannot catch is a hand-edited file, which is what
the merge-base comparison is for. The comparison starts at the commit that first
carries the debt file — before that there is no previous baseline to compare
against, and the first run says so by finding every row unlisted unless
`--write-debt` wrote them.

## What is scanned, and what is not

The scan reads the tracked markdown in the checkout: `README.md`, `AGENTS.md`,
`CONTRIBUTING.md`, `docs/**/*.md` and `lab/**/*.md`. A dated record describes a
past revision, not this one, so these are excluded by path and the exclusion is
in the code: `RELEASES/`, `changelog.d/`, `CHANGELOG.md`, `docs/review/`, files
under `docs/qa/` whose name starts with an ISO date, and the debt file itself
(its rows quote refused sentences, so scanning it would re-refuse the quotes).

Inside a document, fenced code blocks are blanked — a sample command is an
illustration, not a claim — blockquotes are skipped because they are quotations,
headings are labels, and every table row is its own claim. A list item starts a
new claim even when the markdown has no blank line above it.

The route authority is the capability manifest's route column, parsed from the
table itself. There is no second route table: a route that is served but absent
from the manifest is a gap in the manifest, and this gate says so rather than
inventing a second opinion.

## The scoreboard

`python3 testing/claims.py --stats` prints, per class, how many claims were
checked and how many were refused. That number is the point: a class that checks
a hundred sentences and refuses none is either a very clean repository or a
checker that is not looking, and the count makes the difference visible. At the
time of writing the numbers are 10 lineage sentences, 1 number sentence, 53 route
claims and 32 rule sentences, with 37 refusals between them.

## Using it

```bash
python3 testing/claims.py --self-test      # four planted defects, each named
python3 testing/claims.py                  # audit against the debt file
python3 testing/claims.py --write-debt     # regenerate the baseline, after a fix
python3 testing/claims.py --stats          # checked / refused, per class
python3 testing/claims.py --json           # the document, for a reader
```

Exit 0 means every finding is in the baseline and every row is live. Exit 1 means
a finding, an unlisted finding, a stale row or a dropped row, each named on its
own line. Exit 2 is a named gap: no capability manifest, or no debt baseline yet.

To fix a finding: for `lineage-without-artefact`, put the reference artefact in
the paragraph or add the provenance table; for `estimate-unmarked`, put the
source beside the number; for `route-not-in-manifest`, add the manifest row or
mark the sentence with the card id that will land the page; for
`rule-without-gate`, cite the gate or add `(convention)`. Then run
`--write-debt`, check the diff removes exactly that row, and commit both files
together.

## What this gate does not do

It checks that a falsifier is named, not that the named falsifier is true. A
sentence can cite a source that disagrees with it, or a gate that does not check
it; this tool will pass both. It is lexical, so a claim phrased outside the
class vocabulary is invisible — the comparatives, lineage markers and route
phrases above are the whole vocabulary, and broadening any of them is a reviewed
change with a canary. And it reads the tree in the checkout, not the host: a
documented path that exists only on the owner's machine is a missing artefact
here, which is the correct answer for a claim made in a public repository.
