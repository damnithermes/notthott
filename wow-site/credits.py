"""credits.py — the credit ledger, projected once at build time.

`ATTRIBUTION.md` is the one source of truth for who this site owes, and `/thanks`
is its human face. The page cannot read that file: the ledger sits at the
repository root, a request must open nothing it did not commit, and a markdown
table parsed per request would put the ledger's formatting on the page's critical
path. So the build reads it once and writes `data/credits.json`, which is
committed. The request path reads that projection and nothing else.

Nothing here is hand-maintained beside the ledger: a section is a column of the
ledger's own rows, and the order of a section is the order the rows appear in the
file. Editing the projection by hand is the defect `--check` exists to catch —
`testing/site_gates.py` runs it, so a ledger edit that forgets the rebuild is a
red gate rather than a page that quietly disagrees with the file it claims to
render.

Run:

    python3 wow-site/credits.py --check     # projection matches the ledger
    python3 wow-site/credits.py --write     # rebuild it (a deliberate ledger change)
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parent
LEDGER = MODULE_DIR.parent / "ATTRIBUTION.md"
PROJECTION = MODULE_DIR / "data" / "credits.json"

INLINE_TICKS = re.compile(r"`([^`\n]+)`")

SCHEMA = "notthott-credits/1"
SOURCE = "ATTRIBUTION.md"

# The page's sections, in the order it shows them. The ledger column may also say
# `ledger`: a credit recorded here and deliberately not shown on the page.
SECTIONS = ("data", "tools", "design")
LEDGER_ONLY = "ledger"
GROUPS = SECTIONS + (LEDGER_ONLY,)

USES = "what this project uses"
LEARNED = "what this project learned from"
LISTS = ((USES, "uses"), (LEARNED, "learned"))


class LedgerError(ValueError):
    """A row the page cannot be built from, named by its thing."""


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_rule(cells):
    return all(cell and set(cell) <= set("-: ") for cell in cells)


def table_rows(text, heading):
    """The data rows of the first table under `heading`, in file order.

    The header row is returned too, so a caller can name the columns it read;
    the rule under it (`|---|---|`) is dropped. A heading anywhere above the
    table starts the search, so `##` and `###` are the same to this reader —
    the ledger's shape is the gate's business, not the parser's.
    """
    rows, inside = [], False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            inside = heading in stripped.lower()
            continue
        if not inside or not stripped.startswith("|"):
            continue
        cells = _cells(stripped)
        if _is_rule(cells):
            continue
        rows.append(cells)
    return rows


def _plain(cell):
    """A ledger cell as the page shows it: code ticks and emphasis removed."""
    text = cell.strip()
    while len(text) > 1 and text[0] == text[-1] and text[0] in "`*_":
        text = text[1:-1].strip()
    # A tick pair inside a sentence is formatting too. `— `path/to/NOTICE.md``
    # is how the ledger names a file a person can open; the page shows the path,
    # not the markdown that pointed at it.
    return INLINE_TICKS.sub(r"\1", text)


def _link(cell, thing):
    """(href, text) from a link cell: one bare URL or one markdown link."""
    text = cell.strip()
    if text.startswith("["):
        closing = text.find("](")
        if closing > 0 and text.endswith(")"):
            label, href = text[1:closing].strip(), text[closing + 2:-1].strip()
            if href.startswith(("http://", "https://")) and " " not in href:
                return href, _plain(label)
    if text.startswith(("http://", "https://")) and " " not in text:
        return text, ""
    raise LedgerError(
        f"{thing!r}: the link cell {cell!r} is not one http(s) URL or one "
        f"markdown link; the page needs exactly one link per row")


def _row(cells, list_name):
    if len(cells) != 5:
        raise LedgerError(
            f"{cells[0] if cells else '?'}: {len(cells)} cell(s); a credit row is "
            f"five — thing, link, terms, where, page section")
    name, link, note, where, group = (_plain(cells[0]), cells[1], _plain(cells[2]),
                                     _plain(cells[3]), cells[4].strip().strip("`"))
    if not name or not note or not where:
        raise LedgerError(f"{cells[0]!r}: a row with an empty cell")
    if group not in GROUPS:
        raise LedgerError(
            f"{name!r}: {group!r} is not a page section; use one of "
            f"{', '.join(GROUPS)}")
    href, label = _link(link, name)
    return {"name": name, "href": href, "link_text": label, "note": note,
            "where": where, "list": list_name, "section": group}


def build(text, source=SOURCE):
    """The projection document for a ledger's text. Pure: same text, same bytes."""
    sections = {name: [] for name in SECTIONS}
    not_shown = []
    for heading, list_name in LISTS:
        rows = table_rows(text, heading)
        if not rows:
            raise LedgerError(f"{source}: no table under {heading!r}")
        for cells in rows[1:]:
            row = _row(cells, list_name)
            if row["section"] == LEDGER_ONLY:
                not_shown.append(row["name"])
            else:
                sections[row["section"]].append(row)
    empty = [name for name, rows in sections.items() if not rows]
    if empty:
        raise LedgerError(
            f"{source}: no row is assigned to the page section(s) "
            f"{', '.join(empty)}; the thanks page would draw an empty heading")
    return {
        "schema": SCHEMA,
        "source": source,
        "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "sections": sections,
        "not_shown": not_shown,
    }


def projection_text(document):
    """The committed bytes of a projection: fixed layout, no clock, UTF-8."""
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def build_text(text):
    return projection_text(build(text))


def load(path=None):
    """The committed projection, as the page reads it. Never the ledger."""
    source = Path(path) if path is not None else PROJECTION
    document = json.loads(source.read_text(encoding="utf-8"))
    if document.get("schema") != SCHEMA:
        raise ValueError(f"{source}: not a {SCHEMA} projection")
    return document


def check(path=None, ledger=None):
    """(ok, message): the committed projection against the ledger as it is now."""
    projection = Path(path) if path is not None else PROJECTION
    ledger_path = Path(ledger) if ledger is not None else LEDGER
    text = ledger_path.read_text(encoding="utf-8")
    expected = build_text(text)
    if not projection.is_file():
        return False, f"no projection at {projection}; run credits.py --write"
    committed = projection.read_text(encoding="utf-8")
    if committed == expected:
        return True, f"projection matches {ledger_path.name} ({len(text)} B)"
    document = json.loads(committed) if committed.strip() else {}
    stale = (document.get("source_sha256") !=
             hashlib.sha256(text.encode("utf-8")).hexdigest())
    return False, ("the projection is stale" if stale
                   else "the projection does not match what the ledger builds") + \
        f"; run python3 wow-site/credits.py --write"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--write" in argv:
        text = LEDGER.read_text(encoding="utf-8")
        PROJECTION.parent.mkdir(parents=True, exist_ok=True)
        PROJECTION.write_text(build_text(text), encoding="utf-8")
        rows = sum(len(rows) for rows in build(text)["sections"].values())
        print(f"wrote {PROJECTION} ({rows} rows)")
        return 0
    ok, message = check()
    print(("PASS - " if ok else "FAIL - ") + message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
