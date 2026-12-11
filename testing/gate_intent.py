#!/usr/bin/env python3
"""Census gate intent without changing any registered command or verdict.

Usage: python3 testing/gate_intent.py [--self-test | --canary | --json]
Digest discovery is deliberately conservative: inspect the Python scripts named
by each lane, including their self-tests. Hash-producing scripts need an identity
row or an explicit report-only justification; this is a review tripwire, not a
claim to prove arbitrary program semantics. Workflow-only gates are a separate
supplement, never fake registry lanes. No workflow or signed payload is edited.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys
import tempfile
import subprocess
import shutil

import gates

ROOT = Path(__file__).resolve().parents[1]
REGISTER = Path("docs/gates/INTENT.md")
FIELDS = ("gate", "class", "property", "escape", "digest", "canary")
CLASSES = {"property", "identity", "coverage"}
BINDINGS = {"reads": [{"name": "registry", "kind": "source", "varies": True},
                       {"name": "register", "kind": "source", "varies": True}],
            "writes": ["gate", "class", "property", "escape", "digest", "canary"]}


def parse(text):
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.startswith("| "):
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if cells[0] == "gate":
            continue
        if len(cells) != len(FIELDS):
            raise ValueError(f"line {number}: expected {len(FIELDS)} cells, got {len(cells)}")
        rows.append(dict(zip(FIELDS, cells)))
    return rows


def digest_sources(lane, root):
    """Discover direct hash users, not comments mentioning a digest.

    Also catch scripts that delegate to a digest helper, and shell digest tools.
    Reading every named script means a new lane cannot evade by its ID alone.
    Imports are not recursively executed or followed into third-party trees.
    """
    hits = []
    command = lane["cmd"]
    if re.search(r"\b(?:sha(?:1|256|512)sum|md5sum|openssl\s+dgst)\b", command):
        hits.append("shell digest")
    for rel in dict.fromkeys(re.findall(r"\bpython3?\s+([^\s]+\.py)\b", command)):
        path = root / rel
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and re.search(
                    r"sha(?:1|256|512)|md5|digest|fingerprint|check_manifest", ast.unparse(node.func), re.I):
                hits.append(rel)
                break
    return sorted(set(hits))


def assess(lanes, rows, root, discover=True):
    failures = []
    ids = [lane["id"] for lane in lanes]
    names = [row["gate"] for row in rows]
    for name in sorted(set(ids)):
        if ids.count(name) != 1:
            failures.append(f"{name}: duplicate registry gate")
        if name not in names:
            failures.append(f"{name}: registry gate has no row")
    for row in rows:
        name = row["gate"]
        # Supplemental rows are workflow gates, verified by command discovery.
        if name not in ids:
            failures.append(f"{name}: row has no gate")
        if names.count(name) != 1:
            failures.append(f"{name}: duplicate row")
        if row["class"] not in CLASSES:
            failures.append(f"{name}: invalid class {row['class']!r}")
        if not row["property"] or row["property"] == "-":
            failures.append(f"{name}: missing property or justification")
        if row["class"] == "identity":
            for field in ("escape", "digest", "canary"):
                if row[field].lower() in ("", "-", "none", "n/a"):
                    failures.append(f"{name}: identity gate has no {field}")
    by_name = {row["gate"]: row for row in rows}
    if discover:
        for lane in lanes:
            hits = digest_sources(lane, root)
            row = by_name.get(lane["id"])
            if hits and row and row["class"] != "identity" and not row["digest"].startswith("report-only:"):
                failures.append(f"{lane['id']}: digest command needs identity row or report-only justification: {', '.join(hits)}")
    return sorted(set(failures))


def workflow_gates(root):
    """Only the signed-set supplement; do not pretend it is in LANES."""
    text = (root / ".github/workflows/ci.yml").read_text()
    return [{"id": "signed_set_check", "cmd": "python3 testing/signed_set_check.py --check .github/workflows/ci.yml docs/intent/ci-rebuild/ruleset.json"}] if re.search(
        r"\bpython3?\s+testing/signed_set_check\.py\s+--check\b", text) else []


def check(root=ROOT, lanes=None, text=None):
    lanes = list(gates.LANES if lanes is None else lanes) + workflow_gates(root)
    rows = parse((root / REGISTER).read_text() if text is None else text)
    return rows, assess(lanes, rows, root)


def self_test():
    base: dict[str, str] = dict(zip(FIELDS, ("fixture", "identity", "Reviewed rules remain unchanged.",
                             "owner reseed", "fixture bytes", "append comment; not run")))
    lanes = [{"id": "fixture", "cmd": ""}]
    cases = [
        ("clean", lanes, [base], None),
        ("missing-row", lanes + [{"id": "planted-no-row", "cmd": ""}], [base], "planted-no-row: registry gate has no row"),
        ("invalid-class", lanes, [dict(base, **{"class": "planted-invalid"})], "fixture: invalid class"),
        ("missing-escape", lanes, [dict(base, escape="-")], "fixture: identity gate has no escape"),
        ("orphan-row", lanes, [base, dict(base, gate="planted-orphan")], "planted-orphan: row has no gate"),
        ("duplicate-row", lanes, [base, base], "fixture: duplicate row"),
        ("missing-property", lanes, [dict(base, property="-")], "fixture: missing property"),
        ("missing-canary", lanes, [dict(base, canary="-")], "fixture: identity gate has no canary"),
    ]
    failed = 0
    for label, ls, rs, expected in cases:
        found = assess(ls, rs, ROOT, discover=False)
        ok = not found if expected is None else any(expected in x for x in found)
        print(f"{'PASS' if ok else 'FAIL'} {label}: " + ("; ".join(found) or "clean"))
        failed += not ok
    # A new script, not a hard-coded gate name, must trigger identity review.
    with tempfile.TemporaryDirectory(prefix="gate-intent-") as tmp:
        root = Path(tmp)
        (root / "new.py").write_text("import hashlib\nx = hashlib.sha256(b'x').hexdigest()\n")
        ls = [{"id": "new-digest", "cmd": "python3 new.py"}]
        rs = [dict(base, gate="new-digest", **{"class": "property"}, digest="-")]
        found = assess(ls, rs, root)
        ok = any("new-digest: digest command needs identity" in x for x in found)
        print(f"{'PASS' if ok else 'FAIL'} new-digest: " + "; ".join(found))
        failed += not ok
    total = len(cases) + 1
    print(f"{'FAIL' if failed else 'PASS'} self-test: {total - failed}/{total} checks; 3 required planted defects caught" if not failed else f"FAIL self-test: {failed}/{total}")
    return int(bool(failed))


def canaries():
    """Run actual checkers on disposable inputs; baseline must be clean."""
    import roadmap_gate
    import signed_set_check as signed
    results = []
    with tempfile.TemporaryDirectory(prefix="gate-intent-canary-") as tmp:
        root = Path(tmp)
        # The roadmap's check sees a comment, though its rendered meaning does not.
        import hashlib
        text = "# Roadmap\n"
        snap = {"doc_sha256": hashlib.sha256(text.encode()).hexdigest()}
        assert roadmap_gate.check_doc_staleness(snap, text) == []
        bad = roadmap_gate.check_doc_staleness(snap, text + "<!-- benign canary -->\n")
        assert bad and "doc_sha256" in bad[0]
        results.append(("roadmap-projection-matches-the-doc-and-the-matrix", "REFUSED", bad[0]))
        # Exercise the real signed-set digest path on a clean miniature git repo.
        repo = root / "repo"
        base = signed._init_selftest_git_repo(repo)
        target = repo / "testing/gates_parity.py"
        target.write_text("# reviewed gates_parity\n")
        patch = subprocess.run(["git", "diff"], cwd=repo, capture_output=True, text=True, check=True).stdout
        patches = root / "patches"
        patches.mkdir()
        p = patches / "reviewed.patch"
        p.write_text(patch)
        workflow, rules, verifier, manifest = [root / n for n in ("ci.yml", "rules.json", "verifier.py", "manifest.json")]
        workflow.write_text("name: ci\n")
        rules.write_text(json.dumps(signed._sample_ruleset()))
        verifier.write_text("# reviewed verifier\n")
        doc = {"schema": signed.MANIFEST_SCHEMA, "base_commit": base,
               "workflow_sha256": signed.sha256_file(workflow),
               "ruleset_sha256": signed.sha256_file(rules),
               "verifier": {"sha256": signed.sha256_file(verifier)},
               "adaptations": {p.name: {"patch_sha256": signed.sha256_file(p),
                                         "targets": {"testing/gates_parity.py": signed.sha256_file(target)}}}}
        manifest.write_text(json.dumps(doc))
        def signed_findings():
            return signed.check_manifest_digests(workflow, rules, manifest, patches,
                                                  verifier_path=verifier, repo_root=repo)
        assert signed_findings() == []
        workflow.write_text(workflow.read_text() + "# benign canary\n")
        bad = signed_findings()
        assert len(bad) == 1 and "workflow" in bad[0] and "sha256 mismatch" in bad[0]
        results.append(("signed_set_check", "REFUSED", "workflow comment: sha256 mismatch (same red as weakening)"))
        # No gate rewrite: smoke checker runs its normal CLI on a copied golden.
        fixture = root / "guides"
        shutil.copytree(ROOT / "wow-leveling/tests/golden/douglas-falcon", fixture)
        script = ROOT / "wow-leveling/router/scripts/smoke_check.py"
        def smoke():
            return subprocess.run([sys.executable, str(script), "--dir", str(fixture)], capture_output=True, text=True)
        before = smoke()
        assert before.returncode == 0, before.stdout + before.stderr
        guide = next((fixture / "guides").glob("*.guide"))
        guide.write_text(guide.read_text() + "\n# benign canary\n")
        after = smoke()
        assert after.returncode == 1 and "sha" in after.stdout.lower(), after.stdout + after.stderr
        results.append(("golden-draft-passes-the-checker", "REFUSED", "guide comment: hash differs (same red as content change)"))
    for name, result, detail in results:
        print(f"CANARY {name}: {result} — {detail}")
    print(f"PASS benign-change canary: {len(results)} actual checkers exercised; inputs discarded")
    return 0


REPLAY_FIXTURE = ROOT / "testing/fixtures/gate-intent/register.json"


def replay(path=None):
    """Replay a hand-written table and its expected census verdicts."""
    if path:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        if not doc.get("source"):
            print(f"FAIL replay: {path} carries no source")
            return 1
        text = doc["table"]
    else:
        text = ("| gate | class | property | escape | digest | canary |\n"
                "|---|---|---|---|---|---|\n"
                "| alpha | coverage | Every input has a row. | - | - | - |\n")
    expected = [{"gate": "alpha", "class": "coverage",
                 "property": "Every input has a row.", "escape": "-",
                 "digest": "-", "canary": "-"}]
    rows = parse(text)
    failures = assess([{"id": "alpha", "cmd": ""}], rows, ROOT)
    ok = rows == expected and failures == []
    print(f"{'PASS' if ok else 'FAIL'} replay: 1 hand-written table, 1 expected clean verdict")
    return int(not ok)


def check_bindings():
    """Both varying inputs must reach a named verdict, not just metadata."""
    rows = parse("| alpha | coverage | Every input has a row. | - | - | - |\n")
    lanes = [{"id": "alpha", "cmd": ""}]
    clean = assess(lanes, rows, ROOT)
    registry_changed = assess(lanes + [{"id": "beta", "cmd": ""}], rows, ROOT)
    register_changed = assess(lanes, [], ROOT)
    ok = (clean == [] and registry_changed == ["beta: registry gate has no row"]
          and register_changed == ["alpha: registry gate has no row"]
          and set(rows[0]) == set(BINDINGS["writes"]))
    print(f"{'PASS' if ok else 'FAIL'} check-bindings: 2 varying reads changed the verdict by name; 6 declared output fields")
    return int(not ok)


def main():
    args = sys.argv[1:]
    if args == ["--self-test"]:
        return self_test()
    if args and args[0] == "--replay":
        return replay(args[1] if len(args) > 1 else None)
    if args == ["--check-bindings"]:
        return check_bindings()
    if args == ["--canary"]:
        return canaries()
    if args not in ([], ["--json"], ["--header"]):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        rows, failures = check()
    except (OSError, ValueError, SyntaxError) as error:
        print(f"FAIL gate-intent: {error}")
        return 1
    if args:
        header = {"source": ["testing/gates.py", str(REGISTER), ".github/workflows/ci.yml"],
                  "build": "registry-census/1", "generated_at": "input-derived; no clock read",
                  "content_checked_at": "2026-12-10", "bindings": BINDINGS}
        doc: dict = {"header": header}
        if args != ["--header"]:
            doc.update(rows=rows, failures=failures)
        print(json.dumps(doc, sort_keys=True, indent=2))
    else:
        for line in failures:
            print(f"FAIL {line}")
        count = sum(row["class"] == "identity" for row in rows)
        print(f"{'FAIL' if failures else 'PASS'} gate-intent: {len(gates.LANES)} registry lanes + {len(workflow_gates(ROOT))} workflow supplement; {count} identity rows; {len(failures)} finding(s)")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
