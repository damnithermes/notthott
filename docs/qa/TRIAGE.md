# Triage: which parked cards the loop may pick up

The triage column is a parking lot, not a queue. A card lands there as a one-liner
and nothing asks *may this be picked up yet?* — so the answer defaults to "none",
decided by nobody, and when a worker does take one it can be a card whose premise
is gone or whose subject another card already owns.

`testing/triage.py` asks the question per card and prints the verdict with the
evidence for it:

```
python3 testing/triage.py                 # verdicts for the live pile
python3 testing/triage.py --promote --budget
python3 testing/triage.py --json          # the same document, machine-readable
python3 testing/triage.py --self-test     # planted cards, each refusal named
python3 testing/triage.py --replay testing/fixtures/triage/cases.json
python3 testing/triage.py --check-bindings
```

It promotes **only** through `hermes kanban specify`, which is the native path.
It never writes a status: the board is opened read-only and the source is scanned
for the statement that would change one.

## The four refusals

Precedence is fixed, and printed in the header of every run: a card that is both a
duplicate and over budget is a duplicate, because merging is the cheaper answer.

| code | refused when | evidence the line carries |
|---|---|---|
| `premise-missing` | a path in `Data:` or `Owns:` does not exist on this host, a path in `Owns:` is not marked `(new)`, or a `t_xxxxxxxx` the body names is not on the board | the path or id, and which field named it |
| `duplicate-of` | an older open card owns an overlapping `Owns:` path, or at least `JACCARD` (0.60) of the title's significant words are shared | the incumbent's id, and the path or the score |
| `owner-gated` | the body says a decision is outstanding — `awaiting`, `owner decides`, `needs a ruling`, `Needs you first`, `## Open questions`, or the same fact in this board's own words (`owner decision`, `owner's switch`, `owner's call`, `owner applies`, `needs a decision`) | the line number and the phrase |
| `over-budget` | the measured budget is spent | the arithmetic that produced it, and how many cards are ahead |

Three details that decide whether a check bites the right way:

- **A marker inside backticks or a fenced block is not a marker.** A card that
  *describes* this rule quotes every phrase in it, and is not waiting on a person.
- **A bare `view.py` is a name, not a place.** Only a qualified path — one with a
  directory, an absolute prefix or a `~` — can be refused for not existing; an
  unqualified name is printed as a note, because guessing its directory would park
  a good card.
- **A path under a created directory is created.** The pile writes the module once
  as `(new)` and then lists the files inside it.

Two of the four kinds of premise a card can name are resolved mechanically: paths
and card ids. A route or a table named in prose is **not**, because a false match
there parks a good card, which is the expensive direction to be wrong. That limit
is stated here rather than discovered by the first person who trusts the check.

An id inside a fenced block is a quotation, not a dependency: a card that shows
the shape of the rule (`t_deadbeef was refused by premise-missing`) is not asking
for that card to exist. An inline backticked id still counts — that is how a card
names a card it waits on.

## The budget

Promotion is capped by measured drain, not by appetite:

```
arrivals    = tasks created inside the trailing window   (tasks.created_at)
completions = distinct tasks finished inside it          (task_events, kind=completed)
specified   = promotions already made inside it          (task_events, kind=specified)

window budget = completions - arrivals          # integer, may be negative
measured      = max(0, window budget - specified)
allowed       = min(measured, cap)              # a cap can only lower it
```

The window is `WINDOW_HOURS` in the script (3.0), printed by every run. On the
night this shipped the board read **21 arrivals (7.0/h) against 14 completions
(4.7/h) over 3.0 h**, a window budget of **-7**, so `allowed` was 0 and the run
promoted nothing. That is the check working: the failure being prevented is
saturation, not idleness, and a card the budget cannot cover says which arithmetic
stopped it.

The budget is a hard cap even when the arithmetic is positive. `--max N` exists to
run the weekly hygiene job once, capped; it can only lower the measured number.

Within the budget, a card whose `Owns:` touches a file an open pull request is
already editing goes **last** — that is the collision this board actually pays for,
and it is the one ordering rule the tool applies beyond oldest-first.

## What it may not do

1. **No daemon and no timer.** It is run when asked, or by the weekly hygiene job
   once, capped. A second scheduler that promotes cards is the control plane this
   repository has already refused.
2. **No status written.** `hermes kanban specify` is the only promote path, so a
   card the native path cannot specify cannot be promoted here either. The source
   scan and the read-only connection are how that is checked rather than promised.
3. **No "promote everything that passes".** The budget is a hard cap even when it
   is positive, because the failure being prevented is saturation.

## What the run does not decide

It does not write the spec — `specify` does, with the model it is configured with.
It does not merge duplicates; it names the incumbent so a person can. It does not
close a card. Every refusal is a parking space with a reason attached, and the
reason is what a later run — or a person — acts on.

## Gates

`--self-test` plants each refusal and the near miss beside it (a path marked
`(new)`, a quoted marker, a distinct title on the same verb), so a rule that stops
biting and a rule that bites too wide both go red. It also proves the clean card
promotes through a stub of the native command and that the fixture board is
byte-identical afterwards. `--replay` pins the seven fixture cases field by field
from `testing/fixtures/triage/cases.json`, written from the rules by hand.
`--check-bindings` appends a sentinel to each declared read and requires the
answer to move. Exit codes: 0 ran and promoted nothing, 1 promoted at least one,
2 usage or a named gap, 3 a failed gate.
