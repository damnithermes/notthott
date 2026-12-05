# The torture probe — first run

`testing/torture_probe.py` asks the deployed beta the 63 questions in
`testing/fixtures/question-corpus/questions.json` (real forum posts, each with
its source URL) and records four outcomes rather than one.

## Baseline, 2026-12-05T20:47:11+00:00

```
answered   4/63   (6%)
refused   58/63   the ask door offered its menu
searched   1/63   fell through to the search page
```

By family, answered/total:

```
item-source   0/10     economy      0/9      state        0/8
route         1/12     quest-chain  1/12     profession   1/7     character 1/5
```

The four that answered: A03 and C04 and G05 (all through `/plan/leveling`) and
E07 (`/professions/...`).

## What the 58 refusals say

Almost all of them are the matcher reporting that it could not read the line at
all:

```
Nothing here reads "i just hit level 50 ..."
Nothing here reads "im level 20, did a bunch of westfall stuff, but i ..."
Nothing here reads "how can i find quests when i am for example in loc ..."
```

Four are different, and more interesting — the intent matched and the slot did
not:

```
That reads as leveling chain, "what next at 43", but it needs Level.
```

## The finding, and why this is not a list of 58 bugs

The corpus is forum **prose**; the ask door takes a **line**. A paragraph written
for a thread is not what someone types into the box, so the 6% measures the
register gap, not 58 defects. Two readings are possible and they are a decision,
not a bug fix:

1. **Prose is in scope** — the door should peel a paragraph down to an intent
   the way it already peels scaffolding. That is a feature, not a fix.
2. **Prose is out of scope** — the realistic probe set is a *transformed* one:
   each quote rewritten into the line a player would type, with the mapping
   recorded, and the frozen corpus measures that register.

Either way the number to beat is 4/63 on prose and whatever the transformed set
scores, and the loop should say which register it is scoring. `t_002bfa93` owns
that question.

## Findings are defects, not rows

The ledger is keyed by a defect identity, not by the corpus row, so a repeat
failure is a sighting on the same defect. The 58 refusals re-key to two defects:

```
ask:unrouted#unreadable            54   "Nothing here reads …"
ask:leveling#slot-missing:level     4   "That reads as leveling chain … but it needs Level"
```

plus the one fall-through to search (`ask:unrouted#no-route`) and the leveling
answer's own `data-refusal="quest_state_required"` (three answered probes, one
defect). The keys, the classifier table and the state machine are in
[`IDENTITY.md`](IDENTITY.md). Where the ledger lives, who may move a row, how a
finding becomes a card and what the gate refuses are in [`LEDGER.md`](LEDGER.md).

## Running it

```
python3 testing/torture_probe.py --base http://10.0.1.104:8080
python3 testing/torture_probe.py --self-test
python3 testing/torture_probe.py --verify
python3 testing/torture_probe.py --migrate --base http://10.0.1.104:8080
```

`--migrate` re-runs the corpus and re-keys a v1 ledger; it refuses if the beta
no longer reproduces the committed outcome counts, so the 4/63 baseline cannot
move silently. `--verify` is the ledger's own gate: shape, arithmetic, key
grammar, sightings and states.

Exit 1 when the site does not answer, and the ledger records the skip without
moving the cadence.

