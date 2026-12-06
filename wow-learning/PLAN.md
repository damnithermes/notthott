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

Five jobs, six files. The field-level detail — the record schema, the key, the
label state machine, the caps, what the gate refuses — is in `README.md` and is
not repeated here.

| job | file | what it owns |
|---|---|---|
| record | `wow-learning/ledger.py` | the closed schema, the key derivation, the five predicates, the state machine, the caps. No network, no token |
| promoter | `wow-learning/promote.py` | the only writer of gap issues and of the mirror. Fetches each evidence URL itself, decides, files only on all five predicates |
| mirror | `wow-learning/snapshot/gaps.json` | the committed view of the open gap issues plus the captures behind them — the database a tokenless CI run can read |
| reconciler | `testing/learning_gate.py` | fails when the mirror and the open issues disagree; `--live` is the half that needs `gh` |
| producer (404) | `wow-site/miss.py` + `wow-learning/notice.py` | the classification at the page that answered the miss, and the reader that turns the site's log line into a candidate |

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

### Built: the notice side, starting with the 404

The site's named 404 is the first producer, and the choice the card left open is
settled here: **a small reader inside the module's own allowed surface**, not a
queue file appended by the site. The site writes no file at request time
(`wow-site/AGENTS.md`, and the `upload-no-writes` case hashes the tree around a
batch of requests); its whole output is one line on the stderr an operator
already redirects:

```
notthott-miss: <space> <id> <verdict>
```

`wow-site/miss.py` classifies the miss at the page that answered it, because
that page is the only place that holds both stores. `wow-learning/notice.py`
reads that line out of band, dedupes on the id space plus the id, refuses a line
whose id is not shaped like its space, and writes `snapshot/misses.json` — the
queue. `promote.py --detections` consumes the queue and derives the key, the
host count, the stamps and all five predicates itself.

The verdict comes from the closed set in `ledger.PRODUCERS["404"]`, and **this
card owned the classification**: the miss ladder PR #98 (`chat/miss-classify`,
private archive) is **closed, not merged**, because its base predates
`wow-chat` → `wow-site` and shares no commit with this tree — so nothing
upstream had decided it. The ladder is two rungs plus a character case, and it
is short on purpose — each rung names a different repair:

| the miss | verdict | the closure it proposes |
|---|---|---|
| an item the KB cannot name | `recorded_source_gap` | refuse `SOURCE_NOT_RECORDED` |
| an NPC or quest the KB holds and the read model cannot serve | `stale_read_model` | repair `read_model_missing_id` |
| a character slug with no state folder | `dead` | refuse `CHARACTER_STATE_ABSENT` |

Two verdicts are unreachable, and that is stated rather than faked: `bad_shape`
(the router drops an id it cannot parse, and the ledger refuses an empty
subject, so no candidate exists to mis-classify) and `renderer_bug` (every 404
branch re-reads the store the page read, so a drawing fault answers 500 or draws
the wrong page, never this one).

Re-check it:

```bash
python3 wow-site/miss.py --self-test
python3 wow-learning/notice.py --self-test
python3 testing/learning_gate.py --self-test && python3 testing/learning_gate.py
```

The gate owns the end-to-end claim: it starts the real site against the fixture,
asks it for a 404 in each of the four id spaces, and requires the four candidates
to pass the promoter's own capture (a 404 body is evidence for this producer and
only this one) and its decision. A single 404 is **record-only by design** —
`reproducible` needs two hosts or a corpus case — so the first real miss reaches
the ledger's decision and stops at that predicate, naming it.

The mirror is still empty, and that is the contract, not a gap:

```bash
python3 -c "import json; print(json.load(open('wow-learning/snapshot/gaps.json'))['issues'])"
# []
ls wow-learning/snapshot/misses.json   # the queue; written by the reader, never by the site
```

`gaps.json` gains its first row only when a human runs `promote.py --file` over a
queue. The producer writes the queue and nothing else, and the gate fails if the
mirror changes under a run.

### What is missing, in order

1. **The other two producers.** `menu` (a search that lands on a choice no page
   answers) and `refusal` (a recorded reason code that a visitor actually hit).
   Both are smaller than the 404 and reuse its shape: classify where the data is,
   one line to the log, a reader in this module, a queue.
2. **The corpus producer last.** `corpus` is the only producer whose signal is a
   file rather than a visitor, and it belongs after the live loop has been seen
   closing one gap end to end.
3. **A second host, or a corpus case, for a real 404.** Promotion needs
   `reproducible`; today one site produces one context, so the first producer's
   real output is record-only until a second capture or a case names the gap.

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
