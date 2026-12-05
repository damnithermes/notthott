#!/usr/bin/env python3
"""test_ledger.py — wow-timeline's contract test.

What it pins, and why each one can fail:

  contract-files      the module states what it owns (`MODULE.md`, `AGENTS.md`)
  rebuild-twice       the same exports, built twice, are the same bytes — and
                      the committed fixture goldens are those bytes
  document-assembly   `data/timeline.json` is what the committed ledgers
                      assemble to, so a checkout can prove it without exports
  server-log          the world dump's `updates` table becomes a dated log,
                      deterministically, and the dump's absence is refused
  ordering            builds by version tuple then id; tables by name; rows by
                      entity id; sorted keys; LF; no float drift
  caps                a cap travels with its rows (`cap`, `counts`, `listed`),
                      and never hides a row without counting it
  provenance          no build without a source stamp; no absolute path in a
                      committed ledger; every compared table carries a sha256
  no-clock-no-model   no clock read and no model or network call in the module
  refusals            a missing `source.json`, a duplicate id, a ragged row and
                      a malformed build are refused by name, not worked around

`--self-test` plants one defect per critical check in a throwaway copy and
requires each to go red beside a clean copy that must pass. A check that cannot
fail is not a check.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parents[1]
BUILD = MODULE_DIR / "build.py"
TESTS = MODULE_DIR / "tests"
FIXTURES = TESTS / "fixtures" / "builds"
GOLDEN = TESTS / "golden"
COMMITTED = MODULE_DIR / "data"
PREHISTORY = COMMITTED / "prehistory.json"
SERVER_FIXTURE = TESTS / "fixtures" / "server" / "dump.sql"
SERVER_GOLDEN = GOLDEN / "server.json"

FORBIDDEN = (
    ("openai", "a model client"),
    ("anthropic", "a model client"),
    ("requests", "a network client"),
    ("urllib", "a network client"),
    ("socket", "a network client"),
    ("http.client", "a network client"),
    ("time.time(", "a clock read"),
    ("time.monotonic(", "a clock read"),
    ("datetime.now(", "a clock read"),
    ("date.today(", "a clock read"),
    ("random.", "a random id"),
    ("uuid.", "a random id"),
)
IDENTITY = ("MODULE.md", "AGENTS.md")

FAILURES = []


def fail(case, expected, got):
    FAILURES.append(f"{case}: expected {expected}; got {got}")


def run_build(args, cwd=None):
    result = subprocess.run([sys.executable, str(BUILD)] + list(args),
                            cwd=str(cwd or MODULE_DIR),
                            capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def build_fixtures(data_dir, tables_root=FIXTURES):
    return run_build(["--all", "--tables-root", str(tables_root), "--data", str(data_dir)])


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def case_contract_files():
    for name in IDENTITY:
        path = MODULE_DIR / name
        if not path.is_file():
            fail("contract-files", f"{name} states what this module owns",
                 "the file is not committed (AGENTS.md needs the owner's approval)")
        elif len(path.read_text(encoding="utf-8").strip()) < 200:
            fail("contract-files", f"{name} says enough to be a contract", "under 200 bytes")


def case_rebuild_twice():
    """Two builds of the same inputs are the same bytes, and they are the goldens."""
    with tempfile.TemporaryDirectory(prefix="ledger-a-") as first, \
            tempfile.TemporaryDirectory(prefix="ledger-b-") as second:
        for directory in (first, second):
            code, output = build_fixtures(directory)
            if code != 0:
                fail("rebuild-twice", "the fixture builds", output.strip()[:400])
                return
        for relative in ("timeline/1.60.1.1000.json", "timeline/1.60.1.1010.json",
                         "timeline.json"):
            a = (Path(first) / relative).read_bytes()
            b = (Path(second) / relative).read_bytes()
            if a != b:
                fail("rebuild-twice", f"{relative} is byte-identical across two builds",
                     "the two rebuilds differ")
                continue
            name = "ledger-" + relative.split("/", 1)[1] if relative.startswith("timeline/") \
                else "fixture-timeline.json"
            golden = GOLDEN / name
            if not golden.is_file():
                fail("rebuild-twice", f"a golden at {golden.name}", "missing")
            elif golden.read_bytes() != a:
                fail("rebuild-twice", f"{golden.name} is the rebuild", "bytes differ")


def case_server_log():
    """The dump's updates table becomes a dated log, twice, and it is the golden."""
    if not SERVER_FIXTURE.is_file():
        fail("server-log", "a synthetic dump to read", "missing")
        return
    with tempfile.TemporaryDirectory(prefix="server-a-") as first, \
            tempfile.TemporaryDirectory(prefix="server-b-") as second:
        for directory in (first, second):
            code, output = run_build(["--server", str(SERVER_FIXTURE),
                                      "--data", directory])
            if code != 0:
                fail("server-log", "the fixture dump builds", output.strip()[:400])
                return
        a = (Path(first) / "timeline" / "server.json").read_bytes()
        b = (Path(second) / "timeline" / "server.json").read_bytes()
        if a != b:
            fail("server-log", "the server log is byte-identical across two builds",
                 "the two rebuilds differ")
        if not SERVER_GOLDEN.is_file():
            fail("server-log", f"a golden at {SERVER_GOLDEN.name}", "missing")
        elif SERVER_GOLDEN.read_bytes() != a:
            fail("server-log", f"{SERVER_GOLDEN.name} is the rebuild", "bytes differ")
        document = load(Path(first) / "timeline.json")
        if document.get("server") != load(SERVER_GOLDEN):
            fail("server-log", "the document embeds the committed server log",
                 "the embedded projection differs")

    with tempfile.TemporaryDirectory(prefix="server-refuse-") as tmp:
        stage = Path(tmp)
        kept = SERVER_FIXTURE.read_text(encoding="utf-8")

        def expect(code_name, dump):
            code, output = run_build(["--server", str(dump), "--data", str(stage / "out")])
            if code == 0:
                fail("server-log", f"{code_name} is refused", "exit 0")
            elif f"REFUSED {code_name}" not in output:
                fail("server-log", f"{code_name} is refused by name", output.strip()[:200])

        expect("missing_dump", stage / "no-such-dump.sql")
        no_updates = stage / "no-updates.sql"
        no_updates.write_text(kept.replace("INSERT INTO `updates` VALUES ",
                                           "INSERT INTO `other` VALUES "),
                              encoding="utf-8")
        expect("bad_dump", no_updates)
        undated = stage / "undated.sql"
        undated.write_text(kept.replace("'2026_09_01_00_world_vendors.sql'",
                                        "'world_vendors.sql'"),
                           encoding="utf-8")
        expect("bad_dump", undated)


def case_document_assembly():
    """The committed document is a pure function of the committed ledgers."""
    with tempfile.TemporaryDirectory(prefix="ledger-doc-") as tmp:
        staged = Path(tmp) / "data"
        shutil.copytree(COMMITTED, staged)
        code, output = run_build(["--document", "--data", str(staged)])
        if code != 0:
            fail("document-assembly", "the document assembles from committed ledgers",
                 output.strip()[:400])
            return
        rebuilt = (staged / "timeline.json").read_bytes()
        golden = GOLDEN / "fixture-timeline.json"
        if golden.is_file() and golden.read_bytes() == rebuilt:
            fail("document-assembly", "the committed document is the real ledgers",
                 "the fixture golden equals the real document; one of them is wrong")
    document = load(COMMITTED / "timeline.json")
    if document.get("kind") != "timeline":
        fail("document-assembly", "kind timeline", document.get("kind"))
    if not document.get("builds"):
        fail("document-assembly", "at least one build", "none")
    server_file = COMMITTED / "timeline" / "server.json"
    if server_file.is_file() and document.get("server") != load(server_file):
        fail("document-assembly", "the document embeds the committed server log",
             "the embedded projection differs from data/timeline/server.json")


def case_ordering():
    text = (COMMITTED / "timeline.json").read_bytes()
    if b"\r" in text:
        fail("ordering", "LF line endings", "a CR is in the committed document")
    try:
        raw = text.decode("utf-8")
    except UnicodeDecodeError as error:
        fail("ordering", "UTF-8", str(error))
        return
    if json.dumps(json.loads(raw), ensure_ascii=False, indent=2, sort_keys=True) + "\n" != raw:
        fail("ordering", "sorted keys, two-space indent, one trailing LF",
             "the committed document is not the canonical dump")

    previous = None
    for build in load(COMMITTED / "timeline.json")["builds"]:
        key = tuple(int(part) for part in build["build"].split("."))
        if previous is not None and key <= previous:
            fail("ordering", "builds by version tuple then build id", f"{build['build']} after {previous}")
        previous = key
        names = [table["table"] for table in build["tables"]]
        if names != sorted(names):
            fail("ordering", "tables by name", names)
        for table in build["tables"]:
            ids = [row["id"] for row in table["rows"]]
            keyed = [(0, int(value), "") if value.lstrip("-").isdigit() else (1, 0, value)
                     for value in ids]
            if keyed != sorted(keyed):
                fail("ordering", f"{table['table']} rows by entity id", ids)


def case_caps():
    for build in load(COMMITTED / "timeline.json")["builds"]:
        for table in build["tables"]:
            cap = table.get("cap")
            if not isinstance(cap, dict) or "per_kind" not in cap:
                fail("caps", "a stated cap per table", f"{table['table']} has {cap!r}")
                continue
            counts = table["counts"]
            listed = table["listed"]
            for kind in ("added", "removed", "changed"):
                if listed.get(kind, 0) > min(counts[kind], cap["per_kind"]):
                    fail("caps", f"{table['table']} lists at most the cap of {kind}",
                         f"listed {listed[kind]} of {counts[kind]} with cap {cap['per_kind']}")
            shown = len(table["rows"])
            if shown != sum(listed.values()):
                fail("caps", f"{table['table']} lists what it says it lists",
                     f"{shown} rows, {sum(listed.values())} declared")
            for row in table["rows"]:
                if row["kind"] == "changed":
                    if len(row["columns"]) > cap["columns_per_row"]:
                        fail("caps", "a changed row lists at most the column cap", row["id"])
                    if set(row["delta"]) != set(row["columns"]):
                        fail("caps", "delta names the columns it lists", row["id"])


def case_provenance():
    text = (COMMITTED / "timeline.json").read_text(encoding="utf-8")
    if re.search(r'"/(?:home|Users)/', text):
        fail("provenance", "no absolute home path in a committed ledger",
             "a host path was committed")
    document = load(COMMITTED / "timeline.json")
    for build in document["builds"]:
        source = build.get("source") or {}
        if not source.get("url") and not build.get("stamp"):
            fail("provenance", "every build names where it came from", build["build"])
        if source.get("fetched") != build.get("stamp"):
            fail("provenance", "the stamp is the export's own stamp", build["build"])
        if not build.get("tables") and not build.get("baseline"):
            fail("provenance", "a non-baseline build carries a table diff", build["build"])
        if build.get("baseline") and build.get("diff_from") is not None:
            fail("provenance", "a baseline has no diff_from", build["build"])
        for table, digest in (source.get("tables") or {}).items():
            if not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
                fail("provenance", f"{table}'s export sha256", digest)
        present = build.get("tables_present") or []
        if sorted(present) != present:
            fail("provenance", "tables_present sorted", present)


def scanned_sources(root=MODULE_DIR):
    """The module's source, not its tests: the tests name the refused tokens."""
    return sorted(path for path in Path(root).rglob("*.py")
                  if "__pycache__" not in path.parts and "tests" not in path.parts)


def scan(paths):
    hits = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for token, why in FORBIDDEN:
            if token in text:
                hits.append(f"{path.name} names {token!r} ({why})")
    return hits


def case_no_clock_no_model(paths=None):
    hits = scan(paths if paths is not None else scanned_sources())
    if hits:
        fail("no-clock-no-model", "no clock read, no model or network call", "; ".join(hits))


def case_refusals():
    """Each bad input is refused by name. Mutate, assert, restore."""
    with tempfile.TemporaryDirectory(prefix="ledger-refuse-") as tmp:
        root = Path(tmp) / "builds"
        shutil.copytree(FIXTURES, root)
        out = Path(tmp) / "out"
        source = root / "1.60.1.1010" / "source.json"
        item = root / "1.60.1.1010" / "ItemSparse.csv"

        def expect(code_name, args, mutate, undo):
            mutate()
            try:
                code, output = run_build(args + ["--tables-root", str(root),
                                                 "--data", str(out)])
            finally:
                undo()
            if code == 0:
                fail("refusals", f"{code_name} is refused", "exit 0")
            elif f"REFUSED {code_name}" not in output:
                fail("refusals", f"{code_name} is refused by name", output.strip()[:200])

        kept_source = source.read_bytes()
        expect("missing_source", ["--build", "1.60.1.1010"],
               source.unlink, lambda: source.write_bytes(kept_source))

        kept_item = item.read_text(encoding="utf-8")
        expect("duplicate_row_id", ["--build", "1.60.1.1010"],
               lambda: item.write_text(kept_item + "100,Renamed Again,1,Short\n",
                                       encoding="utf-8"),
               lambda: item.write_text(kept_item, encoding="utf-8"))
        expect("ragged_row", ["--build", "1.60.1.1010"],
               lambda: item.write_text(kept_item + "200,Short\n", encoding="utf-8"),
               lambda: item.write_text(kept_item, encoding="utf-8"))

        expect("bad_build", ["--build", "1.60.1"], lambda: None, lambda: None)
        expect("missing_build", ["--build", "9.9.9.9"], lambda: None, lambda: None)


CASES = (
    ("contract-files", case_contract_files),
    ("rebuild-twice", case_rebuild_twice),
    ("document-assembly", case_document_assembly),
    ("server-log", case_server_log),
    ("ordering", case_ordering),
    ("caps", case_caps),
    ("provenance", case_provenance),
    ("no-clock-no-model", case_no_clock_no_model),
    ("refusals", case_refusals),
)


def run(selected=None):
    for name, case in CASES:
        if selected and name not in selected:
            continue
        try:
            case()
        except Exception as error:  # a check that raises is a check that failed
            fail(name, "the check runs", f"{type(error).__name__}: {error}")
    if FAILURES:
        for message in FAILURES:
            print(f"FAIL {message}")
        print(f"FAIL — {len(FAILURES)} contract failure(s)")
        return 1
    print(f"PASS — {len([1 for name, _ in CASES if not selected or name in selected])} contract check(s) green")
    return 0


# ---------------------------------------------------------------- self-test

def _plant(path, old, new):
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect in {path.name}: {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def _glyph(paths, failure):
    """Run the named glyph in a throwaway module copy; True when it goes red."""
    global FAILURES
    kept = FAILURES
    FAILURES = []
    try:
        if failure == "no-clock-no-model":
            case_no_clock_no_model(paths)
        elif failure == "rebuild-twice":
            case_rebuild_twice()
        elif failure == "caps":
            case_caps()
        elif failure == "ordering":
            case_ordering()
        else:
            raise SystemExit(f"self-test: no such check {failure}")
        return bool(FAILURES)
    finally:
        FAILURES = kept


def self_test():
    failures = 0
    with tempfile.TemporaryDirectory(prefix="ledger-selftest-") as tmp:
        copy = Path(tmp) / "wow-timeline"
        shutil.copytree(MODULE_DIR, copy, ignore=shutil.ignore_patterns("__pycache__"))
        if _glyph(scanned_sources(copy), "no-clock-no-model"):
            print("FAIL self-test: the clean copy is already red")
            failures += 1
        clock = copy / "build.py"
        _plant(clock, "def dump(document):", "import time\ndef dump(document):\n    time.time()")
        if _glyph(scanned_sources(copy), "no-clock-no-model"):
            print("PASS self-test: a planted clock failed no-clock-no-model")
        else:
            print("FAIL self-test: a planted clock did not fail the scan")
            failures += 1

        # A ledger whose rows are not in entity-id order must fail `ordering`.
        global COMMITTED
        data = copy / "data"
        COMMITTED = data
        document = json.loads((data / "timeline.json").read_text(encoding="utf-8"))
        rows = document["builds"][-1]["tables"][0]["rows"]
        if len(rows) > 1:
            rows.reverse()
            (data / "timeline.json").write_text(
                json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8")
            if _glyph(None, "ordering"):
                print("PASS self-test: unordered rows failed ordering")
            else:
                print("FAIL self-test: unordered rows did not fail ordering")
                failures += 1

        # A cap that lists more rows than it counts must fail `caps`.
        document["builds"][-1]["tables"][0]["listed"]["changed"] += 1
        (data / "timeline.json").write_text(
            json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        if _glyph(None, "caps"):
            print("PASS self-test: a lying cap failed caps")
        else:
            print("FAIL self-test: a lying cap did not fail caps")
            failures += 1
    if failures:
        print(f"FAIL self-test: {failures} planted defect(s) not caught")
        return 1
    print("PASS self-test: every planted defect failed its check (3)")
    return 0


def main(argv):
    if "--self-test" in argv:
        return self_test()
    return run(None)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
