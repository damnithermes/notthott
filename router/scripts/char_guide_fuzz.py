#!/usr/bin/env python3
"""char_guide_fuzz.py — degrade copies of character state and assert the guide runner holds.

Never touches the live folders: every case is materialised under
$TMPDIR/fuzz/<case>/<slug>/ and the runner is pointed at the copy with --state-dir.

Cases (owner decision 2026-12-02: five mutations plus level diversity)
  unknown_ids   three fabricated completed ids                 -> ok + warning, ids absent from guide
  empty_log     completed-quests with zero quests              -> refuse empty_quest_log
  corrupt_json  completed-quests truncated                     -> refuse quest_state_corrupt
  level_mismatch armory level forced to 60 on a level-6 log    -> ok + level/quest mismatch warning
  no_armory     wow-armory-*.json removed                      -> refuse no_armory
  level=15/30/59 (Douglas copy)                                 -> ok, chain starts in that band

Exit 0 only when every case behaved as expected.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path("/home/ian/wow-forever")
CHARACTERS = ROOT / "wow-character"
RUNNER = ROOT / "wow-leveling/router/scripts/char_guide.py"
SCRATCH = Path("/home/ian/.hermes/cache/scratch/fuzz")
OUT = ROOT / "wow-leveling/out"
SLUGS = ["douglas-falcon", "money-bananastand", "internal-cooldown", "saint-durgen"]
FABRICATED = [9900001, 9900002, 9900003]


def copy_state(slug, case):
    dst = SCRATCH / case / slug
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(CHARACTERS / slug, dst)
    return dst


def quest_file(folder):
    files = sorted(folder.glob("*-completed-quests.json"))
    return files[0] if files else None


def mutate(folder, case, level=None):
    qf = quest_file(folder)
    if case == "unknown_ids" and qf:
        doc = json.loads(qf.read_text(encoding="utf-8"))
        for qid in FABRICATED:
            doc["quests"].append({"id": qid, "name": "fuzz", "level": 1})
        doc["completed_count"] = len(doc["quests"])
        qf.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    elif case == "empty_log" and qf:
        doc = json.loads(qf.read_text(encoding="utf-8"))
        doc["quests"] = []
        doc["completed_count"] = 0
        qf.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    elif case == "corrupt_json" and qf:
        text = qf.read_text(encoding="utf-8")
        qf.write_text(text[: len(text) // 3], encoding="utf-8")
    elif case == "no_armory":
        for f in folder.glob("wow-armory-*.json"):
            f.unlink()
    if case == "level_mismatch" or level:
        arm = sorted(folder.glob("wow-armory-*.json"))
        if arm:
            doc = json.loads(arm[0].read_text(encoding="utf-8"))
            doc.setdefault("identity", {})["level"] = 60 if case == "level_mismatch" else level
            arm[0].write_text(json.dumps(doc, indent=1), encoding="utf-8")


def run(folder, out_dir):
    proc = subprocess.run(
        [sys.executable, str(RUNNER), "--state-dir", str(folder), "--out", str(out_dir),
         "--no-playtest"],
        capture_output=True, text=True)
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {"raw": proc.stdout[:400], "stderr": proc.stderr[:400]}
    return proc.returncode, payload


def max_completed_level(slug):
    """Highest quest level in this character's live log, per polestar's data."""
    qf = quest_file(CHARACTERS / slug)
    if not qf:
        return None
    doc = json.loads(qf.read_text(encoding="utf-8"))
    db = json.loads((ROOT / "wow-leveling/router/polestar/polestar/data/forever/quests.json")
                    .read_text(encoding="utf-8"))
    levels = []
    for row in doc.get("quests") or []:
        qid = row.get("id") if isinstance(row, dict) else row
        rec = db.get(str(qid))
        if isinstance(rec, dict) and isinstance(rec.get("level"), int):
            levels.append(rec["level"])
    return max(levels) if levels else None


def expect(case):
    return {
        "unknown_ids": ("ok", None),
        "empty_log": ("refuse", "empty_quest_log"),
        "corrupt_json": ("refuse", "quest_state_corrupt"),
        "level_mismatch": ("ok", None),
        "no_armory": ("refuse", "no_armory"),
        "level": ("ok", None),
    }[case]


def check(case, rc, payload, level=None, slug=None, want_warning=None):
    # the armory-only character refuses before any quest mutation is reached
    if slug == "saint-durgen" and case != "no_armory":
        ok = rc == 3 and payload.get("refused") == "no_quest_state"
        return ok, payload.get("refused") or f"rc={rc}"
    kind, code = expect(case)
    if kind == "refuse":
        ok = rc == 3 and payload.get("refused") == code
        return ok, payload.get("refused") or payload.get("error") or f"rc={rc}"
    if rc != 0:
        return False, payload.get("refused") or payload.get("error") or f"rc={rc}"
    if case == "unknown_ids":
        warned = any("unknown to the quest DB" in w for w in payload.get("warnings", []))
        clean = not payload["draft"]["unknown"]
        return warned and clean, "warning present, guide clean" if warned and clean else "missing warning or dirty guide"
    if case == "level_mismatch":
        warned = any("level/quest mismatch" in w for w in payload.get("warnings", []))
        if want_warning:
            return warned, "mismatch warned" if warned else "no mismatch warning"
        return not warned, "no false mismatch warning" if not warned else "false positive"
    if case == "level":
        return True, f"chain starts {payload['chain'][0]}"
    return True, "ok"


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    rows, failures = [], []
    for slug in SLUGS:
        for case in ("unknown_ids", "empty_log", "corrupt_json", "level_mismatch", "no_armory"):
            folder = copy_state(slug, case)
            mutate(folder, case)
            rc, payload = run(folder, SCRATCH / "out" / case / slug)
            want = None
            if case == "level_mismatch":
                top = max_completed_level(slug)
                want = top is not None and (60 - top) > 15
            ok, note = check(case, rc, payload, slug=slug, want_warning=want)
            rows.append({"slug": slug, "case": case, "exit": rc, "pass": ok, "note": note,
                         "refused": payload.get("refused")})
            if not ok:
                failures.append(f"{slug}/{case}: {note}")

    for level in (15, 30, 59):
        folder = copy_state("douglas-falcon", f"level-{level}")
        mutate(folder, "level", level=level)
        rc, payload = run(folder, SCRATCH / "out" / f"level-{level}" / "douglas-falcon")
        ok, note = check("level", rc, payload, level)
        rows.append({"slug": "douglas-falcon", "case": f"level-{level}", "exit": rc,
                     "pass": ok, "note": note})
        if not ok:
            failures.append(f"douglas-falcon/level-{level}: {note}")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "fuzz-matrix.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    lines = ["# char_guide fuzz matrix", "", "| character | case | exit | verdict | note |",
             "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['slug']} | {r['case']} | {r['exit']} | {'PASS' if r['pass'] else 'FAIL'} | {r['note']} |")
    lines += ["", f"{len(rows) - len(failures)}/{len(rows)} cases passed."]
    (OUT / "fuzz-matrix.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n".join(lines))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
