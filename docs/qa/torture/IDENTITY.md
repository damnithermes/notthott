# Finding identity

`testing/torture_probe.py` asks the beta the 63 questions in the corpus and
writes `docs/qa/torture/ledger.json`. A finding has **two** identities, because a
question and a defect are different objects:

| Key | Names | Derived from | Changes when |
|---|---|---|---|
| `probe_key` | the question that was asked | the corpus row's `id` (`A01`) | never, for that row |
| `question_hash` | the wording, for change detection | `sha256(question)[:16]` | the quote changes |
| `defect_key` | what the site did | the response alone | the site's behaviour changes |

Joining on `defect_key` is what turns a repeat failure into a sighting instead
of a new row. Joining on `probe_key` is what keeps a reordered corpus and a
re-punctuated quote from rewriting history.

## `probe_key` is the corpus id, not a hash

An earlier scheme hashed the normalised question. That is wrong for two
reasons: `"Where do I go?"` and `"Where do I go."` normalise to one hash and
would collapse two corpus probes into one, breaking the 63-row ledger; and a
reworded quote would silently become a different probe, losing its history.

`probe_key` is therefore the corpus `id`, asserted unique at load. It is
opaque: a probe may be reworded and keep its key. `question_hash` records the
text that was actually asked, so a reworded probe is visible in the diff without
becoming a new probe. Never join on the hash.

## `defect_key` grammar

```
ask:<subject>#<symptom>[:<facet>]
answer:<subject>#<symptom>[:<facet>]
http:<status-class>:<route>
```

- **surface** — where the failure lives: the ask door's routing (`ask`), the
  answer page's content (`answer`), or the transport (`http`).
- **subject** — the thing the door says it was doing. For `ask` and `answer`
  this is the capability slug from the door's own words (`leveling`,
  `profession-gold`, `unrouted`), never the corpus intent: the corpus label is
  the question writer's expectation, and using it would split one parser bug
  across the corpus's own vocabulary. For `http` it is the status class
  (`5xx`, `404`, `4xx`, `200`).
- **symptom** — what went wrong: `no-route`, `unreadable`, `slot-missing`,
  `ambiguous`, `reason`, `wrong-kind`.
- **facet** — the value that distinguishes two defects of the same shape: the
  missing slot (`level`), the reason code (`quest-state-required`), the entity
  kind that was returned (`item`), or the served route (`leveling`).

The subject is never empty. A null subject would put every future bug behind one
key; `unrouted` is a real observation — the door's notice says it read nothing —
not a placeholder for "unknown".

`defect_key` never contains the corpus `id` or the question text. `--verify`
asserts both, for every row.

### Frozen alias maps

The door names its capability in prose (`leveling chain, "what next at 43"`).
`CAPABILITY_SLUGS` and `ROUTE_SLUGS` in the probe map that prose to the slugs
above. The maps are **frozen**: a renamed capability gets an alias added to the
map, never a new key, because a copy change is not a new defect. An unknown
string falls back to a deterministic slug so the miss is visible in the ledger
rather than crash the run.

This prose-reading is the fragile part. `t_48eb19ae` puts a machine reason on
the page (`data-reason`, `X-Ask-Reason`); when that lands, the facet is read
from the attribute and the prose maps become a fallback instead of the source.

A route facet comes only from that frozen title vocabulary. An unknown title is
`unknown`, never a slug of its own prose: a search title already carries the
question, and a reflected title on an error page must not be able to put
question text inside a key.

## Classifier (v0)

The classifier is deliberately mechanical, and it returns a **list**: one
response can evidence several orthogonal defects. A03, for example, is an
`answered` leveling page that also carries `data-refusal="quest_state_required"`.

| Observation | `defect_key` |
|---|---|
| `status == 0` (no response) | none — `infra_error`, no sighting |
| `5xx` | `http:5xx:<route>` |
| `404` or a "Not found" page | `http:404:<route>` |
| any other `4xx` | `http:4xx:<route>` |
| HTTP 200, body is not the site | `http:200:<route>` |
| fell through to search | `ask:unrouted#no-route` |
| refusal: `Nothing here reads …` | `ask:unrouted#unreadable` |
| refusal: `That reads as <cap>, but it needs <fields>` | `ask:<cap>#slot-missing:<fields>` |
| refusal: `… fits more than one answer` | `ask:multi#ambiguous` |
| answer page with `data-refusal="<code>"` | `answer:<route>#reason:<code>` |
| answer names an entity of the wrong kind | `answer:<route>#wrong-kind:<got>` |

Facts it does **not** decide:

- an unreachable site is a skip, not a defect, and never writes a sighting;
- an answer with no machine reason and the right entity kind is not a defect,
  even if the prose is imperfect — that needs an oracle, which is a different
  card;
- an answer page whose only refusal is prose (no `data-refusal`) is not keyed;
  there is no stable facet to read until `t_48eb19ae`.

`<fields>` is split on commas and `and`, slugged, de-duplicated and sorted, then
joined with commas: `Level` becomes `level`, `Character, Race, Professions, Realm`
becomes `character,professions,race,realm`.

## The ledger

One row per `defect_key`:

```json
{
  "defect_key": "ask:leveling#slot-missing:level",
  "surface": "ask",
  "subject": "leveling",
  "symptom": "slot-missing",
  "facet": "level",
  "state": "new",
  "first_seen": "2026-12-05T21:01:48+00:00",
  "last_seen": "2026-12-05T21:01:48+00:00",
  "sightings": [
    {"run_id": "ad7302b84cf0bea5",
     "run_at": "2026-12-05T21:01:48+00:00",
     "probe_key": "A04"}
  ],
  "card": null,
  "transitions": []
}
```

- `sightings` dedupe on `(run_id, probe_key)`. A retry of the same run cannot
  double-count, and a probe with two defects in one response writes one sighting
  on each defect.
- `yields` gains one row per completed run: `run_at`, `probes`, `answered`,
  `pass_rate`, `new_classes` (count of first-seen defect keys) and `regressed`.
  A skipped run appends nothing.
- `results` keeps every probe's own row (`probe_key`, `question_hash`,
  `defect_keys`, outcome, detail) so the run is inspectable without replaying
  the site.

## States

```
                 card exists                fix lands              complete run passes
   new ──────► carded ──────► fixed ──────► verified
                                   ▲             │
                                   │             │ sighting
                                   └── regressed ◄
 accepted   (human: known, deliberate refusal; a sighting never moves it)
 orphaned   (complete run: every probe for this defect left the corpus)
```

| Transition | Who moves it | Rule |
|---|---|---|
| `new → carded` | a human, with a card id | the card owns the fix; `card` is set |
| `carded → fixed` | the card's fix landing | recorded when the owner says it landed |
| `fixed → verified` | the next **complete** run | every live probe id the defect has (at least one) ran and none evidenced it |
| `fixed`/`verified → regressed` | a run with a sighting | `transitions[-1].reopen` is `true` and the same `card` is named — reopen it, do not file a new one |
| `regressed → verified` | the next complete run | same rule as `fixed → verified` |
| `* → orphaned` | a complete run | no probe for the defect remains in the corpus |
| `orphaned → regressed`/`new` | a probe returns to the corpus | `regressed` if a card owns it, else `new` |
| `* → accepted` | a human | a known refusal is not a permanent red; sightings are recorded but do not move it |

**`verified` is earned, never inferred from absence.** A run is *complete* only
when it asked every corpus probe, every probe got a response, and no `--limit`
was used. An incomplete run, or one with a timeout, cannot verify or orphan
anything. A defect with zero live probes is `orphaned`, not verified: its old
rows remain as history.

These are the mechanics. Where the ledger lives, who is allowed to make each
transition and what a card must show before it closes is
[`LEDGER.md`](LEDGER.md), which is the authority for those decisions.

## Migration

The v1 ledger stored `detail[:200]`, cut mid-sentence, so re-keying **from it**
would misclassify. The migration rule is: re-run the corpus once against the same
beta, then key the fresh rows.

```bash
python3 testing/torture_probe.py --migrate --base http://10.0.1.104:8080
python3 testing/torture_probe.py --verify
```

`--migrate` refuses to write when the fresh run no longer reproduces the
committed outcome counts; the 4/63 answered baseline must be identical before
and after, otherwise the change altered the measurement rather than the
bookkeeping. The migrated ledger keeps the old `yields` rows and writes the new
run on top.

## Commands

```bash
python3 testing/torture_probe.py --self-test     # identity, classifier, state machine
python3 testing/torture_probe.py --base …        # one run, folded into the ledger
python3 testing/torture_probe.py --verify        # the ledger's own gate
python3 testing/torture_probe.py --migrate …     # v1 rows -> schema 2
```

`--verify` fails on: a wrong schema, probe/outcome arithmetic that disagrees, a
duplicate or missing `probe_key`, a malformed `defect_key`, a defect that names a
corpus id or question, duplicate sightings, a `carded`-or-later state without a
card, a `regressed` without a reopening transition, a `verified` without a
verifying transition, and a result naming a defect row that does not exist.
