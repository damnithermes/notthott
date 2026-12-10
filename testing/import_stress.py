#!/usr/bin/env python3
"""Mutation stress harness for wow_character_sync.py.

Every case builds a Notthott-shaped dump, runs the *real* importer inside a
throwaway --root sandbox with --no-render, and asserts the contract:

  * exit code and manifest.ok match what that input deserves
  * a failing character never takes down the other characters
  * a failed run writes no hash (so the next run retries)
  * a duplicate slug never overwrites a folder and never reports ok
  * no case ends in a traceback; parse errors exit 2 with a one-line message
  * one folder per character, roster count equals character count

Run:  python3 testing/import_stress.py [--with-real] [--keep] [--verbose] [--self-test]

--with-real also imports every Notthott*.lua and legacy HermesAddon*.lua in
~/.hermes/attachments in
dry-run mode and asserts ok. --keep leaves the sandbox tree for inspection.
--self-test plants the defects this harness exists to report (a sandbox that
cannot accept an import, two runs sharing one sandbox) and requires each to
turn a check red with the importer's own error attached.

Every run gets its own sandbox under a per-process directory. The self-hosted
runners and the dispatched workers on this host all share one $HOME, so a fixed
path let each run delete another run's character tree mid-import: the harness
died on a path that had just vanished, and the importer exited rc=1 with zero
folders, which read as a mysterious scale failure instead of a collision.
"""
import argparse
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

IMPORTER = (Path(__file__).resolve().parent.parent
            / "wow-sync/router/scripts/wow_character_sync.py")
SCRATCH = Path.home() / ".hermes/cache/scratch/import-stress"
REAL_DUMPS = Path.home() / ".hermes/attachments"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dumps"
# The pre-0.26 capture, still written as `HermesAddonDB = {`. Committed so
# "an old dump still imports" is a case, not a promise.
LEGACY_FIXTURE = FIXTURES / "HermesAddon-fixture.lua"

# ----------------------------------------------------------------- lua emitter
def lua(value, indent=0):
    pad = "\t" * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        rows = [f'{pad}\t["{k}"] = {lua(v, indent + 1)},' for k, v in value.items()]
        return "\n".join(["{"] + rows + [pad + "}"])
    if isinstance(value, (list, tuple)):
        if not value:
            return "{}"
        rows = [f"{pad}\t{lua(v, indent + 1)}," for v in value]
        return "\n".join(["{"] + rows + [pad + "}"])
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "nil"
    if isinstance(value, (int, float)):
        return repr(value)
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def dump(chars, install=None):
    payload = {"characters": chars}
    if install is not None:
        payload["NotthottInstall"] = install
    return "NotthottDB = " + lua(payload) + "\n"


def char(name, members=None, quests=(), gear=(), profs=(), level=49,
         cls="Mage", money: object = 123456, reps=None, open_quests=None, **identity):
    ch = {"name": name, "class": cls, "level": level, "race": "Human",
          "faction": "Alliance", "zone": "Felwood", "moneyCopper": money}
    ch.update(identity)
    block: dict = {"character": ch, "completedQuests": {str(q): q for q in quests}}
    if open_quests is not None:
        block["quests"] = list(open_quests)
    if reps is not None:
        block["reputation"] = reps
    if members is not None:
        block["guild"] = {"name": "Test Guild",
                          "members": {str(i + 1): {"name": m} for i, m in enumerate(members)}}
    if gear:
        block["equipment"] = [{"slot": s, "name": n, "quality": 2, "id": 1000 + i}
                              for i, (s, n) in enumerate(gear)]
    if profs:
        block["professions"] = [{"name": p, "skillID": sid, "rank": 300, "maxRank": 300}
                                for p, sid in profs]
    block["talents"] = {"trees": [{"name": "Fire", "points": 30}]}
    return block


# ------------------------------------------------------------------- runner
class Harness:
    def __init__(self, keep=False, verbose=False, root=None):
        self.keep = keep
        self.verbose = verbose
        self.failures = []
        self.cases = 0
        self.last = None
        if root is None:
            try:
                SCRATCH.mkdir(parents=True, exist_ok=True)
                root = tempfile.mkdtemp(prefix=f"import-stress-{os.getpid()}-", dir=SCRATCH)
            except OSError as exc:
                sys.exit(f"import_stress: cannot create a sandbox under {SCRATCH}: {exc}")
        self.root = Path(root)

    def run(self, case, text, args=(), timeout=300, raw_bytes=None, prepare=None):
        base = self.root / case
        if base.exists():
            shutil.rmtree(base)
        root = base / "root"
        (root / "wow-sync/state").mkdir(parents=True)
        if prepare:
            prepare(root)
        path = base / "dump.lua"
        if raw_bytes is not None:
            path.write_bytes(raw_bytes)
        else:
            path.write_text(text, encoding="utf-8", newline="")
        cmd = [sys.executable, str(IMPORTER), "--dump", str(path),
               "--root", str(root), "--no-render", "--force", *args]
        t0 = time.time()
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        elapsed = time.time() - t0
        out = proc.stdout
        try:
            manifest = json.loads(out)
        except json.JSONDecodeError:
            manifest = None
        folder_root = root / "wow-character"
        folders = sorted(p.name for p in folder_root.iterdir()) if folder_root.is_dir() else []
        roster_path = root / "wow-sync/router/characters.json"
        roster = json.loads(roster_path.read_text()) if roster_path.exists() else None
        result = {
            "case": case, "rc": proc.returncode, "manifest": manifest,
            "folders": folders, "roster": roster, "stdout": out, "stderr": proc.stderr,
            "dump": path,
            "traceback": "Traceback (most recent call last)" in proc.stderr,
            "hash": (root / "wow-sync/state/hermesaddon-last-hash").exists(),
            "seconds": round(elapsed, 2), "root": root,
        }
        if self.verbose:
            print(f"    rc={result['rc']} ok={(manifest or {}).get('ok')} "
                  f"folders={folders} {result['seconds']}s")
        self.last = result
        return result

    @staticmethod
    def diagnose(result):
        """Why a run failed, in the importer's own words.

        A per-character failure is named in the manifest (`characters[].error`,
        e.g. a refused write or a slug collision) and stderr carries only notes,
        so the manifest is read first and stderr is the fallback.
        """
        if not result or result.get("rc", 0) == 0:
            return ""
        manifest = result.get("manifest") or {}
        cause = "; ".join(f"{c.get('character')}: {c['error']}"
                          for c in manifest.get("characters") or [] if c.get("error"))
        if not cause:
            lines = (result.get("stderr") or "").strip().splitlines()
            cause = (" | ".join(lines[-4:]) if lines
                     else (manifest.get("item_table") or {}).get("error")
                     or "(no stderr, no manifest error)")
        notes = [f"importer rc={result['rc']}: {cause}"]
        if not result.get("folders"):
            notes.append("wrote no character folder, so nothing was imported")
        return " — " + "; ".join(notes)

    def check(self, case, cond, detail="", result=None):
        """Record one assertion.

        When the check describes the case just run (same name), its result is
        picked up automatically so a red line carries the importer's own error
        and never reports a bare `rc=1` with no cause.
        """
        if result is None and self.last and self.last["case"] == case:
            result = self.last
        self.cases += 1
        if cond:
            print(f"PASS  {case}")
        else:
            detail = f"{detail}{self.diagnose(result)}"
            self.failures.append(f"{case}: {detail}")
            print(f"FAIL  {case}  {detail}")

    def assert_no_traceback(self, case, result):
        self.check(case, not result["traceback"],
                   f"traceback: {result['stderr'].strip().splitlines()[-1:]}", result=result)


def entries_by_key(manifest):
    return {c["character"]: c for c in (manifest or {}).get("characters") or []}


def self_test():
    """Plant the two defects this harness exists to report, and require each to
    turn a check red with its cause attached.

    Both are the shape of a real incident: two runs sharing one sandbox read as
    a scale failure (`rc=1 folders=0` in 2.8 s), and a sandbox that refuses the
    import read as the same thing. A harness that cannot name either is the
    reason the flake survived as a mystery.
    """
    problems = []

    def require(name, cond, detail=""):
        print(f"{'PASS' if cond else 'FAIL'}  self_test_{name}"
              + (f"  {detail}" if not cond else ""))
        if not cond:
            problems.append(name)

    SCRATCH.mkdir(parents=True, exist_ok=True)

    # (a) Every run gets its own sandbox. Two processes asking must get two
    #     different directories, or they delete each other's trees again.
    roots = []
    for _ in range(2):
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--print-root"],
                              capture_output=True, text=True, timeout=120)
        roots.append(proc.stdout.strip())
    require("sandbox_is_per_process",
            all(roots) and roots[0] != roots[1], f"roots={roots}")

    # (b) A sandbox that cannot accept the import is a named failure — rc, the
    #     importer's own words and "wrote no character folder" — not a bare
    #     `rc=1` that reads as a slow test.
    h = Harness()

    def read_only(root):
        (root / "wow-character").mkdir()
        (root / "wow-character").chmod(0o555)

    try:
        r = h.run("planted_read_only",
                  dump({"Locked-6796": char("Locked", nameFull="Locked Out")}),
                  prepare=read_only)
    finally:
        folder = h.root / "planted_read_only/root/wow-character"
        if folder.is_dir():
            folder.chmod(0o755)
    h.check("planted_read_only",
            r["rc"] != 0 and "permission" in (r.get("stderr") or "").lower())
    said = h.failures[0] if h.failures else ""
    shutil.rmtree(h.root, ignore_errors=True)
    require("planted_failure_is_named",
            "importer rc=" in said and "wrote no character folder" in said
            and "permission" in said.lower(),
            f"failure line={said!r}")

    print("\nevery planted defect was reported" if not problems
          else f"\n{len(problems)} planted defect(s) went unreported")
    return 1 if problems else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-real", action="store_true",
                    help="also dry-run every Notthott*.lua and legacy HermesAddon*.lua "
                         "in ~/.hermes/attachments")
    ap.add_argument("--keep", action="store_true", help="keep the sandbox tree")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="plant the defects this harness must report and require each to fail")
    ap.add_argument("--print-root", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    h = Harness(keep=args.keep, verbose=args.verbose)
    if args.print_root:
        print(h.root)
        shutil.rmtree(h.root, ignore_errors=True)
        return 0
    if args.keep:
        print(f"sandbox: {h.root}")
    else:
        # A crash mid-suite must not leave a sandbox behind for the next run.
        atexit.register(shutil.rmtree, h.root, ignore_errors=True)
    good = list(range(1, 51))

    # 1. Happy path
    r = h.run("happy", dump({"Douglas-6796": char(
        "Douglas", ["Douglas Falcon"], good, [("head", "Cap"), ("chest", "Robe")],
        [("Tailoring", 197)])}))
    h.check("happy", r["rc"] == 0 and r["manifest"]["ok"]
            and r["folders"] == ["douglas-falcon"]
            and (r["roster"] or {}).get("count") == 1, f"rc={r['rc']} folders={r['folders']}")
    h.assert_no_traceback("happy", r)

    # 1b. A dump written before the rename adopts the reader, not the other way
    #     round: `HermesAddonDB = {` is the real pre-0.26 capture and it must
    #     import with no rewrite, both characters and all.
    r = h.run("legacy_root", LEGACY_FIXTURE.read_text(encoding="utf-8"))
    h.check("legacy_root", r["rc"] == 0 and r["manifest"]["ok"]
            and r["folders"] == ["douglas-falcon", "elan-sleazebagano"],
            f"rc={r['rc']} ok={(r['manifest'] or {}).get('ok')} folders={r['folders']}")
    h.assert_no_traceback("legacy_root", r)

    # 2. Empty character: no guild, quests, gear or professions
    r = h.run("empty_char", dump({"Elan-6796": char("Elan")}))
    h.check("empty_char", r["rc"] == 0 and r["manifest"]["ok"]
            and r["folders"] == ["elan"], f"rc={r['rc']}")

    # 3. Duplicate + unsorted quest ids collapse to one set
    r = h.run("dup_quests", dump({"Dup-6796": char("Dup", ["Dup Hero"], [50, 10, 10, 30, 30, 50, 20])}))
    e = entries_by_key(r["manifest"]).get("Dup-6796") or {}
    h.check("dup_quests", r["rc"] == 0 and e.get("completed") == 4,
            f"completed={e.get('completed')}")

    # 3b. The installation id. Addon 0.25.0 names its installation once; the
    #     importer records it as `<slug>/.install-id`, two dumps from one
    #     installation agree, two installations never do, and the value appears
    #     in no other file and in neither output stream.
    install_a = "6b1d0f4a92ce73b58d10af6e2c4b9a07"
    install_b = "1f0c9e2d4a6b8c1d3e5f70912a4b6c8d"

    def recorded_id(result, slug):
        path = result["root"] / "wow-character" / slug / ".install-id"
        return path.read_text(encoding="utf-8").strip() if path.exists() else None

    r = h.run("install_recorded", dump(
        {"Insta-6796": char("Insta", nameFull="Insta Same", quests=[1])}, install=install_a))
    folder = r["root"] / "wow-character/insta-same"
    leaks = [p.name for p in folder.iterdir()
             if p.is_file() and p.name != ".install-id"
             and install_a in p.read_text(encoding="utf-8", errors="replace")] if folder.is_dir() else []
    h.check("install_recorded",
            r["rc"] == 0 and r["manifest"]["ok"]
            and recorded_id(r, "insta-same") == install_a
            and install_a not in r["stdout"] and install_a not in r["stderr"]
            and not leaks,
            f"rc={r['rc']} recorded={recorded_id(r, 'insta-same')!r} leaks={leaks} "
            f"in_output={install_a in r['stdout'] or install_a in r['stderr']}")
    h.assert_no_traceback("install_recorded", r)

    # A second dump from the same installation, a different character: same id.
    r2 = h.run("install_shared", dump(
        {"Other-6796": char("Other", nameFull="Other Same", quests=[2])}, install=install_a))
    h.check("install_shared",
            r2["rc"] == 0 and recorded_id(r2, "other-same") == install_a,
            f"rc={r2['rc']} recorded={recorded_id(r2, 'other-same')!r}")

    # A different installation never collides with the first.
    r3 = h.run("install_distinct", dump(
        {"Third-6796": char("Third", nameFull="Third Same", quests=[3])}, install=install_b))
    h.check("install_distinct",
            r3["rc"] == 0 and recorded_id(r3, "third-same") == install_b
            and install_b != install_a,
            f"rc={r3['rc']} recorded={recorded_id(r3, 'third-same')!r}")

    # A pre-change dump (no key) imports unchanged and records no installation.
    r4 = h.run("install_absent", dump(
        {"Plain-6796": char("Plain", nameFull="Plain Jane", quests=[4])}))
    h.check("install_absent",
            r4["rc"] == 0 and r4["manifest"]["ok"]
            and recorded_id(r4, "plain-jane") is None,
            f"rc={r4['rc']} recorded={recorded_id(r4, 'plain-jane')!r}")

    # A malformed value is absent, never repaired into an id.
    r5 = h.run("install_malformed", dump(
        {"Junk-6796": char("Junk", nameFull="Junk Id", quests=[5])}, install="NOT-AN-ID"))
    h.check("install_malformed",
            r5["rc"] == 0 and r5["manifest"]["ok"]
            and recorded_id(r5, "junk-id") is None,
            f"rc={r5['rc']} recorded={recorded_id(r5, 'junk-id')!r}")

    # The file follows the capture that wrote it: a later dump with no key
    # removes the id, so an old capture's installation does not stand for one
    # that never named it.
    def seed_install(root):
        folder = root / "wow-character/plain-jane"
        folder.mkdir(parents=True)
        (folder / ".install-id").write_text(install_a + "\n", encoding="utf-8")

    r6 = h.run("install_dropped_without_key", dump(
        {"Plain-6796": char("Plain", nameFull="Plain Jane", quests=[4])}),
        prepare=seed_install)
    h.check("install_dropped_without_key",
            r6["rc"] == 0 and r6["manifest"]["ok"]
            and recorded_id(r6, "plain-jane") is None,
            f"rc={r6['rc']} recorded={recorded_id(r6, 'plain-jane')!r}")

    # 4. Malformed quest values are counted and skipped, never crash the run
    bad = char("Bad", ["Bad Hero"], good)
    bad["completedQuests"] = {"1": 1, "2": None, "3": False, "4": "abc",
                              "5": 2.5, "6": -5, "7": {"x": 1}, "8": "9"}
    r = h.run("bad_quests", dump({"Bad-6796": bad}))
    e = entries_by_key(r["manifest"]).get("Bad-6796") or {}
    h.check("bad_quests", r["rc"] == 0 and r["manifest"]["ok"]
            and e.get("ignored_values") == 4 and e.get("completed") == 3,
            f"rc={r['rc']} ignored={e.get('ignored_values')} completed={e.get('completed')}")
    h.assert_no_traceback("bad_quests", r)

    # 4b. The open quest log survives the round trip. The done-set alone cannot
    #     show a quest the player is holding, which is how a complete breadcrumb
    #     (Little Pamela) sat in the log while the follow-on it unlocks was
    #     invisible to every consumer. A malformed row is counted, not coerced.
    held = [
        {"id": 5050, "title": "Good Luck Charm", "level": 52, "zone": "Western Plaguelands",
         "complete": True,
         "objectives": [{"text": "Return the half-charm", "have": 1, "need": 1, "done": True}]},
        {"id": 5142, "title": "Little Pamela", "level": 55, "zone": "Western Plaguelands",
         "complete": True, "objectives": []},
        {"id": 5149, "title": "Pamela's Doll", "level": 55, "zone": "Eastern Plaguelands",
         "objectives": [{"text": "0/1 Pamela's Doll", "have": 0, "need": 1, "done": False}]},
        "not a table", {"title": "no id"}, {"id": True},
    ]
    r = h.run("open_log", dump({"Log-6796": char("Log", ["Log Hero"], good, open_quests=held)}))
    e = entries_by_key(r["manifest"]).get("Log-6796") or {}
    doc_path = (Path(e.get("folder") or "") / "log-completed-quests.json") if e.get("folder") else None
    doc = (json.loads(doc_path.read_text(encoding="utf-8"))
           if doc_path and doc_path.exists() else {})
    log_rows = doc.get("log") or []
    by_id = {row["id"]: row for row in log_rows if isinstance(row, dict)}
    h.check("open_log",
            r["rc"] == 0 and r["manifest"]["ok"]
            and [row["id"] for row in log_rows] == [5050, 5142, 5149]
            and doc.get("log_dropped") == 3
            and (by_id.get(5142) or {}).get("complete") is True
            and (by_id.get(5149) or {}).get("objectives") ==
            [{"text": "0/1 Pamela's Doll", "have": 0, "need": 1, "done": False}]
            and e.get("log_rows") == 3 and e.get("log_dropped") == 3,
            f"rc={r['rc']} log={[row.get('id') for row in log_rows]} "
            f"dropped={doc.get('log_dropped')} entry={e.get('log_rows')}")
    h.assert_no_traceback("open_log", r)

    # 5. Duplicate gear slots fail loudly instead of dropping an item quietly
    dup = char("Gear", ["Gear Guy"], good)
    dup["equipment"] = [{"slot": "head", "name": "A", "id": 1},
                        {"slot": "head", "name": "B", "id": 2},
                        {"slot": "chest", "name": "C", "id": 3}]
    r = h.run("dup_gear_slots", dump({"Gear-6796": dup}))
    h.check("dup_gear_slots", r["rc"] == 1 and r["manifest"]["ok"] is False,
            f"rc={r['rc']} ok={(r['manifest'] or {}).get('ok')}")

    # 6. Two characters resolving to one slug must fail, not overwrite
    coll = {"Money-6796": char("Money", ["Money Bananastand"], [1, 2]),
            "Money-6797": char("Money", ["Money Bananastand"], [3, 4])}
    r = h.run("slug_collision", dump(coll))
    ents = entries_by_key(r["manifest"])
    h.check("slug_collision",
            r["rc"] == 1 and r["manifest"]["ok"] is False and r["folders"] == []
            and all(e.get("mode") == "failed" and "collides" in (e.get("error") or "")
                    for e in ents.values()) and not r["hash"],
            f"rc={r['rc']} folders={r['folders']} entries={list(ents.values())}")

    # 7. Accent-stripping collision (Éowyn / Owyn) behaves the same way
    acc = {"Éowyn-6796": char("Éowyn", ["Éowyn of Rohan"], [1]),
           "Owyn-6796": char("Owyn", ["Owyn of Rohan"], [2])}
    r = h.run("accent_collision", dump(acc))
    h.check("accent_collision",
            r["rc"] == 1 and r["manifest"]["ok"] is False and r["folders"] == [],
            f"rc={r['rc']} folders={r['folders']}")

    # 8. Reserved folder name is refused with a manifest entry, not a bare exit
    r = h.run("reserved_name", dump({"Router-6796": char("Router")}))
    ents = entries_by_key(r["manifest"])
    h.check("reserved_name",
            r["rc"] == 1 and r["folders"] == []
            and "reserved" in (ents.get("Router-6796", {}).get("error") or ""),
            f"entries={list(ents.values())}")

    # 9. Non-table character block is a manifest failure, not an AttributeError
    r = h.run("string_block", 'NotthottDB = {["characters"] = {["Str-6796"] = "oops"}}\n')
    ents = entries_by_key(r["manifest"])
    h.check("string_block",
            r["rc"] == 1 and "not a table" in (ents.get("Str-6796", {}).get("error") or ""),
            f"entries={list(ents.values())}")
    h.assert_no_traceback("string_block", r)

    # 10. Garbage moneyCopper is tolerated
    r = h.run("bad_money", dump({"Coins-6796": char("Coins", ["Coins Hero"], [1],
                                                    money="lots")}))
    h.check("bad_money", r["rc"] == 0 and r["manifest"]["ok"], f"rc={r['rc']}")

    # 11. One bad character must not abort the rest of the dump
    two = {"Aaa-6796": char("Aaa", ["Aaa Hero"], good),
           "Zzz-6796": char("Zzz", ["Zzz Hero"], good)}
    r = h.run("multi_char", dump(two))
    h.check("multi_char", r["rc"] == 0 and len(r["folders"]) == 2
            and (r["roster"] or {}).get("count") == 2, f"folders={r['folders']}")

    # 12. Parse failures: clean exit 2 with a named code, no traceback
    full = dump({"Trunc-6796": char("Trunc", ["Trunc Hero"], good * 20)})
    for case, payload, code in (
            ("truncated", full[: len(full) // 2].encode(), "dump_unparseable"),
            ("empty_table", b'NotthottDB = {["characters"] = {}}\n',
             "dump_no_characters"),
            ("array_chars", ('NotthottDB = {["characters"] = {'
                             + lua(char("Arr", ["Arr Hero"], [1])) + '}}\n').encode(),
             "dump_not_a_table")):
        r = h.run(case, None, raw_bytes=payload)
        named = f"ERROR {code}:" in r["stderr"]
        h.check(case, r["rc"] == 2 and not r["traceback"] and r["manifest"] is None
                and named,
                f"rc={r['rc']} named={named} "
                f"stderr={r['stderr'].strip().splitlines()[-1:]}")

    # 13. Invalid UTF-8 is a clean error, not a UnicodeDecodeError traceback
    raw = dump({"Bytes-6796": char("Bytes", ["Bytes Hero"], [1])}).encode()
    raw = raw.replace(b"Bytes", b"B\xffytes", 1)
    r = h.run("bad_utf8", None, raw_bytes=raw)
    h.check("bad_utf8", r["rc"] == 2 and not r["traceback"]
            and "ERROR dump_unparseable:" in r["stderr"],
            f"rc={r['rc']} stderr={r['stderr'].strip().splitlines()[-1:]}")
    h.assert_no_traceback("bad_utf8", r)

    # 13b. The adversarial set a public upload makes relevant. A dump is now
    # read straight from a stranger's browser, so each of these ends as a named
    # refusal: no traceback, the process exits on its own (no OOM kill), no
    # folder, no hash, and inside a time budget.
    def refuses(case, payload, code, seconds=20):
        r = h.run(case, None, raw_bytes=payload, timeout=240)
        named = f"ERROR {code}:" in r["stderr"]
        h.check(case,
                r["rc"] == 2 and named and not r["traceback"]
                and r["folders"] == [] and not r["hash"] and r["seconds"] < seconds,
                f"rc={r['rc']} named={named} folders={r['folders']} "
                f"{r['seconds']}s {r['stderr'].strip().splitlines()[-1:]}")

    refuses("deep_nesting_10k",
            b"NotthottDB = " + b"{" * 10000 + b"}" * 10000 + b"\n",
            "dump_too_deep")
    refuses("unbalanced_string",
            b'NotthottDB = {["characters"] = {["A-1"] = {["character"] = '
            b'{["name"] = "Dou{glas}}}}', "dump_unparseable")
    refuses("repeated_keys_50mb",
            b'NotthottDB = {["characters"] = {' + b'["k"]=1,' * 6_500_000,
            "dump_too_large")
    refuses("million_characters",
            b'NotthottDB = {["characters"] = {'
            + b",".join(b'["c%d"]={}' % index for index in range(1_000_000))
            + b"}}", "dump_too_large")
    refuses("characters_over_cap",
            b'NotthottDB = {["characters"] = {'
            + b",".join(b'["c%d-1"]={}' % index for index in range(500)) + b"}}",
            "dump_too_many_characters")
    refuses("not_a_table", b"NotthottDB = 42\n", "dump_not_a_table")
    refuses("zero_characters", b'NotthottDB = {["characters"] = {}}\n',
            "dump_no_characters")

    # 13c. Braces inside a string are data, not structure.
    r = h.run("braces_in_string", dump({"Dou{glas}-6796": char("Dou{glas}")}))
    h.check("braces_in_string", r["rc"] == 0 and r["manifest"]["ok"]
            and r["folders"] == ["dou-glas"], f"folders={r['folders']}")

    # 14. Idempotent re-import says unchanged and writes nothing
    idem = dump({"Idem-6796": char("Idem", ["Idem Hero"], good)})
    r1 = h.run("idempotent", idem)
    root = r1["root"]
    proc = subprocess.run([sys.executable, str(IMPORTER), "--dump",
                           str(r1["dump"]),
                           "--root", str(root), "--no-render"],
                          capture_output=True, text=True)
    h.check("idempotent", r1["rc"] == 0 and "unchanged:" in proc.stdout,
            f"second run stdout={proc.stdout.strip()[:80]!r} stderr={proc.stderr.strip()[:120]!r}")

    # 15. Hash gate no longer hides a folder deleted after import
    shutil.rmtree(root / "wow-character/idem-hero", ignore_errors=True)
    proc = subprocess.run([sys.executable, str(IMPORTER), "--dump",
                           str(r1["dump"]),
                           "--root", str(root), "--no-render"],
                          capture_output=True, text=True)
    h.check("hash_gate_recovers",
            (root / "wow-character/idem-hero").is_dir() and "missing" in proc.stderr,
            f"restored={(root / 'wow-character/idem-hero').is_dir()} "
            f"stderr={proc.stderr.strip()[:100]!r}")

    # 16. Scale: 40 characters x 2000 quests (80k quest entries)
    scale = {f"Scale{i}-6796": char(f"Scale{i}", [f"Scale{i} Hero"],
                                    range(i * 100, i * 100 + 2000)) for i in range(40)}
    r = h.run("scale_40x2000", dump(scale), timeout=300)
    h.check("scale_40x2000", r["rc"] == 0 and r["manifest"]["ok"]
            and len(r["folders"]) == 40 and r["seconds"] < 120,
            f"rc={r['rc']} folders={len(r['folders'])} {r['seconds']}s")

    # 17. One character with 50k quests
    r = h.run("scale_50k_quests", dump({"Big-6796": char("Big", ["Big Hero"], range(1, 50001))}),
              timeout=300)
    h.check("scale_50k_quests",
            r["rc"] == 0 and r["manifest"]["ok"] and r["folders"] == ["big-hero"]
            and r["seconds"] < 120,
            f"rc={r['rc']} folders={r['folders']} ok={(r['manifest'] or {}).get('ok')} "
            f"{r['seconds']}s")

    # 18. Real dumps, dry-run only (never writes: no hash, no folders).
    #     Both names: the operator's captures predate the rename.
    if args.with_real:
        for path in sorted(set(REAL_DUMPS.glob("Notthott*.lua"))
                           | set(REAL_DUMPS.glob("HermesAddon*.lua"))):
            base = h.root / f"real_{path.stem}"
            if base.exists():
                shutil.rmtree(base)
            root = base / "root"
            (root / "wow-sync/state").mkdir(parents=True)
            proc = subprocess.run([sys.executable, str(IMPORTER), "--dump", str(path),
                                   "--root", str(root), "--no-render", "--force", "--dry-run"],
                                  capture_output=True, text=True, timeout=300)
            try:
                man = json.loads(proc.stdout)
            except json.JSONDecodeError:
                man = None
            h.check(f"real_{path.name}",
                    proc.returncode == 0 and (man or {}).get("ok") is True
                    and not (root / "wow-character").exists(),
                    f"rc={proc.returncode} ok={(man or {}).get('ok')}")

    # 19. Surname straight from the client (UnitFullName), no guild roster needed
    r = h.run("name_from_client", dump({"Elan-6796": char("Elan", nameFull="Elan Falcon")}))
    rows = (r["roster"] or {}).get("characters") or [{}]
    e = entries_by_key(r["manifest"]).get("Elan-6796") or {}
    h.check("name_from_client", r["rc"] == 0 and r["manifest"]["ok"]
            and r["folders"] == ["elan-falcon"] and rows[0].get("surname") == "Falcon"
            and rows[0].get("name_complete") is True and e.get("name_complete") is True,
            f"folders={r['folders']} rows={rows} entry={e}")

    # 20. The client's surname separator never reaches a slug or the roster
    r = h.run("name_separator", dump({"Elan-6796": char("Elan", nameFull="Elan\ue000Falcon")}))
    h.check("name_separator", r["rc"] == 0 and r["folders"] == ["elan-falcon"],
            f"folders={r['folders']}")

    # 21. A client full name for somebody else is ignored, roster wins
    r = h.run("name_mismatch",
              dump({"Elan-6796": char("Elan", ["Elan Falcon"], nameFull="Mallory Quinn")}))
    h.check("name_mismatch", r["rc"] == 0 and r["folders"] == ["elan-falcon"],
            f"folders={r['folders']}")

    # 22. A folder slugged by given name alone moves to the full-name slug
    def seed_legacy(root):
        legacy = root / "wow-character/elan"
        legacy.mkdir(parents=True)
        (legacy / "elan-completed-quests.json").write_text(json.dumps(
            {"character": "Elan-6796", "completed_count": 0, "resolved": 0,
             "unresolved_ids": [], "quests": []}), encoding="utf-8", newline="")

    r = h.run("slug_migration",
              dump({"Elan-6796": char("Elan", nameFull="Elan Falcon", quests=[1, 2])}),
              prepare=seed_legacy)
    e = entries_by_key(r["manifest"]).get("Elan-6796") or {}
    h.check("slug_migration", r["rc"] == 0 and r["folders"] == ["elan-falcon"]
            and e.get("migrated_from") == "elan" and e.get("mode") == "updated",
            f"folders={r['folders']} entry={e}")

    # 23. The who-list section resolves the surname when the character block has none
    blk = char("Elan")
    blk["who"] = {"full": "Elan Cooldown"}
    r = h.run("name_from_who", dump({"Elan-6796": blk}))
    e = entries_by_key(r["manifest"]).get("Elan-6796") or {}
    h.check("name_from_who", r["rc"] == 0 and r["folders"] == ["elan-cooldown"]
            and e.get("name_complete") is True,
            f"folders={r['folders']} entry={e}")

    # 24. A cold item cache (login seed) keeps gear by id instead of reporting 0 slots
    cold = char("Cold", nameFull="Cold Cache", gear=[("head", ""), ("chest", "")])
    cold["equipment"] = [{"slot": "head", "id": 5001, "name": ""},
                         {"slot": "chest", "id": 5002}]
    cold["character"].pop("zone", None)
    r = h.run("cold_item_cache", dump({"Cold-6796": cold}))
    report = (r["root"] / "wow-character/cold-cache/COLD-CACHE-STATE-REPORT.md")
    text = report.read_text(encoding="utf-8") if report.exists() else ""
    armory = r["root"] / "wow-character/cold-cache/wow-armory-cold-cache.json"
    gear = (json.loads(armory.read_text(encoding="utf-8")) or {}).get("gear", {}) if armory.exists() else {}
    h.check("cold_item_cache",
            r["rc"] == 0 and r["manifest"]["ok"]
            # 803877a names an id the client cannot answer `unresolved (client)`
            # instead of `id N (name unresolved)`; the slot and the id are what
            # this case is about, so assert both rather than the label's wording.
            # The label has two states and both are labelled, never blank: with a
            # local client table the id is `unresolved (client)`, and on a
            # checkout without one it is `name unresolved` (ATTRIBUTION.md — the
            # tables are not shipped).
            and "| Equipment | 2 slots: id 5001 (" in text
            and "id 5002 (" in text
            and ("(unresolved" in text or "(name unresolved)" in text)
            and "unknown at capture" in text
            and "unresolved" in str(gear.get("head", {}).get("name", "")),
            f"rc={r['rc']} report={text.splitlines()[11:14]} gear={gear}")

    # 25. Same quest set, moved snapshot: the report follows the new capture
    snap = char("Snap", nameFull="Snap Shot", quests=good, gear=[("head", "Cap")],
                money=500)
    snap["dumpedAt"] = 1796250000
    r = h.run("snapshot_moves", dump({"Snap-6796": snap}))
    root = r["root"]
    dump_path = r["dump"]
    report = root / "wow-character/snap-shot/SNAP-SHOT-STATE-REPORT.md"
    first = report.read_text(encoding="utf-8") if report.exists() else ""
    moved = char("Snap", nameFull="Snap Shot", quests=good, gear=[("head", "Cap")],
                 money=999900, zone="Tanaris")
    moved["dumpedAt"] = 1796253600
    moved["played"] = {"totalSeconds": 7200, "levelSeconds": 600}
    dump_path.write_text(dump({"Snap-6796": moved}), encoding="utf-8", newline="")

    def reimport():
        return subprocess.run([sys.executable, str(IMPORTER), "--dump", str(dump_path),
                               "--root", str(root), "--no-render", "--force"],
                              capture_output=True, text=True)

    proc = reimport()
    second = report.read_text(encoding="utf-8") if report.exists() else ""
    proc2 = reimport()
    third = report.read_text(encoding="utf-8") if report.exists() else ""
    try:
        entry3 = json.loads(proc2.stdout)["characters"][0]
    except (json.JSONDecodeError, KeyError, IndexError):
        entry3 = {}
    h.check("snapshot_moves",
            proc.returncode == 0 and proc2.returncode == 0
            and first != second
            and "Tanaris" in second and "99g 99s 0c" in second
            and "total 7200 s" in second
            and third == second and entry3.get("snapshot_changed") is False,
            f"moved={('Tanaris' in second, '99g 99s 0c' in second)} "
            f"stable={third == second} changed={entry3.get('snapshot_changed')}")

    # 26. The dump's reputation table lands as its own file, with the dump's rows
    reps = [
        {"name": "Stormwind", "standing": "Honored", "value": 7505,
         "ceiling": 12000, "floor": 6000},
        {"name": "Ironforge", "standing": "Friendly", "value": 5198,
         "ceiling": 6000, "floor": 3000},
        # A stance this build does not know is data, not a parse failure.
        {"name": "Gnomeregan Exiles", "standing": "Paragon", "value": 10, "ceiling": 20},
        # value > ceiling is written as captured: an importer that clamped it
        # would turn a client bug into plausible progress.
        {"name": "booty bay", "standing": "Neutral", "value": 5, "ceiling": 3},
        # No name: nothing to render, so it is counted and dropped.
        {"standing": "Neutral", "value": 1, "ceiling": 2},
        "not a table",
    ]
    r = h.run("reputations", dump({"Rep-6796": char(
        "Rep", nameFull="Rep Table", quests=good, reps=reps)}))
    path = r["root"] / "wow-character/rep-table/rep-reputations.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    e = entries_by_key(r["manifest"]).get("Rep-6796") or {}
    h.check("reputations",
            r["rc"] == 0 and r["manifest"]["ok"]
            and list(doc) == ["booty bay", "Gnomeregan Exiles", "Ironforge", "Stormwind"]
            and doc.get("Stormwind") == {"name": "Stormwind", "standing": "Honored",
                                         "value": 7505, "ceiling": 12000, "floor": 6000}
            and doc.get("Gnomeregan Exiles", {}).get("standing") == "Paragon"
            and doc.get("booty bay", {}).get("value") == 5
            and e.get("reputations") == 4 and e.get("reputation_dropped") == 2
            and "rep-reputations.json" in (e.get("wrote") or []),
            f"rc={r['rc']} keys={list(doc)} entry={e}")

    # 27. A dump without a reputation section writes no file, so a consumer reads
    # "no table recorded" instead of an empty table that means "no reputations".
    r = h.run("reputations_absent", dump({"Norep-6796": char(
        "Norep", nameFull="Norep Table", quests=good)}))
    folder = r["root"] / "wow-character/norep-table"
    files = sorted(p.name for p in folder.glob("*-reputations.json")) if folder.is_dir() else []
    h.check("reputations_absent",
            r["rc"] == 0 and r["manifest"]["ok"] and files == []
            and (folder / "norep-completed-quests.json").exists(),
            f"rc={r['rc']} files={files}")

    # 28. A later dump whose reputation section is gone removes the older table:
    # the old rows were not reconfirmed by this capture.
    root = r["root"]
    dump_path = r["dump"]
    dump_path.write_text(dump({"Norep-6796": char(
        "Norep", nameFull="Norep Table", quests=good, reps=[
            {"name": "Stormwind", "standing": "Honored", "value": 7505,
             "ceiling": 12000}])}), encoding="utf-8", newline="")
    first = subprocess.run([sys.executable, str(IMPORTER), "--dump", str(dump_path),
                            "--root", str(root), "--no-render", "--force"],
                           capture_output=True, text=True)
    seeded = (folder / "norep-reputations.json").exists()
    dump_path.write_text(dump({"Norep-6796": char(
        "Norep", nameFull="Norep Table", quests=good)}), encoding="utf-8", newline="")
    second = subprocess.run([sys.executable, str(IMPORTER), "--dump", str(dump_path),
                             "--root", str(root), "--no-render", "--force"],
                            capture_output=True, text=True)
    h.check("reputations_dropped_with_section",
            first.returncode == 0 and seeded and second.returncode == 0
            and not (folder / "norep-reputations.json").exists(),
            f"seeded={seeded} removed={not (folder / 'norep-reputations.json').exists()} "
            f"rc={second.returncode} stderr={second.stderr.strip()[:120]!r}")

    if not args.keep:
        shutil.rmtree(h.root, ignore_errors=True)

    print(f"\n{len(h.failures)} failure(s) across {h.cases} check(s)")
    for f in h.failures:
        print("  -", f)
    return 1 if h.failures else 0


if __name__ == "__main__":
    sys.exit(main())
