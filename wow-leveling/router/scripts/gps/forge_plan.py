#!/usr/bin/env python3
"""forge_plan.py — cost a character's forward route with the released Forge model.

Gap 1 of the leveling-guide work: replace hand-held XP estimation with the
released Polestar Forge model as the session-planner costing engine.

The authoritative model shipped with the addon is `data/route-levels.json`
(the calibrated level model: per leveling guide, the [arrival, exit] level the
route brings a character). That is the pathway truth. It is refreshed from a
full forge level-model run (`node tools/route-levels.js --levels ...`,
docs/RELEASING.md step 3) which needs the walking grid — NOT available in every
checkout (data/local/nav4 absent; goldens are test fixtures). So HOURS from a
fresh forge run are NOT available here; the exact per-level XP ladder is.

This wrapper:
  - takes the level (Armory as truth) and the XP already banked into it,
  - reads route-levels.json to find where the character sits in the faction's
    guide chain and what the forward guides are (each with arrival/exit
    levels),
  - computes the exact XP needed per forward level from the 1.12 table,
  - reports the forward plan with a confidence label: PATHWAY exact
    (calibrated), XP exact (1.12 ladder), HOURS not available (needs the
    walking grid, absent here).

Usage:
  forge_plan.py --level 48 [--level-xp 0] [--json] [--root DIR] [--self-test]
    --level      character level (Armory truth)
    --level-xp   XP into the current level (optional; default 0)
    --json       machine output
    --root       polestar checkout (default: <workspace>/wow-leveling/router/polestar/polestar)
    --self-test  run the resolution canaries against the committed fixture pack

Exit codes
  0 plan printed
  3 refused (route model missing or unusable; named reason in the JSON, no traceback)
  2 usage error or failed self-test
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# The workspace root: an explicit override wins, else the tree this script
# lives in decides. The gps scripts sit one directory below char_guide.py, so
# the repo root is parents[4] (wow-leveling/router/scripts/gps/ <script>).
# Never hardcode an absolute path; the same tree has to run on Windows, macOS
# and Linux.
REPO = Path(__file__).resolve().parents[4]
ROOT = Path(os.environ.get("WOW_FOREVER_HOME") or REPO)
POLESTAR = ROOT / "wow-leveling/router/polestar/polestar"
FACTION = "Alliance"

# The committed slice of a route model plus one guide, so the gate runs on a
# clone with no vendored polestar checkout (see testing/fixtures/gps-canary).
CANARY_HOME = REPO / "testing/fixtures/gps-canary"
CANARY_ROUTE = "forever/alliance/40-50/99-canary"

# the exact XP to go L -> L+1 (index L; 1.12 table, tools/lib/game/xp.js)
LEVEL_XP = [
    0, 400, 900, 1400, 2100, 2800, 3600, 4500, 5400, 6500, 7600,
    8800, 10100, 11400, 12900, 14400, 16000, 17700, 19400, 21300, 23200,
    25200, 27300, 29400, 31700, 34000, 36400, 38900, 41400, 44300, 47400,
    50800, 54500, 58600, 62800, 67100, 71600, 76100, 80800, 85700, 90700,
    95800, 101000, 106300, 111800, 117500, 123200, 129100, 135100, 141200, 147500,
    153900, 160400, 167100, 173900, 180800, 187900, 195000, 202300, 209800,
]
MAX_LEVEL = 60


class Refusal(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def load_routes(polestar):
    """The faction's released route model, or a named refusal."""
    path = Path(polestar) / "data" / "route-levels.json"
    if not path.is_file():
        raise Refusal("no_route_levels",
                      f"no released route model at {path} "
                      "(fetch wow-leveling/router/polestar, or set WOW_FOREVER_HOME)")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refusal("route_levels_corrupt", f"{path} is not JSON: {exc}")
    routes = (doc.get("routes") or {}).get(FACTION)
    if not isinstance(routes, dict) or not routes:
        raise Refusal("no_faction_routes", f"{path} carries no {FACTION} routes")
    return routes


def forward_chain(routes, level):
    """Guides whose [arrival, exit] bracket `level` onward, in order."""
    chain = []
    for key, se in sorted(routes.items(), key=lambda kv: kv[1][0]):
        arr, ex = se
        if ex > level:          # guide still (at least partly) ahead of us
            chain.append((key, arr, ex))
    return chain


def xp_to_60(level):
    """Exact XP from level (0 into it) to 60."""
    return sum(LEVEL_XP[l] for l in range(level, MAX_LEVEL))


def build(level, level_xp, polestar):
    routes = load_routes(polestar)
    chain = forward_chain(routes, level)
    need_60 = xp_to_60(level)

    # exact answer from the chain: how it reads as levels
    step = []
    running = level
    for g, arr, ex in chain:
        # the guide advances the running level by its exit level - max(arr, running)
        lo = max(arr, running)
        if ex > lo:
            need = sum(LEVEL_XP[l] for l in range(int(lo), int(ex)))
            running = ex
            step.append((g, round(arr, 2), round(ex, 2), round(need)))
        else:
            step.append((g, round(arr, 2), round(ex, 2), 0))

    return {
        "tool": "forge_plan v2 (released model)",
        "as_of_level": level,
        "xp_into_level": level_xp,
        "xp_needed_to_60": need_60,
        "chain": [{"guide": g, "arrival": arr, "exit": ex, "xp_in_levels": xp}
                  for g, arr, ex, xp in step],
        "hours_available": False,
        "hours_reason": "walking grid absent in this checkout (data/local/nav4); "
                        "fresh forge hours need it — see docs/forge/nav.md",
        "confidence": {
            "pathway": "exact (released calibrated route-levels.json)",
            "xp": "exact 1.12 ladder",
            "hours": "not-available",
        },
    }


def render(data, level_xp):
    print(f"Forward route ({FACTION}) from level {data['as_of_level']}"
          f"{f' (+{level_xp}xp)' if level_xp else ''}:")
    print(f"  XP needed to 60 (1.12 ladder): {data['xp_needed_to_60']:,}")
    for row in data["chain"]:
        flag = '' if row["exit"] > data["as_of_level"] else ' (already/past)'
        print(f"  {row['guide']}: arrive~{row['arrival']} exit~{row['exit']}"
              f"  [{row['xp_in_levels']:,} xp through levels]{flag}")
    print(f"  HOURS: not available {data['hours_reason']}")
    print("  pathway source: released route-levels.json (calibrated); xp: 1.12 exact")


# ---------------------------------------------------------------- self-test

def sandbox_run(home, *args):
    """Run this script with WOW_FOREVER_HOME pinned at `home`."""
    env = dict(os.environ)
    env["WOW_FOREVER_HOME"] = str(home)
    return subprocess.run([sys.executable, str(Path(__file__).resolve()), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)


def as_json(proc):
    try:
        return json.loads(proc.stdout)
    except (json.JSONDecodeError, TypeError):
        return {}


def write_route_model(home, routes):
    polestar = Path(home) / "wow-leveling/router/polestar/polestar"
    (polestar / "data").mkdir(parents=True, exist_ok=True)
    (polestar / "data/route-levels.json").write_text(
        json.dumps({"routes": {FACTION: routes}}), encoding="utf-8", newline="")


def self_test():
    """Canaries for the resolution rule. No node, no network, no real polestar.

    The gate this guards is `forge_plan --level 48 --json` exiting 0 with a
    non-empty chain. A gate that cannot go red is decoration, so the canaries
    plant both defects the old script carried: a missing route model (must
    refuse by name, not raise FileNotFoundError) and a model whose only route
    is already behind the level (must report an empty chain).
    """
    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    if not CANARY_HOME.is_dir():
        print(f"  FAIL committed canary home missing: {CANARY_HOME}")
        print("self-test FAILED: 1")
        return 2

    # -- the gate itself, against the committed fixture pack
    proc = sandbox_run(CANARY_HOME, "--level", "48", "--json")
    data = as_json(proc)
    check("canary home plans at level 48", proc.returncode == 0 and bool(data),
          f"exit {proc.returncode}: {proc.stderr.strip()[:200]}")
    chain = data.get("chain") or []
    check("canary home resolves its route model",
          [row.get("guide") for row in chain] == [CANARY_ROUTE],
          str([row.get("guide") for row in chain])[:200])
    check("canary chain carries the exact ladder",
          data.get("xp_needed_to_60") == xp_to_60(48),
          str(data.get("xp_needed_to_60")))

    # -- planted defect 1: no route model at WOW_FOREVER_HOME
    with tempfile.TemporaryDirectory() as tmp:
        proc = sandbox_run(tmp, "--level", "48", "--json")
        data = as_json(proc)
        check("missing route model refuses by name",
              proc.returncode == 3 and data.get("refused") == "no_route_levels",
              f"exit {proc.returncode} refused={data.get('refused')!r}")
        check("missing route model is not a traceback",
              "Traceback" not in proc.stderr, proc.stderr.strip()[:200])

    # -- planted defect 2: a stubbed model whose only route is behind the level
    with tempfile.TemporaryDirectory() as tmp:
        write_route_model(tmp, {CANARY_ROUTE: [45.0, 48.0]})
        proc = sandbox_run(tmp, "--level", "48", "--json")
        data = as_json(proc)
        check("stub with a cleared route reports an empty chain",
              proc.returncode == 0 and data.get("chain") == [],
              f"exit {proc.returncode} chain={data.get('chain')!r}")
        check("empty chain still prices the ladder",
              data.get("xp_needed_to_60") == xp_to_60(48),
              str(data.get("xp_needed_to_60")))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=(__doc__ or "forge_plan").splitlines()[0])
    p.add_argument("--level", type=int, help="character level (Armory truth)")
    p.add_argument("--level-xp", type=int, default=0, help="XP banked into the level")
    p.add_argument("--json", action="store_true", help="machine output")
    p.add_argument("--root", help="polestar checkout override")
    p.add_argument("--self-test", action="store_true", help="run the resolution canaries")
    a = p.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.level is None:
        p.error("--level is required")

    try:
        data = build(a.level, a.level_xp, Path(a.root) if a.root else POLESTAR)
    except Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3

    if a.json:
        print(json.dumps(data, indent=2))
    else:
        render(data, a.level_xp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
