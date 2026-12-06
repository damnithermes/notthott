# The timeline the comments speak from

The Moonbrook Archive is fiction, but its years are not free. A comment sits on
a real page, and the year it names has to be true of that page: a reader who
opens a quest that shipped in 2004 should not be told somebody accepted it in
2007, and a reader who opens content Forever added should not be told it has
been there since launch.

So the archive speaks from two eras and, where it cannot tell which, from none.

| era | years | what it covers |
|---|---|---|
| client | 2004-2006 | content the 2004 game shipped, and the patches that followed it |
| forever | 2026 | content Forever added, anchored to the server's own founding |
| unpinned | none | rows whose origin the data cannot place |

## The fact is a window, not a flag

A boolean is not enough, because the client era is a span. A launch item is
late 2004, a Molten Core item is 2005, a Naxxramas item is 2006, and the data
rarely says which patch a row arrived in. The fact is therefore
`era_window` = `{"from": 2004, "to": 2006}` or `{"from": 2026, "to": 2026}`,
and it is absent when the row cannot be placed.

`wow-site/data/world.json` owns the two windows and the phrase a template
interpolates. A page also publishes `era_year` only when the window is a single
year (2026 today); a client-era page publishes `era_phrase` and the window and
never a year, because the data pins the era and not the patch. A precise year
where only the span is known would be the same invention as "2007", one step
smaller.

## The rule, and the evidence for each tier

The rule lives once, in `wow-site/comments.py` (`_era_name`), and reads the
page's own row: its `source_db` and its id. The counts below are from the live
read model on 2026-12-05.

**Quests** (`r_quests`, 6,142 rows):

- `source_db` is `wow_forever.db`: the row is in the client's own DB2 export.
  4,244 rows, every id under 10,000. **Client era.**
- `source_db` is `quests.json` (the pfQuest / Questie merge) and the id is
  under 10,000: the vanilla quest-id space, 78 rows with ids 1-9,556.
  **Client era.**
- `source_db` is `quests.json` and the id is 90,000 or more: the merge's custom
  range, 1,492 rows all in 90,000-100,000, none of them in the client export,
  zones the 2004 game never had (*Bloodmaster's Ring*, 94,964, Riverglades).
  **Forever.**
- anything else: the merge's 328 rows between 10,000 and 90,000, seasonal ids
  such as Winter Veil's *A Special Gift* (60,870) and Love is in the Air's
  *Hearts of the Lovers* (65,593). **No era.**

**Items** (`r_items`, 32,011 rows):

- id under 30,000: the vanilla item-id space, 17,837 rows (Thunderfury is
  19,019). **Client era.**
- id 200,000 or more: 14,089 rows Forever added. **Forever.**
- between: 85 rows (Sinister Squashling, 33,154; the WotLK winter clothes).
  **No era.**

The KB's `wowhead` column is a Forever link on all 32,011 item rows, so it
cannot discriminate one era from the other and the rule does not consult it.

## Where the boundary is honest about itself

Ids are not dates, and the document says so rather than picking a tidy cut-off:

- a high id is evidence of a Forever addition;
- a low id only places a row in the id space an era used. It does not prove the
  row shipped in 2004, which is why a client-era comment carries a range;
- the middle bands belong to neither era, so the page carries no year at all.

## How the templates stay honest

`wow-site/data/comments/item.json` and `wow-site/data/comments/quest.json`
interpolate `{era_year}` or `{era_phrase}`. A template that spells a four-digit
year is refused when the file is read, by name (`era-literal`), so a copy-paste
cannot bring "2007" back. A page's era templates are eligible only when the
page supplies the era facts, so an unpinnable page never selects an era-bearing
line; and the last comment on a pinned page is drawn from an era template, so
the line is present rather than occasional.

At render, every four-digit year in the comment text must fall inside the
page's own window (`era-window`). `testing/site_gates.py`'s `comment-era` case
holds all three outcomes against rendered HTML, plus a planted template with a
literal year and three canaries that switch each tier off in turn.
