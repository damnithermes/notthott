# search-ranking corpus

`cases.json` asks the question a player asks of the search box: does the top hit
answer what I typed? `testing/search_eval.py` runs it against
`testing/fixtures/chat-read-model/read.db` and prints one PASS/FAIL line per
case.

```bash
python3 testing/search_eval.py              # exit 0 always; a miss is printed
python3 testing/search_eval.py --strict     # exit 1 when any case misses
python3 testing/search_eval.py --self-test  # every expectation, corrupted, must miss
```

The corpus is a spec, not a snapshot of today's output. `rule` is a closed
vocabulary defined in `search_eval.RULES`, and it must name the tier of
`wow-site/search.py` that should win: exact match, then prefix, then length,
then name, then id.

| rule | what it asserts |
|---|---|
| `exact-match-first` | the whole query is a name; nothing longer or merely containing it comes first |
| `prefix-before-contains` | a name starting with the term beats a name that only contains it, even a shorter one |
| `prefix-then-length` | both are prefixes; the shorter name sorts first |
| `length-then-name` | neither is a prefix; length decides, then `NOCASE` name |
| `contains-match` | the term sits inside the name and no better tier applies |
| `no-guess` | a misspelling returns nothing; the ranking does not reach for a nearby name |
| `no-cross-kind-guess` | an entity named in another record (a quest's turn-in NPC) does not surface through a field the name index does not hold |
| `below-minimum-term` | fewer than `MIN_TERM` (3) characters is not a search |
| `empty-query` | an empty or whitespace-only box is not a search |
| `id-typed-directly` | a numeric id typed into the box finds that row, and the id row leads its kind |

## What the committed fixture can and cannot cover

The read model holds 7 items, 3 quests and 4 NPCs, all synthetic. It covers an
exact item name, a name prefix, two Thunderfury variants for exact-before-longer,
quest-internal prefix-then-length, contains-then-length, and the same word
(`Ardent`) topping both the item and the quest list.

Two of the cases the card asked for are weaker than the card intended, and this
is where the record for that is kept:

- **A quest name sharing words with an NPC name.** No such pair exists. The only
  word any quest name shares with any NPC name is `the` (`The Ardent Errand` /
  `Morgaine the Sly`), which is an article, not a name. The closest real case is
  the *record* relation: `The Ardent Errand` is given by `Brontus`, and the
  corpus asserts both halves — `Brontus` tops the NPC list, and the quest list
  stays empty for `Brontus` because the quest index holds names only. A literal
  quest/NPC collision needs two new fixture rows, and the fixture README says a
  fixture change is a gate change with a PR that says why.
- **A numeric id typed directly.** Covered since the id tier landed:
  `19019` (an item), `117` (a three-digit item id), and `868` twice — item 868
  "Ardent Custodian" and quest 868 "The Ardent Errand". Nothing in the name index
  has a token for a number, so the id path is its own tier: a pure-ASCII number
  of at least `MIN_TERM` characters is resolved against `r_items`, `r_quests` and
  `r_npcs` by id, and that row is prepended to its kind's list ahead of every
  name hit. A two-digit number is still refused as short.

## The id decision: what a shared id does

`868` is both an item and a quest in the committed read model. The ranking
resolves an id once per kind and never across kinds, so both lists get their row
and each row leads its own list. The page shows both; no code path picks a kind
for the player, and the `shared-id-item` / `shared-id-quest` cases pin both
halves. A number that names no row falls through to the name tiers, so `19019`
in an item name would still be found by text.

## Adding a case

1. Pick a query a player would type, not one the fixture makes easy.
2. Name the tier that should put the expected hit on top, from the table above.
3. Write `why` as the argument for the expectation. If the case misses, the
   argument is what gets re-argued — fix the expectation with the `why` intact,
   or leave the case red and open a card. Never delete a case to raise the count.
