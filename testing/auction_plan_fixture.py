#!/usr/bin/env python3
"""auction_plan_fixture.py — one stand-in for the plan engine, for the site's gates.

`/plan` dispatches `wow-auction/router/scripts/auction_plan.py` as a subprocess,
so a gate needs the three things the gitignored DB tree would otherwise supply:
an auction cache, a recipe index, and a settings file that names one market.
This module builds that trio in a temp directory and hands back the server's
dispatch config for it.

The cache and the index are materialised with the auction module's *own* fixture
builders (`ah_contract.build_fixture`, `auction_report.build_kb`) rather than a
second copy of their SQL: a fixture that drifts from the producer proves
nothing. `testing/` is the harness — invoking a module's CLI is its job — so
reaching into `wow-auction/router/scripts` here is the same move
`testing/auction_stress.py` makes. The site module itself never imports it.

The pinned snapshot is Horde, house 113, `canary-player`, stamped
2026-12-03T00:00:00Z. `--now` is pinned ten minutes later, so the snapshot age
on the page is a constant and the golden page can be byte-compared.
"""
from __future__ import annotations

import atexit
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "wow-auction" / "router" / "scripts"
FIXTURES = ROOT / "testing" / "fixtures" / "auction-report"
SETTINGS = ROOT / "testing" / "fixtures" / "auction-settings" / "settings-canary.json"
NOW = "2026-12-03T00:10:00Z"
STALE_NOW = "2026-12-04T00:10:00Z"
CHARACTER = "canary-player"
PROFESSIONS = "Alchemy"
_RENTED = []


def _cleanup():
    while _RENTED:
        shutil.rmtree(_RENTED.pop(), ignore_errors=True)


atexit.register(_cleanup)


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def visitor_query(**overrides):
    """The query a visitor's form would produce, as parse_qs shapes them."""
    query = {
        "character": [CHARACTER],
        "professions": [PROFESSIONS],
        "race": ["Troll"],
        "realm": ["CanaryRealm"],
    }
    for name, value in overrides.items():
        if value is None:
            query.pop(name, None)
        else:
            query[name] = value if isinstance(value, list) else [value]
    return query


def build(server, now=NOW, cache=True):
    """Return the server's dispatch config for a pinned fixture market.

    `cache=False` leaves the data root without an AH cache, which is the
    `missing_snapshot` case: the engine, not the site, decides that a cache that
    was never written is not a market.
    """
    root = Path(tempfile.mkdtemp(prefix="auction-plan-fixture-"))
    _RENTED.append(root)
    namespace = root / "wow-sync" / "databases" / "recipes" / "wow-forever-db"
    namespace.mkdir(parents=True)

    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import ah_contract  # noqa: E402  (the module's own fixture builders)
    import auction_report  # noqa: E402

    kb = auction_report.build_kb(_json(FIXTURES / "known-recipes.json"),
                                 root / "wow_forever.db")
    cache_path = root / "ah_cache.db"
    if cache:
        ah_contract.build_fixture(_json(FIXTURES / "snapshot-canary.json"),
                                  cache_path)
    # The engine resolves its data root from NOTTHOTT_HOME, exactly as a
    # relocated checkout does; no path is passed on the command line.
    (namespace / "db_paths.py").write_text(
        "from pathlib import Path\n"
        f"KB_DB = Path({str(kb)!r})\n"
        f"AH_DB = Path({str(cache_path)!r})\n",
        encoding="utf-8", newline="")
    return server.Auction(scripts=SCRIPTS, settings=SETTINGS, now=now,
                          env={"NOTTHOTT_HOME": str(root)})


def document(server, auction, script=None, query=None):
    """Run one engine call through the site's own argv builder."""
    argv, refusal = server.auction_argv(query or visitor_query(), auction)
    if refusal is not None:
        return refusal
    completed = server.auction_call(script or server.PLAN_SCRIPT, argv, auction)
    return _json_text(completed.stdout, completed.returncode)


def _json_text(text, code):
    try:
        payload = json.loads(text)
    except ValueError:
        return {"ok": False, "refused": f"unparseable_exit_{code}",
                "detail": (text or "")[:200]}
    return payload
