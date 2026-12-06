#!/usr/bin/env python3
"""worker_env_gate.py — what a card needs from the host, and whether a workspace has it.

A worker starts in a fresh workspace holding a checkout and nothing else: the
client-derived tables are build output, deliberately outside version control. A
data card that only discovers this forty turns in spends its iteration budget on
tracebacks and gives up with nothing — that is how `t_3141a5c8` died reading
"no ItemSparse.csv and no usable client_items.sqlite3".

This gate is the pre-flight. It names the need, resolves it, and refuses by code
when it cannot:

    Needs: client-tables

`Needs:` is optional and additive to the six-line lane header; a card without it
is checked exactly as before. `-` means no needs.

How the need is met — stated once here and followed everywhere (docs/qa/WORKER-ENV.md):

* The board's provider names a `source` root and an `env` variable. The
  dispatcher exports that variable into the worker, and the item reader
  (`client_items.py`) and the site's icon index honour it in the same place they
  already honour `NOTTHOTT_HOME` — so a fresh workspace needs no copy, no
  symlink, and no edit to the checkout.
* With nothing exported, the workspace's own checkout is used — a full checkout
  has the tables, a lane worktree usually does not — then `NOTTHOTT_HOME`, then
  this checkout.
* A directory counts as a build only when it carries all four artefacts a reader
  expects: `client_items.sqlite3`, `avatars/`, `icons/`, `source.json`. A
  directory with the right name and no content is a named gap, never an empty
  answer.

    python3 testing/worker_env_gate.py --card t_3141a5c8      # one card, human output
    python3 testing/worker_env_gate.py --body-file /tmp/card.md --workspace /path/to/ws
    python3 testing/worker_env_gate.py --host                  # the host tree only
    python3 testing/worker_env_gate.py --card t_x --json       # rows + header
    python3 testing/worker_env_gate.py --self-test             # planted gaps, must go red
    python3 testing/worker_env_gate.py --replay testing/fixtures/worker-env/expected.json

Exit codes: 0 every declared need resolves (or none declared); 1 a gap, named;
2 usage, an unknown need, or a failed replay.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIENT_TABLES_PATH = "wow-sync/databases/polestar/data/sources/client-tables"
# What a reader needs inside one build directory to answer at all. Kept here,
# not in client_items, because this is the check and that is the reader.
ARTEFACTS = ("client_items.sqlite3", "avatars", "icons", "source.json")

# The need -> what satisfies it. One entry today; the shape is the point: a new
# host dependency is a row here and a provider in the board map, not a new gate.
NEEDS = {
    "client-tables": {"path": CLIENT_TABLES_PATH, "artefacts": ARTEFACTS},
}

GAP = "client_table_unavailable"


def parse_needs(body: str | None) -> list[str]:
    """The `Needs:` names in *body*, in order; `[]` when the line is absent.

    One line, comma or whitespace separated. A malformed name raises rather than
    silently becoming "no needs": the card asked for something, and a dropped
    need is the failure this file exists to prevent.
    """
    if not body:
        return []
    match = re.search(r"^[ \t]*Needs:[ \t]*(?P<value>.*?)[ \t]*$", body, re.MULTILINE)
    if match is None:
        return []
    value = match.group("value").strip()
    if value in ("", "-", "—"):
        return []
    names: list[str] = []
    for raw in re.split(r"[,\s]+", value):
        name = raw.strip().strip(",;")
        if not name:
            continue
        if not re.match(r"^[a-z0-9][a-z0-9-]*$", name):
            raise ValueError(f"malformed need {raw!r} (expected lower-case a-z0-9 and '-')")
        if name not in names:
            names.append(name)
    return names


def _search_roots(workspace: Path, host: bool) -> list[tuple[str, Path]]:
    """The client-tables roots to try, in the order the mechanism promises.

    `host` is the board audit's question ("can the host answer this card?"), so
    it reads the host trees only. The default is the worker's question, and a
    workspace's own checkout comes first because that is where the dispatcher
    provisions the build.
    """
    roots: list[tuple[str, Path]] = []
    exported = os.environ.get("NOTTHOTT_CLIENT_TABLES", "").strip()
    if exported:
        roots.append(("NOTTHOTT_CLIENT_TABLES", Path(exported).expanduser()))
    home = os.environ.get("NOTTHOTT_HOME", "").strip()
    if not host:
        roots.append(("workspace", workspace / CLIENT_TABLES_PATH))
        roots.append(("workspace/repo", workspace / "repo" / CLIENT_TABLES_PATH))
    if home:
        roots.append(("NOTTHOTT_HOME", Path(home).expanduser() / CLIENT_TABLES_PATH))
    checkout_root = ROOT / CLIENT_TABLES_PATH
    if not host and all(root != checkout_root for _, root in roots) and workspace != ROOT:
        roots.append(("checkout", checkout_root))
    if host and not home:
        roots.append(("checkout", checkout_root))
    return roots


def _build_with_artefacts(tables_root: Path,
                          artefacts: tuple[str, ...]) -> tuple[Path | None, list[str]]:
    """The newest build directory carrying every artefact, and what a candidate lacks.

    Newest by name, the same rule `client_items.find_build_dir` uses, so the
    check and the reader cannot disagree about which build is "the" build.
    """
    if not tables_root.is_dir():
        return None, [f"no directory at {tables_root}"]
    builds = sorted((d for d in tables_root.iterdir() if d.is_dir()), key=lambda d: d.name)
    if not builds:
        return None, [f"no build directory under {tables_root}"]
    missing: list[str] = []
    for build in reversed(builds):
        absent = [name for name in artefacts if not (build / name).exists()]
        if not absent:
            return build, []
        missing.append(f"{build.name} lacks {', '.join(absent)}")
    return None, missing


def resolve_need(name: str, workspace: Path, host: bool = False,
                 roots: list[tuple[str, Path]] | None = None) -> dict:
    """One need's answer: where it resolved, or the named gap.

    `{"need", "ok", "resolved_by", "root", "build", "detail"}` — `detail` says
    what was searched and what each candidate lacked, so the gap is fixable
    without reproducing the run. `roots` is the self-test's seam: it lets a
    planted gap be a gap on a host that has the real tables.
    """
    spec = NEEDS.get(name)
    if spec is None:
        return {
            "need": name, "ok": False, "gap": GAP,
            "detail": f"unknown need {name!r}; known needs: {', '.join(sorted(NEEDS))}",
        }
    candidates = roots if roots is not None else _search_roots(workspace, host)
    tried: list[str] = []
    for label, root in candidates:
        build, missing = _build_with_artefacts(root, tuple(spec["artefacts"]))
        if build is not None:
            return {
                "need": name, "ok": True, "gap": None, "resolved_by": label,
                "root": str(build.parent), "build": build.name, "detail": "resolved",
            }
        tried.extend(f"{label}: {m}" for m in missing)
    return {
        "need": name, "ok": False, "gap": GAP,
        "resolved_by": None, "root": None, "build": None,
        "detail": "; ".join(tried) or f"searched {len(candidates)} root(s), no build with "
                                      f"{', '.join(spec['artefacts'])}",
        "searched": [f"{label}: {root}" for label, root in candidates],
    }


def check(body: str | None, workspace: Path, host: bool = False,
          roots: list[tuple[str, Path]] | None = None) -> dict:
    """`{"ok", "needs", "rows", "gap"}` — every declared need resolved or the first gap named."""
    try:
        names = parse_needs(body)
    except ValueError as exc:
        rows = [{"need": "-", "ok": False, "gap": "needs_malformed", "detail": str(exc)}]
        return {"ok": False, "needs": [], "rows": rows, "gap": "needs_malformed"}
    rows = [resolve_need(name, workspace, host=host, roots=roots) for name in names]
    gaps = [row for row in rows if not row["ok"]]
    return {
        "ok": not gaps,
        "needs": names,
        "rows": rows,
        "gap": gaps[0]["gap"] if gaps else None,
    }


def _header(source: str, workspace: Path) -> dict:
    return {
        "source": source,
        "workspace": str(workspace),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def _body_from_args(args) -> str:
    if args.body_file:
        return Path(args.body_file).read_text(encoding="utf-8")
    if args.body:
        return args.body
    if args.card:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import card_contract  # same directory, the one board reader

        rows = card_contract.card_row_by_id(args.card)
        if not rows:
            raise SystemExit(f"worker_env_gate: no card {args.card!r} on this board")
        return rows[0].get("body") or ""
    return ""


def _plant_build(parent: Path, build: str = "1.60.1.99999") -> Path:
    """A complete build directory under *parent*, as a reader expects it."""
    target = parent / build
    (target / "avatars" / "a").mkdir(parents=True, exist_ok=True)
    (target / "icons").mkdir(parents=True, exist_ok=True)
    for name in ("client_items.sqlite3", "source.json"):
        (target / name).write_text("x", encoding="utf-8")
    return target


def self_test() -> int:
    """Planted cases: each must resolve or go red for the named reason.

    Every case passes its own `roots`, so the host's real tables can never turn a
    planted gap green — the failure a gate with no fixture is built to suffer.
    """
    import subprocess

    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        tables = tmp_path / "tables"
        build = _plant_build(tables)

        # 1. A workspace carrying the build resolves, and says where.
        _plant_build(workspace / CLIENT_TABLES_PATH)
        met = check("Needs: client-tables\n", workspace,
                    roots=[("workspace", workspace / CLIENT_TABLES_PATH)])
        if not met["ok"] or met["rows"][0]["build"] != "1.60.1.99999" \
                or met["rows"][0]["resolved_by"] != "workspace":
            failures.append(f"a provisioned workspace did not resolve: {met}")

        # 2. A card with no Needs line is not a data card.
        if not check("Lane: docs\n", workspace)["ok"]:
            failures.append("a card without Needs was refused")

        # 3. An incomplete build is a gap naming the artefact, not an answer.
        (build / "client_items.sqlite3").unlink()
        incomplete = check("Needs: client-tables\n", workspace, roots=[("provider", tables)])
        if incomplete["ok"] or incomplete["gap"] != GAP \
                or "client_items.sqlite3" not in incomplete["rows"][0]["detail"]:
            failures.append(f"an incomplete build was not refused by name: {incomplete}")
        (build / "client_items.sqlite3").write_text("x", encoding="utf-8")

        # 4. Nothing anywhere refuses by code, with the searched roots named.
        gap = check("Needs: client-tables\n", workspace, roots=[])
        if gap["ok"] or gap["gap"] != GAP:
            failures.append(f"a missing table tree did not refuse: {gap}")

        # 5. The host question skips the workspace's own tree.
        host_only = check("Needs: client-tables\n", workspace, host=True,
                          roots=[("NOTTHOTT_HOME", tmp_path / "nowhere")])
        if host_only["ok"]:
            failures.append(f"the host mode resolved from a workspace build: {host_only}")

        # 6. An unknown need is refused (and named) rather than ignored.
        unknown = check("Needs: moon-dust\n", workspace, roots=[])
        if unknown["ok"] or "unknown need" not in unknown["rows"][0]["detail"]:
            failures.append(f"an unknown need was not refused: {unknown}")

        # 7. Exit codes are the CLI's half of the contract, both ways.
        card = tmp_path / "card.md"
        card.write_text("Lane: implementation\nNeeds: client-tables\n")
        met = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--body-file", str(card),
             "--workspace", str(workspace)], capture_output=True, text=True,
            env=dict(os.environ, NOTTHOTT_HOME=str(tmp_path / "nowhere")),
        )
        if met.returncode != 0:
            failures.append(f"a resolvable card exited {met.returncode}: "
                            f"{met.stdout}{met.stderr}")
        gap_run = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--body-file", str(card),
             "--workspace", str(tmp_path / "empty-ws"), "--host"],
            capture_output=True, text=True,
            env={**{k: v for k, v in os.environ.items()
                     if k != "NOTTHOTT_CLIENT_TABLES"},
                 "NOTTHOTT_HOME": str(tmp_path / "empty-home")},
        )
        if gap_run.returncode != 1 or GAP not in (gap_run.stdout + gap_run.stderr):
            failures.append(f"a host gap exited {gap_run.returncode}, wanted 1 and {GAP}")

    for failure in failures:
        print(f"FAIL {failure}")
    print(f"worker_env_gate: {len(failures)} failure(s) across 7 planted cases")
    return 0 if not failures else 1


def replay(path: Path) -> int:
    """Compare the rows for a recorded card against what this run computes."""
    expected = json.loads(Path(path).read_text(encoding="utf-8"))
    roots = [(row["by"], Path(row["root"])) for row in expected.get("roots", [])]
    got = check(expected["body"], Path(expected["workspace"]),
                host=bool(expected.get("host")), roots=roots or None)
    want = expected["rows"]
    if got["rows"] != want:
        print(f"worker_env_gate: replay mismatch\n  want {want}\n  got  {got['rows']}",
              file=sys.stderr)
        return 2
    print(f"worker_env_gate: replay matches ({len(want)} row(s))")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check a card's declared Needs: against this workspace and the host.")
    parser.add_argument("--card", help="card id on the hermes board")
    parser.add_argument("--body-file", help="read the card body from a file")
    parser.add_argument("--body", help="the card body as text")
    parser.add_argument("--workspace", default=os.getcwd(),
                        help="workspace the card runs in (default: cwd)")
    parser.add_argument("--host", action="store_true",
                        help="ask the host trees only, as the board audit does")
    parser.add_argument("--json", action="store_true", help="machine output with a header")
    parser.add_argument("--self-test", action="store_true", help="planted cases, must go red")
    parser.add_argument("--replay", metavar="EXPECTED", help="replay a recorded expectation")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))

    workspace = Path(args.workspace).expanduser().resolve()
    try:
        body = _body_from_args(args)
    except SystemExit:
        raise
    except OSError as exc:
        print(f"worker_env_gate: {exc}", file=sys.stderr)
        return 2
    report = check(body, workspace, host=args.host)
    if args.json:
        print(json.dumps({
            "header": _header("card body + workspace, host mode" if args.host
                              else "card body + workspace", workspace),
            "ok": report["ok"],
            "gap": report["gap"],
            "needs": report["needs"],
            "rows": report["rows"],
        }, indent=2, sort_keys=True))
    else:
        if not report["needs"] and report["ok"]:
            print("worker_env_gate: no Needs: line — nothing to check")
        for row in report["rows"]:
            if row["ok"]:
                print(f"ok    {row['need']}: {row['build']} under {row['root']} "
                      f"(by {row['resolved_by']})")
            else:
                print(f"GAP   {row['need']}: {row.get('gap')} — {row['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
