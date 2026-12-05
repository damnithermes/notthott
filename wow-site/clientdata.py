#!/usr/bin/env python3
"""What the game client answers about one item, read through its documented CLI.

The install knows facts the knowledge base does not carry: the item's own
quality, item level, vendor prices and icon file id, read from `ItemSparse` and
`Item`. `wow-sync/router/scripts/client_items.py` owns that reader, and this
module runs its documented command line — the module rules forbid importing a
neighbour, so this file starts a process and reads the JSON it prints.

The CLI reads a local SQLite cache built from the export (`--cache-build`, one
file per client build), so a first request for an unseen id is a look-up
instead of a 19,377-row parse. The interpreter is started the cheap way: `-S`
(the CLI is stdlib-only, and `site` costs ~13 ms) and `-m client_items` from
the script's own directory, so the answer runs from the cached bytecode instead
of recompiling a 45 KB script on every cold page. Together that is ~20 ms of a
request this process pays once per unseen item id. The in-process LRU below is
still the warm path; the cache is what makes the first request per id cheap.

Three answers are kept apart, because two of them are different sentences:

* `resolved` — the client holds a row for the id; the page shows the client's
  numbers and names the build they were read from.
* `unknown` — the table was read, and it has no row for this id. The client
  cannot prove anything about the item, so the page says that and shows no
  client number for it.
* `unavailable` — the table could not be read at all: no table and no cache in
  this checkout, an unreadable export, a timeout. The page names the block as
  unavailable and stops there; the reason — a path, an exception — goes to the
  server log, because it is ours to fix, not the visitor's to read. It is never
  reported as "unknown".

The icon is a fourth answer, carried beside the row because it is a different
table's fact: `Item.csv` records an icon for ids `ItemSparse` does not name, so
item 868 has an icon and no name. `icon` is always present in an `ok` document;
`resolved: false` means the client records no icon for the id, which is not the
same as a table that could not be read.

Nothing is ever substituted. No name from the knowledge base, no vendor price
where the client records none, no art where the client records no icon: a fact
the client cannot prove stays unknown and says so.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import time
from collections import OrderedDict
from pathlib import Path

# Reasons already written to the log in this process. A degraded build answers
# every one of 19,377 item pages with the same refusal; the log needs the path
# once, not once per request. Keyed by (refused, detail) so a different failure
# still gets its own line.
_LOGGED: set[tuple[str, str]] = set()


def _log_unavailable(refused, detail):
    """Say why the client table could not be read, in the server log only."""
    key = (str(refused), str(detail))
    if key in _LOGGED:
        return
    _LOGGED.add(key)
    print(f"clientdata: client table unavailable ({refused}): {detail}",
          file=sys.stderr)

# The checkout that ships wow-site, reached the way `leveling.py` reaches
# wow-leveling: `wow-sync/router/scripts` is the neighbour's documented CLI
# directory and `client_items.py` its entry point. Which client tables that tool
# reads is its business — it follows NOTTHOTT_HOME itself.
CHECKOUT = Path(__file__).resolve().parents[1]
CLIENT_ITEMS = CHECKOUT / "wow-sync" / "router" / "scripts" / "client_items.py"

# The CLI is stdlib-only, so it does not need `site` to start, and `-m` from
# its own directory runs it from bytecode instead of compiling the script as
# `__main__` on every page. Together ~20 ms on the cold path: this module is
# the only caller that pays an interpreter start per unseen item id.
INTERPRETER_FLAGS = ("-S", "-m", "client_items")

# The cache the CLI reads is build output; this gate plants "ignored cache" as
# a defect by setting this, and an operator can force the parse-only path too.
NO_CACHE_ENV = "NOTTHOTT_CLIENT_ITEMS_NO_CACHE"

RESOLVED = "resolved"
UNKNOWN = "unknown"
UNAVAILABLE = "unavailable"

TIMEOUT = 15  # seconds; the CLI loads a 19,377-row table and answers in under one

# One interpreter start plus a 19,377-row CSV load is ~500 ms, and an item page
# asks once per request. The answer depends only on the item id and the client
# build, so the parent process keeps it: an export only changes on a game patch,
# and CACHE_TTL is how long a patched build may go unnoticed. The stamp is the
# window, not a per-entry clock, so the whole table expires together and memory
# stays bounded by CACHE_MAX ids.
CACHE_TTL = 900  # seconds
CACHE_MAX = 4096
_CACHE: "OrderedDict[tuple[int, int], dict]" = OrderedDict()


def cache_stats():
    """What the cache holds, for a gate and for the log line."""
    return {"entries": len(_CACHE), "ttl": CACHE_TTL, "max": CACHE_MAX}


def cache_clear():
    _CACHE.clear()


def _cache_key(item_id):
    """The id, the build window, and the tree the CLI will read its tables from.

    `NOTTHOTT_HOME` decides which client export answers, so an answer read from
    one tree is not an answer about another.
    """
    return (int(item_id), int(time.time() // CACHE_TTL),
            os.environ.get("NOTTHOTT_HOME") or "")


def _answer(status, build="", row=None, icon=None, **rest):
    answer = {"status": status, "build": build, "item": row, "icon": icon}
    answer.update(rest)
    return answer


def _unavailable(refused, detail):
    _log_unavailable(refused, detail)
    return _answer(UNAVAILABLE, refused=refused, detail=detail)


def _dispatch(item_id):
    """Run the one documented call. A list, never a shell string."""
    argv = [sys.executable, *INTERPRETER_FLAGS,
            "--document", "--id", str(item_id)]
    if os.environ.get(NO_CACHE_ENV, "").strip().lower() in ("1", "true", "yes", "on"):
        argv.append("--no-cache")
    return subprocess.run(
        argv, cwd=str(CLIENT_ITEMS.parent),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=TIMEOUT, env=dict(os.environ),
    )


def facts(item_id):
    """The client's answer for one item id, from the cache when it is warm.

    The stored answer is deep-copied out, so a caller that edits the document it
    was handed cannot poison the next request's answer.
    """
    key = _cache_key(item_id)
    hit = _CACHE.get(key)
    if hit is not None:
        _CACHE.move_to_end(key)
        return copy.deepcopy(hit)
    answer = _facts_uncached(item_id)
    # An unreadable table is a state of this tree at this moment — a missing
    # mount, an export mid-copy. Caching it would keep the page broken for the
    # window after it came back, so it is answered again next request.
    if answer.get("status") != UNAVAILABLE:
        _CACHE[key] = copy.deepcopy(answer)
        _CACHE.move_to_end(key)
        while len(_CACHE) > CACHE_MAX:
            _CACHE.popitem(last=False)
    return answer


def _facts_uncached(item_id):
    """The client's answer for one item id, as a plain dict.

    Every failure mode returns `unavailable` with a reason instead of raising:
    an item page that cannot reach the client table still renders, and it says
    what it could not read rather than staying silent about it.
    """
    if not CLIENT_ITEMS.is_file():
        return _unavailable("client_items_missing",
                            f"no client_items.py at {CLIENT_ITEMS}")
    try:
        done = _dispatch(item_id)
    except subprocess.TimeoutExpired:
        return _unavailable("client_items_timeout",
                            f"client_items.py ran longer than {TIMEOUT}s")
    except OSError as error:
        return _unavailable("client_items_failed", f"client_items.py: {error}")

    try:
        document = json.loads(done.stdout)
    except (TypeError, ValueError):
        document = None
    if not isinstance(document, dict):
        tail = " ".join((done.stderr or "").strip().splitlines()[-1:])
        return _unavailable("client_items_unreadable",
                            f"exit {done.returncode}: {tail}"[:400])
    if not document.get("ok"):
        # The table was not read. That is not the same answer as "no such row",
        # and the page must not word it like one.
        return _unavailable(str(document.get("refused") or "client_items_refused"),
                            str(document.get("detail") or "")[:400])

    build = str(document.get("build") or "")
    rows = document.get("items") or []
    row = rows[0] if rows and isinstance(rows[0], dict) else None
    icons = document.get("icons") or []
    icon = icons[0] if icons and isinstance(icons[0], dict) else None
    # The model an item wears comes from the appearance tables, not from
    # ItemSparse, so it can be known for an id whose ItemSparse row is
    # encrypted away — item 868 is exactly that case.
    models = document.get("models") or []
    same_model = models[0] if models and isinstance(models[0], dict) else None
    if not row or not row.get("resolved"):
        return _answer(UNKNOWN, build=build, icon=icon, same_model=same_model)
    return _answer(RESOLVED, build=build, row=row, icon=icon,
                   same_model=same_model)
