# wow-learning — the plan

The mechanism is written down elsewhere: `README.md` has the record, the
promotion rules, the labels and the caps; `MODULE.md` has owns, may-write and
never; `AGENTS.md` has the run commands. This page is the other half — what the
loop is for, what of it exists, and what is still missing.

## The goal

The owner, on why the module exists:

> "My goal is for the project to be self learning and self healing. We have some
> abilities already in place to notice when the project cannot answer something
> with the scripts and determinism it has. So what I want is that to become a
> feedback loop driven without AI. My thinking was think requires a new module
> (wow-learning) but get a feel for my intent and then let's chat."

The shape of that loop in one line: **a question the site cannot answer becomes
a record; a record becomes a card only when it is proven; the proof is
mechanical.**

Everything in the module follows from those three clauses:

- **Noticing is already a script outcome.** A 404, a menu dead end and a refusal
  are what the site does when the data it has is not enough. Nothing here needs
  to judge a question; it reads what the determinism already decided.
- **Promotion is arithmetic over fetched evidence.** The same gap promotes, or
  stays quiet, on every run and for every operator. There is no model, no score,
  no opinion, and no way to talk a record into a card.
- **Closing is human.** Turning a proven gap into a case, a repair or a refusal
  is the one step with no deterministic form, so a person writes it — from the
  record, in the parser's own words, never from prose.

Completeness matters more than volume: the site answers a *class* of objects, so
a gap is recorded against the shape of the miss (an id space and a verdict), not
against the sentence that produced it. Two visitors asking the same thing share
one row; a question with a player's name in it leaks nothing because raw text is
refused before it is hashed.

## The loop as it exists today

Four files, four jobs. The field-level detail — the record schema, the key, the
label state machine, the caps, what the gate refuses — is in `README.md` and is
not repeated here.

| job | file | what it owns |
|---|---|---|
| record | `wow-learning/ledger.py` | the closed schema, the key derivation, the five predicates, the state machine, the caps. No network, no token |
| promoter | `wow-learning/promote.py` | the only writer of gap issues and of the mirror. Fetches each evidence URL itself, decides, files only on all five predicates |
| mirror | `wow-learning/snapshot/gaps.json` | the committed view of the open gap issues plus the captures behind them — the database a tokenless CI run can read |
| reconciler | `testing/learning_gate.py` | fails when the mirror and the open issues disagree; `--live` is the half that needs `gh` |

The five predicates stand between a record and a card, and they are all-or-nothing:

1. **reproducible** — seen on two hosts, or the closure names a corpus case that
   already demands the gap.
2. **classified** — one verdict from the producer's own set, cited to a URL that
   was actually fetched.
3. **evidenced** — every URL has a stored capture whose digest and stamp match,
   and any quoted line hashes to a line that capture contained.
4. **deduped** — no open issue already carries the key.
5. **closable** — the closure names a case (`build`), a signal (`repair`) or a
   reason code (`refuse`).

`null` — unknown — is a refusal, not a pass. A record that fails any one is
**record-only**: the promoter prints the predicate that stopped it and files
nothing, and it never edits the record to make a predicate come true. That is
deliberate. The failure mode this loop has to survive is promotion on weak
evidence, and the cheapest way to survive it is to make weak evidence produce
text instead of an issue.

## Status

This is the part of a plan that usually lies, so each line below is paired with
the command that re-checks it.

### Built and merged

Shipped in #99: the record schema and the key derivation, the five predicates,
the label state machine with `gap:stale` and the per-actor and per-key daily
caps, the promoter with fetched-and-digested evidence and its refusal of a
pasted claim, the committed mirror, the reconciler with its `--live` mode, and
the self-tests for all of it. `ci.yml` runs the gate's self-test, the gate and
the promoter canaries.

```bash
python3 wow-learning/ledger.py --self-test
python3 wow-learning/promote.py --self-test
python3 testing/learning_gate.py --self-test && python3 testing/learning_gate.py
```

### Built and merged: the repair table

`wow-learning/repairs.json`, `heal.py` and `verify.py` are on main, so the
`closable` predicate's `repair` arm resolves a real signal instead of treating
every recorded repair as "unknown". It landed as #137 in the private archive, a
re-cut of #105; #105 itself is closed unmerged because its base (`0085b29`)
failed `chat_gates` case `timeline-page` on its own, and the public snapshot
carries the landed table, not the branch.

```bash
ls wow-learning/repairs.json                    # the signal -> script table
python3 wow-learning/heal.py --check-table      # every action and verify names a script that exists
python3 testing/learning_gate.py                # PASS repairs
```

### Not built: the notice side

**Nothing in the tree emits a gap candidate.** There is no code in `wow-site/`
that hands a 404, a menu dead end or a refusal to `promote.py`, and nothing
outside the module produces a `--detections` file. `promote.py` is a door with
no knocker.

The mirror says the same thing in its own words:

```bash
python3 -c "import json; print(json.load(open('wow-learning/snapshot/gaps.json'))['issues'])"
# []
grep -rn "detections" --include=*.py . | grep -v '^./wow-learning/'
# (no output: no producer anywhere in the tree)
```

So the loop's intake exists and nothing feeds it. Everything downstream of the
detection — keying, predicates, caps, filing, mirror, reconciliation — is built
and green against fixtures; the first half, the noticing, is the half that is
not wired. Read the module as a machine waiting on its sensor, not as a working
loop.

### What is missing, in order

1. **The first producer.** A 404 is the cheapest honest signal there is: the
   request knows the id it was asked for, and the page already names what was
   missing instead of drawing an empty shell. What the site does not do is turn
   that miss into a record and hand it to the promoter. The classification
   ladder that says *why* the page did not draw it is not on main either, and it
   is not arriving from the branch written for it: PR #98
   (`chat/miss-classify`, private archive) is **closed, not merged**, because
   its 14 files are wired into `wow-chat/server.py` and `wow-chat/view.py` as
   they stood before the site's folder became `wow-site/` and both files were
   rewritten around them — the branch shares no commit with this tree, so there
   is nothing to merge. The branch is kept as the source rather than deleted,
   and the re-cut belongs to the producer card `t_57b8af23`: the emitting code
   lives in `wow-site/` and ends at `promote.py`, and until it exists nothing
   else in this list matters.
2. **The other two producers.** `menu` (a search that lands on a choice no page
   answers) and `refusal` (a recorded reason code that a visitor actually hit).
   Both are smaller than the first and reuse its shape.
3. **The corpus producer last.** `corpus` is the only producer whose signal is a
   file rather than a visitor, and it belongs after the loop has been seen
   working on the live one.

## Non-goals

These are not "later". They are refused, and a card that proposes one is
proposing a different product.

- **No AI in the loop.** The existing gates and routes notice; the promoter
  decides; a human writes the case. There is no model in the notice, the
  decision or the closure.
- **No scheduler, daemon or cron entry.** The promoter belongs on the existing
  refresh tick and the gate runs from CI — one control plane. A second clock over
  the same work is how the two drift apart.
- **No visitor history.** Cookies only; the site keeps nothing. That is the
  owner's decision, and the recorder work it once implied is closed, not
  deferred.
- **No auto-close, no reaction weighting, no filing from prose.** A gap closes
  when a human says so or the case that produced it goes green. Reaction counts,
  comment counts and player sentences are demand at most, and the schema has no
  field for them.

## How this page is paid for

The rule in this repository is that a claim is paid for three ways: a script
produces it, a recipe documents the run, a gate pins it. This page is held to the
same standard in the only currency it has — its status lines carry the command
that checks them, and a status line that is not true is deleted rather than
softened. A claim here that needs a code change is a card, not an edit.

Two obligations follow, and they bind the next worker as much as this one:

- **Whoever lands the notice side amends this file in the same change.** The
  "not built" section becomes the producer's row, the mirror stops being empty,
  and the re-check commands in that section point at the new signal. A plan that
  keeps saying "not built" after the build is the same lie as one that says
  "built" before it.
- **A new producer is a schema change, and it lands with a canary.** The verdict
  set and the id space for a signal are declared in `ledger.PRODUCERS`, and
  `testing/learning_gate.py` must plant a defect for the new arm before the
  producer is trusted. A producer that cannot be made to fail is a producer that
  cannot be shown to work.

The reconciler is what keeps the rest honest without a token: the mirror in the
checkout is the record CI can prove, and `--live` is the check that the record
still matches GitHub. In that order — offline first, live when a token exists —
the loop is auditable from a fresh clone, which is the property the whole module
was built for.
