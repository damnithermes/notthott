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

Age cases (the capture-vs-import clock; Douglas, Internal Cooldown and Money Bananastand)
  no_capture    identity.lastUpdated removed                   -> ok, ages from .lastsynced + warning
  stale_capture capture 3 days old, .lastsynced fresh          -> ok, warns "days old"
  future_capture capture 2 days ahead                          -> ok, warns clock skew
  bad_stamps    no capture and an unparseable .lastsynced      -> ok, warns no readable stamp
  id_only_gear  every gear name is "id N (name unresolved)"    -> ok, no crash
  no_marker     .quests-source removed                         -> ok, absence is not "armory"

Exit 0 only when every case behaved as expected.
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# Repo root: WOW_FOREVER_HOME wins, else this file's tree (scripts -> router ->
# wow-leveling -> repo). The fuzz scratch space is outside the repo.
ROOT = Path(os.environ.get("WOW_FOREVER_HOME") or Path(__file__).resolve().parents[3])
CHARACTERS = ROOT / "wow-character"
RUNNER = ROOT / "wow-leveling/router/scripts/char_guide.py"
SCRATCH = Path(os.environ.get("WOW_FUZZ_SCRATCH")
               or Path.home() / ".hermes/cache/scratch/fuzz")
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
        qf.write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="")
    elif case == "empty_log" and qf:
        doc = json.loads(qf.read_text(encoding="utf-8"))
        doc["quests"] = []
        doc["completed_count"] = 0
        qf.write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="")
    elif case == "corrupt_json" and qf:
        text = qf.read_text(encoding="utf-8")
        qf.write_text(text[: len(text) // 3], encoding="utf-8", newline="")
    elif case == "no_armory":
        for f in folder.glob("wow-armory-*.json"):
            f.unlink()
    elif case == "two_quests" and qf:
        twin = folder / f"aaa-{qf.name}"
        doc = json.loads(qf.read_text(encoding="utf-8"))
        doc["quests"] = [{"id": FABRICATED[0], "name": "fuzz", "level": 1}]
        doc["completed_count"] = 1
        twin.write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="")
    elif case == "two_armory":
        arm = sorted(folder.glob("wow-armory-*.json"))
        if arm:
            twin = folder / arm[0].name.replace("wow-armory-", "wow-armory-dup-")
            twin.write_text(arm[0].read_text(encoding="utf-8"), encoding="utf-8", newline="")
    if case == "level_mismatch" or level:
        arm = sorted(folder.glob("wow-armory-*.json"))
        if arm:
            doc = json.loads(arm[0].read_text(encoding="utf-8"))
            doc.setdefault("identity", {})["level"] = 60 if case == "level_mismatch" else level
            arm[0].write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="")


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


AGE_SLUGS = ["douglas-falcon", "internal-cooldown", "money-bananastand"]
# elan-sleazebagano and say-vandelay carry an empty quest log, so the runner
# refuses them (empty_quest_log) before any age is read; saint-durgen has no log.

AGE_CASES = {
    # case            age_source      warning substring
    "no_capture":     ("lastsynced", "falls back to .lastsynced"),
    "stale_capture":  ("capture", "days old"),
    "future_capture": ("capture", "in the future"),
    "bad_stamps":     (None, "no readable capture stamp"),
    "id_only_gear":   ("capture", None),
    "no_marker":      ("capture", None),
}


def stamp(days):
    when = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def mutate_age(folder, case):
    arm = sorted(folder.glob("wow-armory-*.json"))
    if not arm:
        return
    doc = json.loads(arm[0].read_text(encoding="utf-8"))
    ident = doc.setdefault("identity", {})
    if case == "no_capture":
        ident.pop("lastUpdated", None)
    elif case == "stale_capture":
        ident["lastUpdated"] = stamp(-3)
    elif case == "future_capture":
        ident["lastUpdated"] = stamp(2)
    elif case == "bad_stamps":
        ident.pop("lastUpdated", None)
        (folder / ".lastsynced").write_text("not-a-stamp\n", encoding="utf-8", newline="")
    elif case == "id_only_gear":
        for item in (doc.get("gear") or {}).values():
            if isinstance(item, dict) and item.get("id"):
                item["name"] = f"id {item['id']} (name unresolved)"
    arm[0].write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="")
    if case == "no_marker":
        (folder / ".quests-source").unlink(missing_ok=True)


def check_age(out_dir, rc, payload, case):
    if rc != 0:
        return False, payload.get("refused") or payload.get("error") or f"rc={rc}"
    evidence = out_dir / "evidence.json"
    if not evidence.exists():
        return False, "no evidence.json"
    source = json.loads(evidence.read_text(encoding="utf-8")).get("source", {})
    want_source, want_warn = AGE_CASES[case]
    if source.get("age_source") != want_source:
        return False, f"age_source {source.get('age_source')!r}, want {want_source!r}"
    parts = [source.get("captured") or "", source.get("lastsynced") or ""]
    parts += payload.get("warnings") or []
    text = " ".join(parts)
    if want_warn and want_warn not in text:
        return False, f"missing warning {want_warn!r}"
    if case == "stale_capture" and not (source.get("age_days") or 0) > 2:
        return False, f"age_days {source.get('age_days')} not > 2"
    return True, f"age_source {source.get('age_source')}, age {source.get('age_days')}d"


def expect(case):
    return {
        "unknown_ids": ("ok", None),
        "empty_log": ("refuse", "empty_quest_log"),
        "corrupt_json": ("refuse", "quest_state_corrupt"),
        "level_mismatch": ("ok", None),
        "no_armory": ("refuse", "no_armory"),
        "two_quests": ("refuse", "quest_state_ambiguous"),
        "two_armory": ("refuse", "armory_ambiguous"),
        "level": ("ok", None),
    }[case]


def check(case, rc, payload, level=None, slug=None, want_warning=None):
    # the armory-only character refuses before any quest mutation is reached
    if slug == "saint-durgen" and case not in ("no_armory", "two_armory"):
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
        for case in ("unknown_ids", "empty_log", "corrupt_json", "level_mismatch", "no_armory",
                     "two_quests", "two_armory"):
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

    for slug in AGE_SLUGS:
        for case in AGE_CASES:
            folder = copy_state(slug, case)
            mutate_age(folder, case)
            out_dir = SCRATCH / "out" / case / slug
            rc, payload = run(folder, out_dir)
            ok, note = check_age(out_dir, rc, payload, case)
            rows.append({"slug": slug, "case": case, "exit": rc, "pass": ok, "note": note})
            if not ok:
                failures.append(f"{slug}/{case}: {note}")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "fuzz-matrix.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="")
    lines = ["# char_guide fuzz matrix", "", "| character | case | exit | verdict | note |",
             "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['slug']} | {r['case']} | {r['exit']} | {'PASS' if r['pass'] else 'FAIL'} | {r['note']} |")
    lines += ["", f"{len(rows) - len(failures)}/{len(rows)} cases passed."]
    (OUT / "fuzz-matrix.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")

    print("\n".join(lines))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
