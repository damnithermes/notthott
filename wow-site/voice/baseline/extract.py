#!/usr/bin/env python3
"""Read a Wowhead item page's comment list, and count a lexicon against it.

The Moonbrook Archive's vernacular is not invented: `voice/lexicon.json` says
which words a class actually types, and this script is how that claim is
checked. It reads the comment array Wowhead embeds in an item page
(`var lv_comments0 = [...]`) and nothing else — no model, no clock, no network.

Two steps, because the page is somebody else's content and it is not committed:

    # 1. Save the page once, through the documented route (see README.md here).
    #    Both lists: the retail page and the Classic page.
    # 2. Extract the bodies and recount the lexicon.
    python3 wow-site/voice/baseline/extract.py comments \\
        --page retail.html --page classic.html --out /tmp/19019.json
    python3 wow-site/voice/baseline/extract.py evidence \\
        --retail /tmp/19019-retail.json --classic /tmp/19019-classic.json

`evidence` prints the table that `lexicon.json` carries under `evidence`, plus
the tokens no comment list attests, which the generator marks as carried by the
vendored upstream terminology corpus instead.

Counting rule, stated once: a token's count is the number of comments whose
casefolded body matches it as a whole word. A comment that says "drops" is not
evidence for "drop"; a comment that says "drop" twice is one comment, because a
comment list is read for whether real people say a word, not for volume.
"""

import argparse
import json
import re
import sys
import unicodedata

# `var lv_comments0 = [ ... ];` — Wowhead's list, one array per page variant.
_LIST = re.compile(r"var\s+lv_comments\d*\s*=\s*(\[.*?\]);\s*(?:\n|var\s|</script>)",
                   re.S)


def page_text(path):
    """The HTML of a saved page, from raw HTML or from a scrape's JSON result."""
    raw = open(path, encoding="utf-8", errors="replace").read()
    if path.endswith(".json"):
        document = json.loads(raw)
        raw = document.get("rawHtml") or document.get("html") or ""
    if "lv_comments" not in raw:
        raise SystemExit(f"{path}: no lv_comments array; is this an item page?")
    return raw


def bodies(path):
    """Every comment body on one saved page, in page order, replies excluded.

    Replies live inside each comment's `replies`, and counting them twice would
    make the evidence table depend on how Wowhead nests a thread.
    """
    found = []
    for match in _LIST.finditer(page_text(path)):
        for comment in json.loads(match.group(1)):
            body = (comment.get("body") or "").strip()
            if body:
                found.append(body)
    if not found:
        raise SystemExit(f"{path}: the comment array is empty")
    return found


def words(text):
    return set(re.findall(r"[a-z0-9']+", text.casefold()))


def count(tokens, listed):
    """Per token, how many comments contain it as a whole word."""
    seen = [words(body) for body in listed]
    return {token: sum(1 for body in seen if token in body) for token in tokens}


def lexicon_tokens(lexicon):
    """Every token the lexicon claims, sorted: `shared`, `classes`, `bands`.

    Bands are included because a low-level commenter says "green" and never
    says "naxx"; the table has to cover the words the gate will accept.
    """
    tokens = {str(token).casefold() for token in lexicon.get("shared") or ()}
    for names in (lexicon.get("classes") or {}).values():
        tokens.update(str(token).casefold() for token in names)
    for names in (lexicon.get("bands") or {}).values():
        tokens.update(str(token).casefold() for token in names)
    return sorted(tokens)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    comments = sub.add_parser("comments", help="write one page's comment bodies")
    comments.add_argument("--page", action="append", required=True,
                          help="saved item page (HTML, or a scrape's JSON)")
    comments.add_argument("--out", required=True)

    evidence = sub.add_parser("evidence",
                              help="recount lexicon.json against saved bodies")
    evidence.add_argument("--retail", required=True,
                          help="comments JSON written from the retail page")
    evidence.add_argument("--classic", required=True,
                          help="comments JSON written from the Classic page")
    evidence.add_argument("--lexicon",
                          default="wow-site/voice/lexicon.json")
    evidence.add_argument("--write", action="store_true",
                          help="replace the lexicon's evidence table in place")

    args = parser.parse_args(argv)

    if args.command == "comments":
        # Later pages append, so `--page retail --page classic --out one` is one
        # list; that is how the two lists are read when only a total is wanted.
        listed = []
        for path in args.page:
            listed.extend(bodies(path))
        with open(args.out, "w", encoding="utf-8", newline="") as handle:
            json.dump(listed, handle, indent=1, ensure_ascii=False)
            handle.write("\n")
        print(f"extract: {len(listed)} comments from {len(args.page)} page(s) "
              f"-> {args.out}")
        return 0

    retail = json.load(open(args.retail, encoding="utf-8"))
    classic = json.load(open(args.classic, encoding="utf-8"))
    lexicon = json.load(open(args.lexicon, encoding="utf-8"))
    tokens = lexicon_tokens(lexicon)
    here = count(tokens, retail)
    there = count(tokens, classic)

    # A token no comment list attests is not dropped: the vendored upstream
    # terminology corpus is the honest source for it, and the key says which.
    table, unattested = {}, []
    for token in tokens:
        if here[token] or there[token]:
            table[token] = {"wowhead_19019_retail": here[token],
                            "wowhead_19019_classic": there[token]}
        else:
            unattested.append(token)
    document = {"retail_comments": len(retail),
                "classic_comments": len(classic),
                "evidence": table,
                "unattested": unattested}

    if args.write:
        lexicon["evidence"] = table
        with open(args.lexicon, "w", encoding="utf-8", newline="") as handle:
            json.dump(lexicon, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        print(f"evidence: {len(table)} tokens written to {args.lexicon}; "
              f"{len(unattested)} unattested: {', '.join(unattested) or 'none'}")
        return 0

    json.dump(document, sys.stdout, indent=2, ensure_ascii=False, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
