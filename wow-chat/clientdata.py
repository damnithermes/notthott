#!/usr/bin/env python3
"""What the game client answers about one item, read through its documented CLI.

The install knows facts the knowledge base does not carry: the item's own
quality, item level, vendor prices and icon file id, read from `ItemSparse` and
`Item`. `wow-sync/router/scripts/client_items.py` owns that reader, and this
module runs its documented command line — the module rules forbid importing a
neighbour, so this file starts a process and reads the JSON it prints.

Three answers are kept apart, because two of them are different sentences:

* `resolved` — the client holds a row for the id; the page shows the client's
  numbers and names the build they were read from.
* `unknown` — the table was read, and it has no row for this id. The client
  cannot prove anything about the item, so the page says that and shows no
  client number for it.
* `unavailable` — the table could not be read at all: no cache in this
  checkout, an unreadable export, a timeout. That is a fact about this host,
  never about the item, and the page must not report it as "unknown".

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

import json
import os
import subprocess
import sys
from pathlib import Path

# The checkout that ships wow-chat, reached the way `leveling.py` reaches
# wow-leveling: `wow-sync/router/scripts` is the neighbour's documented CLI
# directory and `client_items.py` its entry point. Which client tables that tool
# reads is its business — it follows NOTTHOTT_HOME itself.
CHECKOUT = Path(__file__).resolve().parents[1]
CLIENT_ITEMS = CHECKOUT / "wow-sync" / "router" / "scripts" / "client_items.py"

RESOLVED = "resolved"
UNKNOWN = "unknown"
UNAVAILABLE = "unavailable"

TIMEOUT = 15  # seconds; the CLI loads a 19,377-row table and answers in under one


def _answer(status, build="", row=None, icon=None, **rest):
    answer = {"status": status, "build": build, "item": row, "icon": icon}
    answer.update(rest)
    return answer


def _unavailable(refused, detail):
    return _answer(UNAVAILABLE, refused=refused, detail=detail)


def _dispatch(item_id):
    """Run the one documented call. A list, never a shell string."""
    return subprocess.run(
        [sys.executable, str(CLIENT_ITEMS), "--document", "--id", str(item_id)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=TIMEOUT, env=dict(os.environ),
    )


def facts(item_id):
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
