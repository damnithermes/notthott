# The highway

One verdict for every gate, not a list of scripts to remember. The registry is
`testing/gates.py` — the 57 lanes frozen from the pre-refactor pipeline at
`48a59ca` — and `python3 testing/highway.py --full` runs every lane in parallel
and prints one fail-closed verdict: a lane that cannot run is a red, a seal lane
is never cached, skipped or excluded, and `--fast` is the edit loop with the slow
lanes named out. CI runs the whole registry as one parallel step and proves the
lane set from the run's own receipt; `testing/gates_parity.py` refuses the merge
if the pipeline drifts from the registry in either shape.

- `--full` / `--fast` / `--lane ID` / `--self-test` / `--prove`; exit 0 green,
  1 red (fail closed), 2 usage. `--json` prints the run's JSON document and
  `--receipt PATH` writes the same document to a file, which is what CI's
  grouped step hands to `testing/gates_parity.py --receipt`.
- The cache keys on the lane's own source, its declared inputs, the interpreter
  and an env pin; the seal lane never caches; the determinism lane reads
  `.determinism.toml` through a declared extra input, so a rule change re-runs
  it.
- `--prove` is the toll's own proof: the executor's planted defects (nonzero,
  rc 2/3, hang, missing binary, named skip, seal cannot skip), the
  cache/source-change proof (a repaired gate re-runs and moves the verdict),
  the seal-never-cached check, per-lane invariant coverage (53/57 lanes carry
  their own planted-defect self-test; 3 recorded gaps, named), and the
  pipeline/registry parity — including the grouped receipt check's planted
  defects (a dropped lane, an extra lane, a swap, a replayed cache, a skip on a
  non-optional lane).
- The toll's own identity is frozen in `.determinism.toml` with its two missing
  proofs named, so the ratchet stays green while the gap stays visible.

# The roadmap projection

`wow-site/data/roadmap.json` is generated, never hand-written. It joins
`docs/roadmap.md` (the themes, their capabilities in order, and what is not being
done), `wow-site/CAPABILITIES.md` (which capability shipped, which card builds
the rest) and the kanban board (what each of those cards is doing).

Refresh it after the board changes and before a merge that touches the snapshot:

```bash
python3 testing/roadmap_snapshot.py --write --now "$(date -Iseconds)"
python3 testing/roadmap_snapshot.py --check
python3 testing/roadmap_gate.py --check-board
```

The owner runs the refresh, or the integration card does before it merges a
branch that carries the snapshot. The hourly census also does it: a run that
created a card refreshes the projection in that same run, after the board write,
and a refresh it cannot complete exits 3 naming `wow-site/data/roadmap.json`
rather than reporting a green hour over a stale projection. A run that created
no card writes nothing at all — no rewrite with a fresh `generated_at` — so the
hook is not a churn source.

`--check` is the CI half: it rebuilds everything the doc and the matrix decide
and refuses a stale `doc_sha256`, an item out of doc order, a bullet that is not
an exact matrix cell, a state outside `shipped` / `building` / `next` /
`considering`, a shipped item without a route, or a card no `not-yet` row names.
It never opens the board and never touches the network.

`--check-board` is the local half: every item's card must be on the board with a
status the public mapping reaches (`running`/`review` → `building`,
`ready`/`todo`/`scheduled` → `next`, `blocked` → `next` with the fixed note
`waiting on data or a decision`, `triage` → `considering`), and the board's rows
must still hash to the snapshot's fingerprint. A board edit makes the snapshot
stale by design, and the loop that makes the edit refreshes it; regenerate it by
hand only outside that loop. On a machine with no board database this exits 2
with `board database not found at <path>`, never 0.

The board is read with sqlite3, read-only, from `$HERMES_KANBAN_DB` (or
`--board-db`); only `id`, `status` and `title` are read, because `body`,
`result` and comments are internal prose and this file is public.

`--self-test` on either script plants one defect per rule and requires each to
go red naming its own reason, with a clean fixture passing and an empty one
exiting 2.
# The build id and the provenance behind it

`python3 testing/provenance_gate.py` compares the one build id the site quotes
across four places that are written independently: `client_items.sqlite3`'s
`meta.build` (the authority), the `client-tables/<build>/` directory, the icon
cache, and every build id a page renders (the read model's `build` and
`client_build` stamps, `wow-site/CAPABILITIES.md`, the seeded archive and the
rendered content). Two build directories are a refusal, not a choice, and a
documented old build in `docs/*.md` is only history when the line says so.

The recorded sha256 is checked against the export the cache was built from. That
export is not committed (the client is 49 GB), so its absence is reported as
`unverified` — exit 3, distinct from pass (0) and fail (1) — and never as a
pass. Name the export to verify it:

```bash
python3 testing/provenance_gate.py --exports ~/.cache/notthott/avatars/tables
```

`--self-test` plants a renamed icon directory, a corrupted recorded hash, a
second build directory, a missing icon, a page that renders another build and a
tree with no export, and requires each to change the verdict. CI runs only the
self-test: the live run needs gitignored data a runner does not have.

# One absence vocabulary

`wow-site/absence.py` owns the words the site uses when it does not know
something. The audit of missing values found eleven phrasings for that one
idea — "no known source", "Icon not read", "level unrecorded", "no effect
recorded" — which is why each of those bugs had to be found by hand: nothing
could be asked whether every absence phrase was true. There are four reasons
now (`not_recorded`, `not_computed`, `no_data`, `not_applicable`) and one
phrase each, and a renderer that wants to state an absence calls
`absence.phrase(code)`; `quest.py` prints the same phrase, so the CLI and the
page cannot disagree.

```bash
python3 testing/absence_gate.py              # seeded pages, in CI
python3 testing/absence_gate.py --json
python3 testing/absence_gate.py --self-test  # every planted defect
```

The gate renders the committed fixture's pages plus documents with one fact
removed, lists every registry phrase each page drew with its reason code, and
fails on any other known absence wording (and on `N/A`, `None`, `null`). It
also counts `absence.phrase` calls at render time: a code no seeded page asks
for is an entry nobody checked, and it goes red by name. `Sharable` /
`Not sharable` are the client's flags bit, not an absence, and the page draws
the row only where the bit was read.

# The maps, and what each one covers

`python3 testing/mapping_gate.py` sweeps every fixed table a renderer looks a
datum up in: item quality (`QUALITY_CLASS`, `QUALITY_NAMES`), source kind
(`SOURCE_SECTIONS`), NPC class (`NPC_CLASSES`), faction side (`FACTION_SIDES`),
objective label (`OBJECTIVE_LABELS`), the client's `$X` tokens
(`CLIENT_TOKENS`), the timeline's ledger tables (`TIMELINE_TABLES`) and the
roadmap's states (`ROADMAP_STATES`). A value present in the pinned build and
absent from its map is a finding that names the map, the value and the row
count. The values are recorded once into `testing/fixtures/map-coverage/build.json`
so CI sweeps the same set without the gitignored databases; `--verify` re-derives
the recording from the build and refuses a stale one.

```bash
python3 testing/mapping_gate.py              # the committed recording
python3 testing/mapping_gate.py --verify     # does the build still match?
python3 testing/mapping_gate.py --record     # re-record after a build bump
python3 testing/mapping_gate.py --self-test  # every planted defect
```

Two exemptions are declared with the counts they were measured at, and nothing
else is exempt. The KB synthesizes one `item_sources` row per item standing in
for sources nobody recorded one by one (`"458 creatures"`, `source_id = 0`,
4,002 rows, 582 uncovered classes). It is not a creature and has no class, so
both renderers drop it: the item page skips it and says the aggregate exists
instead of drawing it, and the NPC page guards `source_id > 0` so a real
creature never inherits it. The gate proves that by rendering — the value must
not appear in the page and the aggregate sentence must — so removing either
exclusion is red. NULL `friendly_to` is the other exemption: the column is
optional and the fact row is omitted rather than guessed.

The quality shield is separate because its uncovered value is NULL: 7,500
items carry no recorded quality and every one of them is nameless. An uncovered
quality is only allowed on a row no page draws, so a *named* row with an
uncovered quality is red — `QUALITY_CLASS.get` would paint it as the
neighbouring `common` tier.

# The refusal census

`testing/refusal_census.py` joins three facts that were each true and never
compared: a route that refused, the roadmap's claim about it, and what `/gaps`
says about the data behind it. `/professions` answered `409 stale_snapshot` for
21 hours while `/roadmap` called it `shipped` and `/gaps` said nothing.

```bash
python3 testing/refusal_census.py                # the canary market (CI)
python3 testing/refusal_census.py --live         # the running site
python3 testing/refusal_census.py --monitor      # the running site, past 6 h?
python3 testing/refusal_census.py --self-test    # every planted defect
```

Every refusal is one of two kinds. `settings_incomplete` and its neighbours are
the request's fault: a bare `/plan` or `/flips` must keep refusing, because a
route that answers without the visitor's character, professions and faction or
race is pricing the operator's defaults for a stranger. `stale_snapshot`,
`missing_snapshot`, `market_mismatch` and the rest are this host's data going
bad; they are never healthy, and the census recomputes the age from the
snapshot id on the page rather than trusting the minutes it printed.

`--monitor` is the same census as a check the owner can schedule through
`hermes cron`: it exits 1 when an operational refusal has been live past
`--threshold-hours` (default 6), printing route, reason, snapshot id and age. It
reports only — it never syncs, never writes and never opens the auction cache.
Scheduling it is the owner's call, not a gate's.

`--live` reads HTTP and no database. The fixture mode builds the canary market
in a temp directory with the auction module's own builder and deletes it, so a
fresh clone needs neither the AH cache nor a running server.

# What an open pull request still needs

`testing/pr_triage.py` answers *is this PR still wanted?* for every open pull
request and prints one line per item with a named verdict, its evidence and the
one action a human should take. `docs/qa/PR-TRIAGE.md` owns the rules; this is
the invocation and the shape of the answer.

```bash
python3 testing/pr_triage.py                  # the live board and the open PRs
python3 testing/pr_triage.py --json
python3 testing/pr_triage.py --close-superseded   # the only write it performs
python3 testing/pr_triage.py --self-test      # every planted PR state, named
python3 testing/pr_triage.py --replay testing/fixtures/pr-triage/cases.json
python3 testing/pr_triage.py --check-bindings
```

Exit 0 means nothing to do and exit 1 means the list holds an actionable line;
that is why the live run is a question you ask and never a CI step. The
self-test, the replay and the bindings audit are hermetic — they build their
repositories in a temp directory with fixed identities and dates — and those
three are what CI runs. The tool never pushes, never resolves a conflict and
never closes a PR a live card names; `--self-test` carries a canary for each.

# The census

`testing/census.py` is one implementation with two entry points, and it is the
only place that turns a failing check into a *filed* defect. It imports the
checks the gates already own (`site_gates`, `numbers_gate`, `issue_links`,
`link_gate`, `refusal_census`, `live_read`, and `data_census` when the tree
carries it); a check with no reusable function gets extracted inside its gate,
never copied.

```bash
python3 testing/census.py --tree                     # CI's checks, no network
python3 testing/census.py --live http://host:port    # the running site
python3 testing/census.py --self-test                # the lifecycle, faked
python3 testing/census.py --live --file-issues --close-fixed --json
```

A finding is `(check, subject)` — the gate's own check id and the instance it is
about — plus the failure class the producer measured (a link's HTTP status, a
refusal's kind). Instances are grouped into a class `(case, class)`: the case is
the gate case that failed and the class is that measured kind, or the gate's own
name when it measured nothing finer. One class is one issue, so twelve dead
links under `links-resolve` are twelve lines in one issue, not twelve issues.

The class key is `census:<case>:<class>`, built by `class_key()` and by nothing
else, and it is the issue's identity *and* the card's idempotency key — a card
can only carry a key the census computed for the class it is filing. The
instance fingerprint is still `sha256(check + "\x00" + subject)[:16]`, kept for
first/last sighting, never for filing: the subject is a route, an item id or a
dependency name, never the message, so rewording a failure opens nothing. The
issue body lists every instance with the value its gate measured, and carries
the key, case, class, source and run id as HTML comments and text; every
`/home/<user>/` path is rewritten to `<home>/` before it reaches GitHub, because
the tracker is public and the census reads a private machine.

A second run over the same class files nothing and rewrites the open issue's
body, so its instance list is this run's truth. An issue filed before keys is
claimed by the class of the instance its fingerprint names, and rewritten under
the key; one whose instance is gone keeps its own key and is retired by the same
two-run close, so a migration leaves nothing open that the census cannot close.

Closing needs two consecutive healthy runs with the class absent from both. One
silent run is a flap. A run whose site is unreachable is unhealthy: it files
exactly one `live` finding, skips every live check and disables closing, so a
census that cannot see never claims something was fixed. Issues are matched by
key *and* source, so a fixture run cannot close the live site's issues.

Cards are capped at three per run-day (`card_cap` in `testing/census.toml`),
counted in `~/.hermes/state/notthott-census.json` across runs, and keyed
`census:<case>:<class>` so a retry cannot double-file. Over the cap the issue is
still filed and gets a "card cap reached" comment — never dropped silently. A
card the board refuses is not dropped either: the refusal is printed in the
report and written into the issue body, because the issue is the durable record
once the card is gone (#79).

Exit `0` clean or nothing new, `1` findings filed, `2` usage, `3` could not run.
Cron delivers stdout on success and on failure, so `1` still delivers its
report; a silent hour is a clean one.

The hourly job runs `~/.hermes/scripts/notthott_census.py` (a cron `--script`
must be a bare filename), which calls this census with `--file-issues
--close-fixed` from the deploy checkout. The URL, repo, board and cap live in
`testing/census.toml`, not in the wrapper.

`testing/live_read.py` is the third live reader, next to the link and refusal
checks: every placeholder-free route the capability manifest publishes must
answer (200, a redirect that lands on 200, or the documented `data-refusal`),
every fact cell must hold a value rather than `None` / `N/A` / `0 bytes`, and
the served commit must be the pin the deploy names once the tick's grace has
passed. Registry absence phrases are allowed in a cell; a *false* registry
phrase needs an oracle this loop does not have, which is why it is named in
`docs/qa/autonomy/CEILING.md` rather than guessed at.

```bash
python3 testing/live_read.py --self-test
python3 testing/live_read.py --base http://127.0.0.1:8080 --root ~/notthott-live
```

# Stress testing the importer

`python3 testing/import_stress.py` (from `/home/ian/notthott`) builds
mutated Notthott dumps and runs the real importer in a throwaway `--root`
sandbox. `--with-real` adds a dry-run of every `Notthott*.lua` in
`~/.hermes/attachments`. Exit 0 = all checks pass; failures print the case and
what it observed.

Contracted behavior it guards:

- one folder per character, roster count equals character count
- duplicate slug (same resolved name across realms, or accent-stripped names)
  fails the run and writes nothing, instead of overwriting a folder
- one bad character becomes a `mode: failed` manifest entry; the rest import
- malformed quest values are counted in `ignored_values` and skipped
- parse failures and invalid UTF-8 exit 2 with one named line
  (`ERROR <code>: ...`), no traceback
- a dump is a public input now, so the adversarial set is a contract: truncated
  mid-table, an unbalanced brace in an unterminated string, 50 MB of repeated
  keys, 10,000-deep nesting, non-UTF8 bytes, zero characters, a million
  characters, a table past the entry cap, and a `NotthottDB` that is not a
  table each exit 2 with its code, no traceback, no OOM and no folder
- a failed run leaves no hash, so the next run retries
- a hash-matching dump with a missing character folder re-imports that folder
- 40 characters x 2000 quests and one character x 50k quests stay under 2 min

Sandbox runs must pass `--no-render`: `render-recipe.py` hardcodes the live
root for input and output, so an import with the renderer on reads and writes
the real tree.

# Whole-stack torture (aspirational)

Test the entire WoW assistant stack by torturing it with randomize character data.
Pull real characters from the WoW Forever Armory and generate one's expected to succeed and one's expected to fail.
Run through everything this stack can provide to the user to make sure its feature complete and ready to assist regardless
of character level, faction, race, or class. This will be good way to make sure all of our rules and structure is properly
paramatized.

# Autonomy permits

A defect class may fix and merge itself only when its fix is provably a
function of its finding. `docs/qa/autonomy/CLOSED-LOOP.md` is the partition and
the four conditions; `docs/qa/autonomy/permits/<class>.json` is the permit, and
`testing/autonomy_permit.py` is the executor that makes each condition a
command rather than a sentence.

```bash
python3 testing/autonomy_permit.py --check-permits  # schema + four conditions + live check names
python3 testing/autonomy_permit.py --self-test      # planted defects, refusals, permit checks
python3 testing/autonomy_permit.py --detect <class> --json
python3 testing/autonomy_permit.py --fix <class>
python3 testing/autonomy_permit.py --rate <class>    # 2 merges/hour per class
python3 testing/autonomy_permit.py --rate-all        # 4 merges/hour overall
python3 testing/autonomy_permit.py --run --run-dir DIR [--base REF] [--dry-run] [--only <class>]
```

`--run` is the cycle a scheduled tick calls: for each `auto_merge: true` permit it
detects, refuses or fixes, cuts `autonomy/<class>-<stamp>`, commits with
`Permit-Class:` and `Cron-Run:` trailers, opens the PR, merges through
`testing/merge_pr.py` on green checks, and lands
`docs/qa/autonomy/receipts/<class>-<merge7>.json` on main so the merge is
evidence somebody else can read. It is quiet when there is nothing to fix, and a
step it cannot complete stops the cycle with one line rather than widening it.
`--base` is the ref a cycle starts from: the tick passes `origin/main`, and a
proof run points it at a branch that carries a planted instance, so a fault never
has to reach main to be proved. `--dry-run` applies the detector and the fixer
and prints them without touching git; that is the form the self-test exercises.

`--check-permits` refuses an `auto_merge: true` permit with any of the four
conditions missing, an `agy` ruling of `not deterministic`, or an
`allowed_paths` glob that reaches a judging file (`merge_pr.py`, `ci.yml`,
`AGENTS.md`, the absence registry). One class is enrolled
(`stale-ruleset-paragraph`); the rest carry the objection that would make them
enrolable and stay on a card.

# The autonomy loop: iterations until a cycle closes itself

`testing/autonomy_check.py` is the gate over the loop. A permit says a class
*may* fix itself; this gate asks whether a scheduled cycle actually did, and
refuses to let the loop pretend. `docs/qa/autonomy/ITERATIONS.md` is the chain:
one `iteration` block per card, each carrying `proved:` (a command output), the
one `blocker:` that stopped the cycle, and the one `change:` the next iteration
makes. `CONFIRMED.md` is written by this gate and only for a cycle that passes
all four conditions and an `agy` ruling of `verdict: confirm`.

```bash
python3 testing/autonomy_check.py --iterations             # the chain parses, proves itself, no repeated pair
python3 testing/autonomy_check.py --conditions             # the four stopping conditions, each with its evidence
python3 testing/autonomy_check.py --stage proposal.txt     # stage the next iteration, or refuse and print the block document
python3 testing/autonomy_check.py --agy-prompt             # the bundle agy adjudicates, once all four pass

# The loop's silence: a receipt every run, two real canaries, and an out-of-band
# timer that names dead-scheduler / dead-worker / blind-detector /
# dead-alert-channel instead of letting them all look like a quiet hour.
python3 testing/loop_watchdog.py --self-test   # one planted silence per failure mode, each named
python3 testing/loop_watchdog.py --replay docs/qa/autonomy/receipts/watchdog/replay.json
python3 testing/loop_watchdog.py --assess --dry-run   # judge without sending
python3 testing/loop_watchdog.py --channel-test       # the weekly proof the channel carries
python3 testing/autonomy_check.py --confirm --ruling R     # write CONFIRMED.md; refuses anything but a confirmed cycle
python3 testing/autonomy_check.py --self-test              # one planted defect per rule, each must go red
```

The frozen four conditions live between markers in `ITERATIONS.md` and are
compared byte for byte against the script's constant, so a successor card that
edits them turns the gate red. A repeated `(blocker, change)` pair is refused
with the chain attached, and a fifth iteration gets the halt document naming the
furthest point and the repeated blocker — the loop blocks for the owner instead
of spending another run on the same experiment. The board half reads the kanban
database (`$HERMES_KANBAN_DB`, or the default board path) and the tick's run
files (`$TORTURE_OUT`); a condition that cannot be shown is a failure, never a
pass.

# Landing the queue

`python3 testing/land.py` is the integrator: no model, no board access, one PR at
a time, oldest first. It reads the head, skips a red, draft or conflicting PR by
name, updates a green `BEHIND` branch against `origin/main` through the API,
waits for the required checks on the new head and merges through
`testing/merge_pr.py` the moment they are green - the same refusal set, so there
is still exactly one merge path. `--dry-run` prints the decisions and touches
nothing; `--max-prs 1` makes a tick land at most one PR.

It holds a `flock` outside the tree for the whole tick. A second invocation
prints `land: lock held by ...; nothing to do this tick` and exits 0, which is
what makes a cron entry safe at any interval: a tick longer than the interval
turns into a no-op instead of a pile-up. A killed lander releases the lock in
the kernel, so there is never a stale lock to clear by hand.

**Never run two landers in parallel.** The `main protection` ruleset sets
`strict_required_status_checks_policy`, so a head is mergeable only while it
contains the current tip of `main`. Two landers each move `main` under the
other's head; both then wait on a CI run the other has just invalidated. That is
a race by construction, and the lock is the answer, not a workaround.

The changelog half of the same problem is `changelog.d/`: one fragment per
change, folded into `CHANGELOG.md` at release by `python3 testing/changelog.py
--write`. `--check` parses every fragment and requires the assembled file to
keep its `## [Unreleased]` section; `docs_gate.py` imports that parser instead of
restating the heading set. A branch cut before the convention runs
`python3 testing/changelog.py --extract` on itself: it moves that branch's
Unreleased entries into a fragment and restores `CHANGELOG.md` to the merge base,
which turns the conflict into a clean merge in one command.

# Promotion: what the beta serves

`docs/branching.md` decided the beta is a pinned commit, not a branch, and
`testing/promote.py` is the one command that moves it.

Three files in the deploy checkout, one job each. `.pinned-commit` is what the
tick must serve, written by this command and by nothing else. `.served-commit`
is what the tick actually extracted; it is a record, and reading it back as the
instruction was the defect — the next tick overwrote it, so the site always
followed `main`. `.promotion` carries when the pin was written, from which ref,
and the rows the notes page states. A host with no pin follows `origin/main`,
which is what every host did before promotion existed.

```bash
python3 testing/promote.py --tag v0.9.1     # the commit a release tag peels to
python3 testing/promote.py --tip            # origin/main as it stands now
python3 testing/promote.py <sha>            # one commit
python3 testing/promote.py --show           # pin, served sha, and the next tick's work
python3 testing/promote.py --check          # the notes page matches the pin and the range
python3 testing/promote.py --notes          # regenerate the page from the record
python3 testing/promote.py --self-test
```

It refuses a commit that is not an ancestor of `origin/main` and a tag that peels
to one, naming the rule and the sha it looked at, and it writes nothing on a
refusal: a promotion that cannot be made leaves the host exactly as it found it.
It never tags, merges or pushes — a promotion is not a release act, and a merge
is not a promotion.

`<live>/docs/beta-notes.md` is the generated page: the pin, the previous pin,
the time of the promotion, and every merged PR between the two with its number,
title and card id where the PR body names one. A promotion that moves the pin
backwards reports the PRs that *left* the served build instead of an empty
"added" list that would read as "nothing is fixed". `--check` re-derives the
range from git with no network and fails on a page that has drifted from it,
because a list that is wrong is worse than no list.

`--self-test` builds a throwaway repository with three PR commits, one commit off
main, and a tag on each; then plants every refusal (off-main sha, tag off main, a
tree instead of a commit, no deploy checkout), a range row deleted from the page,
a card id erased from a row whose body names one, a pin that moved under the
page, and a range row dropped from the recorded promotion, and requires each to
be caught. It hashes every ref before and after, so "never tags, merges or
pushes" is checked rather than claimed.


# Skill use is a measurement

`testing/process_watchdog.py` refuses promotion unless the skills in context
were *used*. Three scopes read three different surfaces: a card body plus its
comment thread at review time, the PR body and the event's base..head diff in
CI, and one session transcript over the compaction window. The deterministic
proof is executed, not trusted — `--self-test` must print an assertion count or
a planted-defect line, `--replay` must pass against a fixture whose own `source`
names the derivation, the script must declare `BINDINGS` and pass
`--check-bindings`, and the header must name an origin and an age. The
adversarial block's command and observed output go to `agy` with the rest of the
card's ambiguous items, in one content-addressed call.

`python3 testing/process_watchdog.py --self-test` plants every failure it names
(a silent self-test, a dumped replay fixture, an invented verdict, an
unreachable adjudicator, a session that loaded and never applied) and requires
each to go red. **The adjudicator is a named single point of failure**: when
`agy` cannot answer, the gate exits 3 and the PR is red. A stopped board is
honest; a green board that skipped its checks is not. The proof formats, the
anti-ritual table and the cache rules are in `docs/qa/PREFLIGHT.md`;
the call shape and remit are `docs/decisions/agy-as-adjudicator.md`.

`testing/agy_verdict.py` is the adjudication module: one prompt per bundle, plan
mode, 130 KB wall, cache keyed by `sha256(canonical request)`, and a refusal
(`unavailable`) for every shape that is not a complete verdict.

Two block-shape faults are refused by shape rather than by symptom, because both
cost a CI cycle each on 2026-12-05 and the message named the symptom:
`block-truncated` (a blank line inside a block, so the fields after it read as
absent) and `evidence-mismatched-script` (the `Script:` a block names is not the
script its command runs, or is not a path the diff touches; since 2026-12-11 also
an `Attack command:` running a script outside the changed set). Both live in the
gate, so every consumer gets them.

# Preflight: the body before the pull request

`testing/pr_preflight.py` runs the gate's own assessment on an intended
pull-request body, so a body the proof gate refuses is refused at the
workstation in seconds, and `testing/merge_pr.py` refuses it again at the merge
unless `--skip-preflight` is passed. It calls `process_watchdog.assess` rather
than re-implementing it, and prints the same finding names.

```bash
python3 testing/pr_preflight.py --body-file pr.md
python3 testing/pr_preflight.py --body-file pr.md --attack   # agy drafts, then it is checked
python3 testing/pr_preflight.py --self-test
python3 testing/pr_preflight.py --replay testing/fixtures/pr-preflight/cases.json
python3 testing/pr_preflight.py --check-bindings
```

`--attack` asks `testing/agy_packet.py` for a drafted adversarial block (a packet
written to disk before a bounded call) and appends it to the body before
assessing. `agy` drafts and the preflight checks the draft; the merge refuses on
the same findings unless `--skip-preflight` is passed. The four valid block
shapes, the six recorded faults and the two shape refusals are
`docs/qa/PREFLIGHT.md`.


# The cascade, checked without a browser

`testing/style_gate.py` reads the four authored sheets and the markup sources
and resolves CSS specificity. It is the only check here that can see a
visited-state colour: `a:visited` is `(0,1,1)` and `.suggest__row { color:
var(--ink) }` is `(0,1,0)`, so the global rule won and an already-visited search
suggestion rendered purple while every render audit and every screenshot — a
browser reports the *unvisited* colour on purpose — said it was fine.

```bash
python3 testing/style_gate.py                 # the tree
python3 testing/style_gate.py --self-test     # one planted defect per rule
python3 testing/style_gate.py --probe suggest__row
python3 testing/style_gate.py --json
```

Three rules. `colour-literals`: every colour literal is a value a `tokens.css`
custom property declares; a sheet the design system records as owning its own
inside (`tooltip.css`) is counted rather than listed, and any other literal must
be in the gate's `LITERAL_EXEMPTIONS` table with its reason — an entry that
stops occurring is a finding, so the table cannot become a licence.
`visited-optout`: an anchor component that paints its own text must keep that
colour in the visited state, by winning specificity or by restating it in a
`:visited` rule. `visited-scope`: a `:visited` rule may restate a component's
colour but never change it, and the base `a:visited` rule lives in `tokens.css`
and `theme-2006.css` only.

The component set is derived, not listed: anchor classes come from
`wow-site/render/html.py` and `wow-site/static/suggest.js`, and a class is only
checked once a sheet gives it a `color`. An anchor with no colour of its own is
an ordinary link and may take the visited colour.

`--self-test` copies the sheets into a throwaway tree and requires each planted
defect to go red by name: the suggest opt-out reverted (which must fail naming
`.suggest__row`), a purple `:visited` opt-in, an undeclared literal, the base
rule moved into `style.css`, and a tree with no sheets exiting 2 with a named
gap. Two runs are byte-identical, and `--probe` prints the resting and visited
winner with their specificities and sheet lines — the before/after a reviewer
asks for without opening a browser.

`docs/qa/SIGNALS.md` places this check first among the seven signals a "looks
wrong" report needs, and records why the browser-based ones cannot cover it.
