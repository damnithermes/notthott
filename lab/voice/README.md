# lab/voice — the register the comments are written in

The comments on this archive's item, quest and creature pages are fiction, and
until this directory existed the only thing telling them how to sound was the
author's ear. This measures the sound instead: it harvests the archived Wowhead
comments about content the client actually shipped, counts how those comments are
built, and refuses a template that copies one.

```
lab/voice/
  harvest.py         capture the pages, hold them to their era, record provenance
  metrics.py         count the register: length, first person, type, hedging, typos
  echo.py            refuse a template that shares five words with the corpus
  PROVENANCE.md      one six-field row per capture (committed)
  corpus-index.json  per-page counts, dates and hashes (committed)
  register.json      the measured table, as a golden (committed)
  targets.json       which pages, which snapshot, which build (committed)
  corpus/            the captures themselves — gitignored, never served
```

## Why a corpus at all

The owner asked whether harvesting more comments would make the templates feel
real. Volume was never the gap: `wow-site/data/comments/item.json` carried
twenty-seven templates and `quest.json` a comparable set, and both were written
as epigrams — "The effect is the whole item. The rest is a handle for the
effect." No player has typed that sentence. What the templates lacked was a
register and a number: how long a real comment runs, how often it says *I*, how
often it names the other person in the thread, and how much it leans on *really*
and `tbh`. Those are countable, so this counts them.

## Where the comments come from

Wowhead serves this host a 403, so the pages are read from the Internet Archive's
own byte replay (`/web/<snapshot>id_/http://www.wowhead.com/?item=<id>`), at the
last snapshot taken before 2007-02-15. The comments are not in the rendered
markup: each page carries a JavaScript array, `var lv_comments = [...]`, with the
author, the body, the date and the rating of every comment it showed.
`harvest.py` parses that array; `html`, `json`, `sqlite3` and `urllib` are the
whole dependency list.

Two windows keep the sample honest, and both are named in the code:

- **The page must exist in `1.60.1.71139`.** Target ids are read out of the
  build's own tables — `client_items.sqlite3` for items and the Forever server's
  `quests.json` for quests and their givers. A checkout without those tables
  refuses with a named gap instead of harvesting whatever ids the archive
  happens to hold.
- **The comment must be written inside the page's era.** The site opened in
  2006-06 and the window closes at 2007-12-31, the last year the vanilla pages
  were the pages people wrote on. A comment dated outside
  `2006-06-01..2007-12-31` is not evidence about how people wrote about this
  content, so it is dropped. `metrics.py` prints the first and last date it
  actually measured. Ten to twenty a page is the target; a page that cannot
  reach ten is skipped, not padded — an archived 2006 page often holds four.

Ten to twenty comments per page, forty pages across items, quests and NPCs, and
the page is kept whole: the capture is the archived HTML, so the hash in `PROVENANCE.md` covers
the bytes the comments were read from.

## Provenance, reused

The six fields are `lab/design/reference/PROVENANCE.md`'s fields — source URL,
captured at, wayback snapshot id, sha256, archivist, file — and the parser and
the hash check are `testing/design_reference.py`'s functions, imported with a
`corpus/` prefix rather than copied. `harvest.py --verify` refuses a capture with
no row, a capture whose sha256 disagrees with its row, a row that names nothing
in `corpus/`, and a target whose capture is missing, each by name.

The corpus is analysis-only. It is gitignored, not linked from any page, not
copied into `wow-site/static/`, and not served. What the repository carries is
the arithmetic: counts, dates, hashes, and the register table.

## The register gate

`echo.py` builds every five-word run in the corpus and refuses any template that
shares one, by name `corpus-echo`, printing the template id, the page and a
fingerprint of the run — not the run itself, because the words are somebody
else's. A template that says the same kind of thing in its own words passes: the
gate compares sequences, not meanings. `--self-test` proves both cases, plus the
four-word coincidence that must not be accused.

Its `--check` path runs `harvest.py --verify` first (so provenance is a
precondition of the anti-plagiarism check) and `testing/claims.py` after (so a
lineage sentence without an artefact cannot ship beside the corpus).

## Reproducing it

```bash
python3 lab/voice/harvest.py --select --kind item --want 20   # probe, record targets
python3 lab/voice/harvest.py --select --kind quest --want 10
python3 lab/voice/harvest.py --select --kind npc --want 10
python3 lab/voice/harvest.py --harvest                        # capture, hash, record
python3 lab/voice/harvest.py --verify
python3 lab/voice/metrics.py                                  # the table
python3 lab/voice/metrics.py --replay lab/voice/register.json
python3 lab/voice/echo.py                                     # the gate
```

A re-harvest needs the build's tables and network. A checkout without either can
still run `--verify` against a corpus copied in, and can always run
`metrics.py --replay`, `echo.py --self-test` and `echo.py`'s template check,
because `targets.json`, `PROVENANCE.md`, `corpus-index.json` and `register.json`
are committed.

Run it with a system interpreter: this host's Hermes venv has no outbound egress
for `urllib`, so the harvest runs under `/usr/bin/python3`. The metric, echo and
verify paths need no network and run anywhere.
