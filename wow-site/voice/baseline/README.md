# The comment baseline

`voice/lexicon.json` says a Warrior types "threat" and a Rogue types "oh".
Those words are not guessed: they were counted out of the player comments on
the item the owner read, `/item/19019`. This directory is how that count is
made, and why the text it is made from is not in this repository.

## The route

Wowhead serves this host a 403 to a plain request and to a headless browser, so
the page is read through Firecrawl with the enhanced proxy, raw HTML, no cache:

```
firecrawl_scrape
  url:     https://www.wowhead.com/item=19019/thunderfury-blessed-blade-of-the-windseeker
           https://www.wowhead.com/classic/item=19019/thunderfury-blessed-blade-of-the-windseeker
  formats: ["rawHtml"]
  proxy:   "enhanced"
  maxAge:  0
```

The comments are not in the rendered markup; they are a JavaScript array the
page carries (`var lv_comments0 = [...]`), which is why an extractor that reads
the DOM finds nothing and one that reads the page source finds 432 comments.

Read 2026-12-05: **432** on the retail page, **297** on the Classic page. A
re-read the same evening returned 298 Classic comments, because a comment list
grows. The counts in `lexicon.json` are from the 432/297 read.

## Why the text is not committed

Those comments are other people's writing, and there are 890 KB of them. This
repository is public and AGPL-3.0; shipping a user comment list verbatim is a
redistribution nobody asked for and a file that would go stale on every page
load. What is committed is the **count**, the method that produces it, and the
sentence describing where it came from.

## The count

```bash
# 1. Save both pages (the route above), then extract their bodies:
python3 wow-site/voice/baseline/extract.py comments --page retail.html --out /tmp/19019-retail.json
python3 wow-site/voice/baseline/extract.py comments --page classic.html --out /tmp/19019-classic.json

# 2. Recount the lexicon against them (prints the table, changes nothing):
python3 wow-site/voice/baseline/extract.py evidence \
    --retail /tmp/19019-retail.json --classic /tmp/19019-classic.json

# 3. Accept it, deliberately:
python3 wow-site/voice/baseline/extract.py evidence ... --write
```

The rule, so two runs cannot disagree: a token's count is the number of
comments whose casefolded body contains it **as a whole word**. "drops" is not
evidence for "drop"; a comment that says "drop" twice still counts once. No
clock, no network, no model: `extract.py` reads two saved files and arithmetic.

A token that appears in neither list is not deleted from the lexicon. It carries
`carried_by` instead: the vendored upstream terminology corpus
(`voice/upstream/data/rag/wow_classes_factions.json`) or `brief` for the four
words the card names that comments from 2006-2012 never used (`tbh`, `ez`,
`lfm`, `offspec`). That distinction is the point of the file — a word nobody
typed and a word everybody typed look identical in a list, and only the fare
tells them apart.
