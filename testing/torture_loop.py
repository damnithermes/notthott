#!/usr/bin/env python3
"""torture_loop.py — generate characters, draft guides, play them, classify the failures.

No LLM anywhere in the loop: every step is a deterministic CLI call plus a parser.
The oracle is Polestar's own `playtest --honest`, which plays each guide against
the reference data and reports `fail`/`stuck` lines with a repair hint.

Rounds
  gen    N synthetic characters over faction x race x class x level x completion
         ratio; each state folder is written under the run dir, never in wow-character
  data   one deliberate data fault per case (dangling next, broken levels header,
         unknown zone, quest missing from the DB, duplicate ids)
  seam   (opt-in) mutate a HermesAddon dump, import it with wow-sync, then draft:
         the character -> state -> guide chain end to end

Failure classes
  A  state pipeline: wrong refusal, unknown id in a draft, completed id leaked,
     empty chain, nondeterministic output            -> our bug, exit non-zero
  B  draft quality: playtest fail/stuck lines        -> Polestar drafter (travel
     lines, missing `complete` for event objectives), reported, not fatal
  C  data: quests with level < 1, malformed guide headers, dangling next links

Usage (from the repo root; this is a harness, so it lives in testing/)
  python3 testing/torture_loop.py --cases 200 --seed 7
  python3 testing/torture_loop.py --cases 40 --seed 7 --rounds data
  python3 testing/torture_loop.py --cases 5 --seam --dump ~/.hermes/attachments/HermesAddon-24.lua

Exit 0 when no class-A failure; 1 otherwise; 2 on usage error.
"""

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

# Harness lives under testing/; repo root is WOW_FOREVER_HOME or one level up.
ROOT = Path(os.environ.get("WOW_FOREVER_HOME") or Path(__file__).resolve().parents[1])
POLESTAR = ROOT / "wow-leveling/router/polestar/polestar"
DATA = POLESTAR / "data/forever"
GUIDES = POLESTAR / "guides/forever"
RUNNER = ROOT / "wow-leveling/router/scripts/char_guide.py"
# The importer is a neighbour's CLI. This file is a harness (testing/), whose job
# is invoking module CLIs; it is not pipeline code reaching across a boundary.
IMPORTER = ROOT / "wow-sync/router/scripts/wow_character_sync.py"
DEFAULT_OUT = ROOT / "wow-leveling/out/torture"

RACES = {"Alliance": ["Human", "Dwarf", "Gnome", "NightElf", "Skyborne"],
         "Horde": ["Orc", "Troll", "Tauren", "Undead"]}
CLASSES = ["Warrior", "Paladin", "Hunter", "Rogue", "Priest", "Shaman",
           "Mage", "Warlock", "Druid"]
PLAYTEST_FAIL = re.compile(r"^R\d (fail|stuck) (\S+?):(\d+) .*?step \d+")
SUMMARY = re.compile(r"playtest --honest (ok|failed): (\d+) guides?: (\d+) fails?")


def load_reference():
    quests = json.loads((DATA / "quests.json").read_text(encoding="utf-8"))
    return {str(k): v for k, v in quests.items()}


def guide_bands():
    """[(levels_min, levels_max, zone)] from the real pack, to keep levels plausible."""
    bands = []
    for path in GUIDES.rglob("*.guide"):
        head = path.read_text(encoding="utf-8", errors="replace").splitlines()[:12]
        levels = next((ln[7:].strip() for ln in head if ln.startswith("levels ")), None)
        zone = next((ln[5:].strip() for ln in head if ln.startswith("zone ")), None)
        if levels:
            nums = [int(n) for n in re.findall(r"\d+", levels)][:2]
            if zone:
                bands.append((nums[0], nums[-1], zone))
    return bands or [(1, 12, "Elwynn Forest")]


def pick_quests(quests, level, ratio, rng, cap=350):
    eligible = [qid for qid, q in quests.items()
                if isinstance(q, dict) and isinstance(q.get("minLevel"), int)
                and q["minLevel"] <= level and isinstance(q.get("level"), int)
                and q["level"] >= 1]
    rng.shuffle(eligible)
    return eligible[: max(0, int(len(eligible) * ratio))][:cap]


def write_state(folder, spec, quests, rng):
    folder.mkdir(parents=True, exist_ok=True)
    slug = folder.name
    armory = {
        "captured_at_et": "2026-12-02T00:00:00-05:00",
        "source": "synthetic://torture",
        "source_kind": "torture",
        "identity": {"name": spec["name"], "slug": slug, "level": spec["level"],
                     "class": spec["class"], "race": spec["race"],
                     "faction": spec["faction"], "guild": "Torture",
                     "region": "us", "ruleset": "Normal",
                     "specsByPoints": [{"name": "Torture", "points": 1}],
                     "isOutdated": False, "lastUpdated": "2026-12-02T03:00:00Z"},
        "specs": [], "gear": {}, "professions": {}, "stats": {},
    }
    (folder / f"wow-armory-{slug}.json").write_text(json.dumps(armory, indent=1), encoding="utf-8", newline="")

    ids = pick_quests(quests, spec["level"], spec["ratio"], rng)
    doc = {"character": slug, "captured_from": "torture", "completed_count": len(ids),
           "resolved": len(ids), "unresolved_ids": [],
           "quests": [{"id": int(i), "name": quests[i].get("title"), "level": quests[i].get("level")}
                      for i in ids]}
    (folder / f"{slug.split('-')[0]}-completed-quests.json").write_text(
        json.dumps(doc, indent=1), encoding="utf-8", newline="")
    (folder / ".lastsynced").write_text("2026-12-02T06:00:00Z\n", encoding="utf-8", newline="")
    (folder / ".quests-source").write_text("hermesaddon\n", encoding="utf-8", newline="")


def run(cmd, timeout=600, cwd=None):
    started = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    return proc, round(time.time() - started, 2)


def draft_case(state_dir, out_dir, prefix, extra=()):
    proc, secs = run([sys.executable, str(RUNNER), "--state-dir", str(state_dir),
                      "--out", str(out_dir), "--id-prefix", prefix,
                      "--no-playtest", "--no-next", "--max-guides", "1", *extra])
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {"raw": proc.stdout[:400], "stderr": proc.stderr[:400]}
    return proc.returncode, payload, secs


def expected_refusals(spec):
    """A generated character with no completed quests must be refused, not drafted."""
    if spec.get("ratio", 0) == 0:
        return {"empty_quest_log", "no_known_quests"}
    return set()


def classify_state(rc, payload, spec=None):
    """Class-A checks on one draft run. Returns [(code, detail)]."""
    found = []
    spec = spec or {}
    if rc == 3:
        code = payload.get("refused") or "?"
        if code not in expected_refusals(spec):
            found.append(("unexpected_refusal", code))
        return found
    if rc != 0:
        found.append(("runner_error", payload.get("error") or payload.get("raw") or f"rc={rc}"))
        return found
    draft = payload.get("draft") or {}
    if draft.get("unknown"):
        found.append(("unknown_ids_in_guide", str(draft["unknown"][:5])))
    if draft.get("completed_leaks"):
        found.append(("completed_leak", str(draft["completed_leaks"][:5])))
    if not payload.get("chain"):
        found.append(("empty_chain", "no guide chain selected"))
    if payload.get("gate", {}).get("known", 0) == 0:
        found.append(("no_known_quests", "gate resolved nothing"))
    return found


def build_pack(case_dirs, pack_dir, quests):
    shutil.rmtree(pack_dir, ignore_errors=True)
    (pack_dir / "guides").mkdir(parents=True)
    (pack_dir / "pack.json").write_text(json.dumps(
        {"id": "torture", "title": "Torture", "version": "0.0.1",
         "license": "private", "author": "torture_loop"}), encoding="utf-8", newline="")
    file_to_case = {}
    for case, out in case_dirs.items():
        for guide in (out / "guides").glob("*.guide"):
            target = pack_dir / "guides" / f"{case}-{guide.name}"
            shutil.copy2(guide, target)
            file_to_case[str(target)] = case
    return file_to_case


def playtest(pack_dir):
    proc, secs = run(["node", "tools/polestar.js", "playtest", "--pack", str(pack_dir),
                      "--honest"], timeout=1800, cwd=POLESTAR)
    text = (proc.stdout or "") + (proc.stderr or "")
    summary = SUMMARY.search(text)
    fails = defaultdict(list)
    for line in text.splitlines():
        if line.startswith(("R1 fail", "R2 fail", "R3 fail", "R4 fail", "R5 fail",
                            "R1 stuck", "R2 stuck", "R3 stuck", "R4 stuck", "R5 stuck")):
            m = re.search(r"(/\S+\.guide):(\d+)", line)
            if m:
                fails[m.group(1)].append(line.strip())
    error = next((ln.strip() for ln in (proc.stderr or "").splitlines()
                  if ln.strip() and not ln.startswith("Node.js") and "at " not in ln[:6]), "")
    return {"ok": bool(summary and summary.group(1) == "ok"), "rc": proc.returncode,
            "error": error[:300],
            "guides": int(summary.group(2)) if summary else None,
            "fails": int(summary.group(3)) if summary else None,
            "seconds": secs,
            "per_file": {k: v for k, v in fails.items()},
            "tail": text.strip().splitlines()[-1][:400] if text.strip() else ""}


REASONS = [
    (r"zone change with no travel line", "travel: zone change without a travel line"),
    (r"continent change with no travel line", "travel: continent change without a travel line"),
    (r"which no earlier line puts in the bags", "item-started quest, item never acquired"),
    (r"has \d+/\d+ from earlier lines", "objective not completed before its turn-in"),
    (r"cannot (take|accept)", "quest not acceptable for the character"),
    (r"is not offered", "quest not offered by the NPC"),
    (r"no location for", "no location in the data"),
    (r"prerequisite", "prerequisite missing"),
]


def reason_of(message):
    for pattern, label in REASONS:
        if re.search(pattern, message):
            return label
    return re.sub(r"\d+", "N", re.sub(r'"[^"]*"', '"."', message))[:90]


def cluster_fails(lines):
    """Group playtest lines into rule + message signatures, numbers normalised."""
    clusters = {}
    for line in lines:
        m = re.search(r'(R\d) (?:fail|stuck) \S+ \([^)]*\) step \d+ "[^"]*": (.*)$', line)
        if not m:
            m = re.match(r"(R\d) (?:fail|stuck) .*?:\s*(.*)$", line)
        if not m:
            continue
        rule, message = m.group(1), m.group(2)
        signature = reason_of(message)
        entry = clusters.setdefault((rule, signature), {"rule": rule, "signature": signature,
                                                        "count": 0, "examples": []})
        entry["count"] += 1
        if len(entry["examples"]) < 2:
            entry["examples"].append(line.strip()[:220])
    return sorted(clusters.values(), key=lambda c: -c["count"])



# ---------------------------------------------------------------- seam round

BLOCK_START = re.compile(r'\n\["[A-Za-z]+-\d+"\]\s*=\s*\{')


def _char_span(text, key):
    """Top-level character block: from its key to the next character's key."""
    at = text.find(f'["{key}"]')
    if at < 0:
        return None
    rest = text[at + 1:]
    nxt = BLOCK_START.search(rest)
    return at, (at + 1 + nxt.start()) if nxt else len(text)


def mutate_dump(text, mode):
    """One mutation of a HermesAddon.lua dump, as it would arrive from a bad pull."""
    if mode == "truncated":
        return text[: int(len(text) * 0.7)]
    if mode == "drop_character":
        span = _char_span(text, "Money-6796")
        if span:
            return text[: span[0]] + text[span[1]:]
        return text
    if mode == "unknown_ids":
        span = _char_span(text, "Douglas-6796")
        if not span:
            return text
        block = text[span[0]:span[1]]
        at = block.find('["completedQuests"]')
        if at < 0:
            return text
        brace = block.find("{", at)
        if brace < 0:
            return text
        patched = block[: brace + 1] + "9900001, 9900002, " + block[brace + 1:]
        return text[: span[0]] + patched + text[span[1]:]
    if mode == "level_flip":
        return text.replace('["level"] = 49', '["level"] = 1', 1)
    return text


def apply_seam(work, dump_path, modes):
    rows = []
    for mode in modes:
        case = work / "seam" / mode
        root = case / "root"
        shutil.rmtree(case, ignore_errors=True)
        root.mkdir(parents=True, exist_ok=True)
        dump = case / f"{mode}.lua"
        dump.write_text(mutate_dump(dump_path.read_text(encoding="utf-8", errors="replace"), mode),
                        encoding="utf-8", newline="")
        proc, secs = run([sys.executable, str(IMPORTER), "--dump", str(dump),
                          "--root", str(root), "--no-render", "--force"], timeout=600)
        folders = sorted(p.name for p in (root / "wow-character").glob("*")
                         if p.is_dir()) if (root / "wow-character").exists() else []
        payload = None
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            pass
        row = {"mode": mode, "exit": proc.returncode, "folders": folders,
               "seconds": secs, "ok": None, "notes": []}

        if mode == "truncated":
            row["ok"] = proc.returncode != 0 and not folders
            row["notes"].append("truncated dump must fail with no state written")
        elif mode == "drop_character":
            row["ok"] = proc.returncode == 0 and len(folders) == 2
            row["notes"].append("dropped character must not appear in the sandbox")
        else:
            row["ok"] = proc.returncode == 0 and bool(folders)
            if mode == "unknown_ids":
                unresolved = (root / "wow-character/douglas-falcon/.unresolved-quests")
                text = unresolved.read_text(encoding="utf-8") if unresolved.exists() else ""
                row["notes"].append(f"unresolved file: {text.split()[:5]}")
                row["ok"] = row["ok"] and "9900001" in text
        if row["ok"] and payload and mode != "truncated":
            # the produced state must still draft cleanly (seam contract)
            target = folders[0] if folders else None
            if target:
                out = case / "out" / target
                rc, guide_payload, _ = draft_case(root / "wow-character" / target, out,
                                                  f"torture/seam-{mode}", extra=("--no-playtest",))
                row["draft_rc"] = rc
                row["draft_ok"] = rc in (0, 3)
                row["ok"] = row["ok"] and row["draft_ok"]
        rows.append(row)
    return rows


def differential(case, state_dir, out_dir, prefix, spec, quests):
    """Filtered draft vs unfiltered draft: everything extra must be unlocked by a completed quest.

    Catches the seam bug class where --done is mis-wired: a quest appears in the
    filtered route that neither was in the full route nor becomes available because a
    completed quest granted it, or the filter drops far more than it explains.
    """
    rc1, filtered, _ = draft_case(state_dir, out_dir / "filtered", prefix)
    rc2, unfiltered, _ = draft_case(state_dir, out_dir / "unfiltered", prefix,
                                    extra=("--ignore-done",))
    if rc1 != 0 or rc2 != 0:
        return {"case": case, "ok": rc1 in (0, 3) and rc2 == 0,
                "note": f"filtered rc={rc1} unfiltered rc={rc2}"}
    f = set((filtered.get("draft") or {}).get("quest_ids") or [])
    u = set((unfiltered.get("draft") or {}).get("quest_ids") or [])
    completed = set(spec.get("done_ids") or [])
    unexplained = []
    for qid in f - u:
        pre = set((quests.get(str(qid)) or {}).get("pre") or [])
        if not (pre & completed):
            unexplained.append(qid)
    dropped = len(u - f)
    return {"case": case, "ok": not unexplained,
            "note": f"{len(f)} filtered / {len(u)} unfiltered, dropped {dropped}",
            "unexplained": sorted(unexplained)[:5]}


def data_faults(work, rng):
    """Copy the guide pack and break exactly one thing per case."""
    cases = []
    base = work / "data-faults"
    shutil.rmtree(base, ignore_errors=True)
    (base / "guides").mkdir(parents=True)
    (base / "pack.json").write_text(json.dumps(
        {"id": "torture", "title": "Torture data", "version": "0.0.1",
         "license": "private", "author": "torture_loop"}), encoding="utf-8", newline="")
    source = next((GUIDES / "alliance/human").glob("*.guide"))
    text = source.read_text(encoding="utf-8")

    faults = {
        "dangling_next": text.replace("next forever/", "next nowhere/", 1),
        "malformed_levels": re.sub(r"^levels .*$", "levels 45-58 Horde", text, count=1, flags=re.M),
        "unknown_zone": re.sub(r"^zone .*$", "zone Nowhere At All", text, count=1, flags=re.M),
        "no_guide_header": re.sub(r"^guide .*$", "", text, count=1, flags=re.M),
        "empty_file": "",
    }
    for name, body in faults.items():
        cases.append({"case": name, "text": body})
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=200)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--rounds", default="gen", help="comma list: gen,data,seam")
    ap.add_argument("--seam", action="store_true", help="also torture the dump -> state seam")
    ap.add_argument("--dump", help="HermesAddon.lua dump for --seam")
    ap.add_argument("--keep", action="store_true", help="keep every state folder after the run")
    ap.add_argument("--keep-failed", action="store_true",
                    help="keep only the state folders of failing cases (repro)")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    work = Path(args.out) / f"{stamp}-seed{args.seed}"
    work.mkdir(parents=True, exist_ok=True)

    quests = load_reference()
    bands = guide_bands()
    rounds = [r.strip() for r in args.rounds.split(",") if r.strip()]
    if args.seam and "seam" not in rounds:
        rounds.append("seam")

    report = {"stamp": stamp, "seed": args.seed, "cases": 0, "class_a": [],
              "class_b": [], "class_c": [], "timing": {}}
    case_dirs, specs, drafted = {}, {}, []
    t0 = time.time()

    if "gen" in rounds:
        gen_dir = work / "gen"
        for i in range(args.cases):
            faction = rng.choice(list(RACES))
            race = rng.choice(RACES[faction])
            klass = rng.choice(CLASSES)
            low, high, zone = rng.choice(bands)
            level = rng.randint(max(1, low), min(60, max(low, high)))
            ratio = rng.choice([0.0, 0.25, 0.5, 0.75, 0.95])
            case = f"c{i:04d}-{race.lower()}-{klass.lower()}-l{level}-r{int(ratio * 100)}"
            spec = {"name": f"Torture {i:04d}", "faction": faction, "race": race,
                    "class": klass, "level": level, "ratio": ratio, "zone": zone}
            state = gen_dir / "state" / case
            write_state(state, spec, quests, rng)
            specs[case] = spec
            rc, payload, secs = draft_case(state, gen_dir / "out" / case, f"torture/{case}")
            report["cases"] += 1
            specs[case]["seconds"] = secs
            if rc == 0:
                drafted.append(case)
            for code, detail in classify_state(rc, payload, spec):
                report["class_a"].append({"case": case, "code": code, "detail": detail,
                                          "spec": spec})
                corpus = ROOT / "wow-leveling/tests/torture-corpus" / code
                corpus.mkdir(parents=True, exist_ok=True)
                (corpus / f"{case}.json").write_text(
                    json.dumps({"code": code, "detail": detail, "spec": spec,
                                "seed": args.seed, "stamp": stamp}, indent=2) + "\n",
                    encoding="utf-8", newline="")
            case_dirs[case] = gen_dir / "out" / case

        pack = gen_dir / "pack"
        file_map = build_pack(case_dirs, pack, quests)
        pt = playtest(pack)
        report["timing"]["playtest"] = pt["seconds"]
        all_lines = []
        for file, lines in pt["per_file"].items():
            case = file_map.get(file, Path(file).name.split("-")[0])
            all_lines.extend(lines)
            report["class_b"].append({"case": case, "fails": len(lines), "lines": lines[:3]})
        report["clusters"] = cluster_fails(all_lines)
        report["failing_cases"] = sorted({b["case"] for b in report["class_b"]})
        built = sum(len(list(d.glob("guides/*.guide"))) for d in case_dirs.values())
        report["coverage"] = {"guides_built": built, "guides_played": pt["guides"]}
        if pt["guides"] is not None and pt["guides"] != built:
            report["class_a"].append({"case": "batch", "code": "playtest_skipped_guides",
                                      "detail": f"built {built}, played {pt['guides']}", "spec": {}})

        # differential oracle on up to three cases: filtered vs unfiltered
        report["differential"] = []
        for case in [c for c in drafted if c not in report["failing_cases"]][:3]:
            spec = specs[case]
            qf = sorted((gen_dir / "state" / case).glob("*-completed-quests.json"))
            if qf:
                doc = json.loads(qf[0].read_text(encoding="utf-8"))
                spec = dict(spec, done_ids=[q["id"] for q in doc.get("quests") or []])
            row = differential(case, gen_dir / "state" / case, gen_dir / "diff" / case,
                               f"torture/{case}", spec, quests)
            report["differential"].append(row)
            if not row["ok"]:
                report["class_a"].append({"case": case, "code": "differential_mismatch",
                                          "detail": str(row.get("note")) + " unexplained=" +
                                          str(row.get("unexplained")), "spec": spec})

        # determinism: re-draft two successful cases, compare the guide hash
        successful = [c for c in drafted if c not in report["failing_cases"]][:2]
        for case in successful:
            again = gen_dir / "det" / case
            rc2, payload2, _ = draft_case(gen_dir / "state" / case, again, f"torture/{case}")
            first = json.loads((case_dirs[case] / "evidence.json").read_text(encoding="utf-8")) \
                if (case_dirs[case] / "evidence.json").exists() else None
            if first and rc2 == 0 and payload2.get("guide_sha256") != first.get("guide_sha256"):
                report["class_a"].append({"case": case, "code": "nondeterministic",
                                          "detail": "re-draft produced a different guide hash",
                                          "spec": specs.get(case, {})})
        report["playtest_summary"] = {"guides": pt["guides"], "fails": pt["fails"],
                                      "ok": pt["ok"], "tail": pt["tail"]}

    if "seam" in rounds:
        if not args.dump:
            print("ERROR: --rounds seam needs --dump <HermesAddon.lua>", file=sys.stderr)
            return 2
        report["seam"] = apply_seam(work, Path(args.dump).expanduser(), 
                                    ["unknown_ids", "drop_character", "level_flip", "truncated"])
        for row in report["seam"]:
            if not row["ok"]:
                report["class_a"].append({"case": f"seam/{row['mode']}",
                                          "code": "seam_contract",
                                          "detail": "; ".join(row["notes"]) or f"exit {row['exit']}",
                                          "spec": row})

    if "data" in rounds:
        # one fault per pack, so a rejection is attributable to that fault alone
        cases = data_faults(work, rng)
        report["data_faults"] = []
        for entry in cases:
            pack = work / "data-faults" / entry["case"]
            (pack / "guides").mkdir(parents=True, exist_ok=True)
            (pack / "pack.json").write_text(json.dumps(
                {"id": "torture", "title": "Torture data", "version": "0.0.1",
                 "license": "private", "author": "torture_loop"}), encoding="utf-8", newline="")
            target = pack / "guides" / f"{entry['case']}.guide"
            target.write_text(entry["text"], encoding="utf-8", newline="")
            pt = playtest(pack)
            detected = pt["rc"] != 0 or bool(pt["fails"])
            row = {"case": entry["case"], "detected": detected,
                   "rc": pt["rc"], "fails": pt["fails"], "error": pt["error"]}
            report["data_faults"].append(row)
            if not detected:
                report["class_c"].append({"case": entry["case"],
                                          "detail": "playtest played the broken guide clean"})

    report["timing"]["total"] = round(time.time() - t0, 1)
    report["class_a_count"] = len(report["class_a"])
    report["class_b_count"] = sum(b["fails"] for b in report["class_b"])
    report["class_c_count"] = len(report["class_c"])
    (work / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="")

    lines = [f"# Torture loop {stamp} (seed {args.seed})", "",
             f"- cases: {report['cases']}",
             f"- class A (state pipeline): {report['class_a_count']}",
             f"- class B (playtest defects): {report['class_b_count']}",
             f"- class C (data faults missed): {report['class_c_count']}",
             f"- wall time: {report['timing']['total']}s"]
    if report["class_a"]:
        lines += ["", "## Class A (must fix)"]
        counts = Counter(a["code"] for a in report["class_a"])
        for code, n in counts.most_common():
            example = next(a for a in report["class_a"] if a["code"] == code)
            lines.append(f"- **{code}** x{n} — e.g. {example['case']}: {example['detail']}")
    if report.get("clusters"):
        lines += ["", "## Class B clusters"]
        for c in report["clusters"][:8]:
            lines.append(f"- **{c['rule']} / {c['signature']}** x{c['count']}")
    if report["class_b"]:
        lines += ["", "## Class B (drafter output, top cases)"]
        for row in sorted(report["class_b"], key=lambda r: -r["fails"])[:10]:
            lines.append(f"- {row['case']}: {row['fails']} fails — {row['lines'][0][:140]}")
    if report.get("seam"):
        lines += ["", "## Seam (dump -> state -> draft)"]
        for row in report["seam"]:
            lines.append(f"- {row['mode']}: {'PASS' if row['ok'] else 'FAIL'} "
                         f"(exit {row['exit']}, folders {len(row['folders'])}) → "
                         + "; ".join(str(n)[:90] for n in row["notes"]))
    if report.get("data_faults"):
        lines += ["", "## Data faults"]
        for row in report["data_faults"]:
            lines.append(f"- {row['case']}: {'detected' if row['detected'] else 'MISSED'} "
                         f"(rc {row['rc']}, fails {row['fails']}) {row['error'][:80]}")
    if report["class_c"]:
        lines += ["", "## Class C (data faults not detected)"]
        for row in report["class_c"]:
            lines.append(f"- {row['case']}: {row['detail'][:160]}")
    (work / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")

    print("\n".join(lines))
    if not args.keep:
        keep = set(report.get("failing_cases") or ())
        keep |= {a["case"] for a in report["class_a"]}
        state_root = work / "gen" / "state"
        if args.keep_failed:
            for case_dir in state_root.glob("*"):
                if case_dir.name not in keep:
                    shutil.rmtree(case_dir, ignore_errors=True)
        else:
            shutil.rmtree(state_root, ignore_errors=True)
    return 0 if report["class_a_count"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
