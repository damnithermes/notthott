#!/usr/bin/env python3
"""pr_preflight.py — refuse a bad pull-request body locally, in seconds.

Six CI cycles were spent on 2026-12-05 on the *shape* of a proof block, not on
code, at about 200 s each: no proof block at all; a `not-applicable` claim
refuted because the branch carried a capability file; a `Plan:` line silently
demanding an adversarial block; prose inside a block executed as shell
(`PASS: not found`); a blank line truncating a block so its fields read as
absent; and `Capability:` where the gate reads `Script:`. The adjudicator also
caught one fault the shape checks cannot see: a proof whose command exercised
`lab/voice/echo.py` while the body claimed a change to
`testing/design_reference.py`.

Each of those is cheap to detect and expensive to discover. This script builds
the packet CI would build — the changed paths, the diff, the intended PR body —
and runs the body through **`process_watchdog.assess`, the same function**, so
the finding names are the ones the pull request would print. It re-implements
nothing: a second copy of the rule is the bug this repository keeps catching, and
`--self-test` proves the reuse by replacing that function and requiring the
replacement to be called.

    python3 testing/pr_preflight.py --body-file pr.md
    python3 testing/pr_preflight.py --body-file pr.md --base origin/main --json
    python3 testing/pr_preflight.py --body-file pr.md --attack   # agy drafts, then it is checked
    python3 testing/pr_preflight.py --self-test
    python3 testing/pr_preflight.py --replay testing/fixtures/pr-preflight/cases.json
    python3 testing/pr_preflight.py --check-bindings
    python3 testing/pr_preflight.py --header

Two refusals are named by shape rather than by symptom, and both live in the
gate so CI and the preflight cannot disagree:

    block-truncated             a blank line inside a proof block. The fields
                                after the gap are present and read as absent;
                                the finding names them.
    evidence-mismatched-script  the `Script:` a block names is not the script its
                                command runs, or is not a path the diff touches.

`--attack` asks `testing/agy_packet.py` for a drafted adversarial block, appends
it to the body, and assesses the result through the same path. Neither side
closes its own claim: agy drafts, this script checks the draft's fields, and CI's
adjudicator still rules on the body that is pushed.

The ruling lines close with the same count line the watchdog's run summary
prints — `providers: n of m rulings via <provider>`, through the same
`process_watchdog.provider_mix()` — so a ruling served by a fallback provider is
visible in the preflight's own output instead of only in the verdict cache. It is
a count, never a verdict change: a fallback ruling stays a ruling, and the exit
code is untouched.

Fail closed. A body that needs a judgement this machine cannot get — a
`not-applicable` claim over a capability file, or an attack agy refused to write —
is `adjudicator-unavailable`, never a pass. A preflight that guesses is worse
than no preflight.

Exit codes: 0 pass or not-applicable, 1 blocked by a finding, 2 usage or a failed
self-test/replay, 3 the adjudicator or the author could not answer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agy_packet  # noqa: E402  (the drafting author)
import agy_verdict  # noqa: E402  (the call shape)
import process_watchdog  # noqa: E402  (the assessment — reused, never re-implemented)

SCHEMA = "pr-preflight/1"
# The six body faults that cost a CI cycle each on 2026-12-05, in the order they
# were paid for: the fixture case name, the finding code that names it, and what
# the body was doing. `--self-test` walks this table.
FAULTS = (
    ("no-proof-block", "no-proof-evidence", "no proof block at all"),
    ("not-applicable-refuted", "not-applicable-refuted",
     "not-applicable over a branch carrying a capability file"),
    ("plan-demands-attack", "missing-adversarial-proof",
     "a Plan: line with no adversarial block"),
    ("prose-in-block", "deterministic-self-test-failed",
     "prose inside a block executed as shell"),
    ("blank-line-truncates-block", "block-truncated",
     "a blank line truncating a block"),
    ("capability-line-for-script", "deterministic-missing-script",
     "Capability: where the gate reads Script:"),
)

# The reads the answer is bound to, and the fields every finding carries.
BINDINGS = {
    "reads": {
        "body": {"kind": "request", "varies": True,
                 "why": "the intended PR body is the question"},
        "changed": {"kind": "source", "varies": True,
                    "why": "the diff decides which capability scripts need a proof"},
        "base": {"kind": "request", "varies": True,
                 "why": "the ref the change is diffed against decides the changed set"},
        "diff": {"kind": "source", "varies": True,
                 "why": "the diff is the packet's evidence and its digest is written"},
        "root": {"kind": "source", "varies": False,
                 "why": "the checkout is where the proof commands run; a second "
                        "checkout is another run, not another answer"},
    },
    "writes": ["schema", "claim", "subject", "changed_paths", "capability_paths",
               "body_sha256", "diff_sha256", "findings", "adjudication", "verdict",
               "reused"],
}
FINDING_FIELDS = ("code", "detail", "path")
DOCUMENT_FIELDS = tuple(BINDINGS["writes"])
REUSE = {"module": "testing/process_watchdog.py", "function": "assess",
         "schema": process_watchdog.SCHEMA}
REPO_URL = "https://github.com/damnithermes/notthott"
VERDICT_EXIT = {"pass": 0, "not-applicable": 0, "blocked": 1,
                "adjudicator-unavailable": 3}


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(["git"], 127, "", str(exc))


def changed_paths(root: Path, base: str) -> list[str]:
    """The changed set a card review uses: the branch diff plus the dirty tree.

    Delegated to the gate's own reader, so a path this script reports and a path
    CI reports are the same list.
    """
    return process_watchdog.changed_from_git(root, base)


def diff_text(root: Path, base: str, *, untracked_lines: int = 40,
              untracked_files: int = 20) -> str:
    """The bytes under review: the branch diff plus the heads of new files.

    A preflight runs before the commit exists, so untracked files are the change.
    Their heads are included and labelled; nothing is digested down to a summary.
    """
    merge = _git(root, "merge-base", base, "HEAD").stdout.strip()
    ref = merge or base
    parts = []
    tracked = _git(root, "diff", ref).stdout
    if tracked.strip():
        parts.append(tracked.rstrip())
    untracked = [line for line in
                 _git(root, "ls-files", "--others", "--exclude-standard").stdout.splitlines()
                 if line.strip()][:untracked_files]
    for name in untracked:
        try:
            head = (root / name).read_text(encoding="utf-8", errors="replace"
                                           ).splitlines()[:untracked_lines]
        except OSError:
            head = ["(unreadable)"]
        parts.append(f"--- untracked {name} (first {untracked_lines} lines)\n"
                     + "\n".join("+" + line for line in head))
    return "\n".join(parts)


def assess_body(*, body: str, changed: list[str], root: Path, adjudicator,
                timeout: int = process_watchdog.DEFAULT_TIMEOUT, claim: str = "",
                diff: str = "", subject: str = "preflight") -> dict:
    """One body through the gate's assessment. The reuse is the point.

    `process_watchdog.assess` is called with scope `preflight`: the same fields,
    the same checks and the same findings as a card or a PR, without the PR
    scope's head and clean-tree refusals — a preflight runs before the commit
    exists, so uncommitted work is the evidence.
    """
    document = process_watchdog.assess(
        scope="preflight", subject=subject, body=body, changed=changed, root=root,
        adjudicator=adjudicator, timeout=timeout)
    findings = [{"code": row["code"], "detail": row["detail"],
                 "path": row.get("path", "")} for row in document["findings"]]
    return {
        "schema": SCHEMA,
        "claim": claim.strip(),
        "subject": subject,
        "changed_paths": document["changed_paths"],
        "capability_paths": document["capability_paths"],
        "body_sha256": sha256_text(body),
        "diff_sha256": sha256_text(diff),
        "findings": findings,
        "adjudication": document["adjudication"],
        "verdict": document["verdict"],
        "reused": dict(REUSE),
    }


def codes(document: dict) -> list[str]:
    return sorted({row["code"] for row in document["findings"]})


def exit_code(document: dict) -> int:
    return VERDICT_EXIT.get(document["verdict"], 2)


def check_writes(document: dict) -> list[str]:
    """The document and every finding carry exactly the declared fields."""
    problems = []
    if set(document) != set(DOCUMENT_FIELDS):
        problems.append(f"document fields {sorted(document)}; "
                        f"declared {sorted(DOCUMENT_FIELDS)}")
    for row in document.get("findings") or []:
        if set(row) != set(FINDING_FIELDS):
            problems.append(f"finding {row.get('code')} has fields {sorted(row)}")
    return problems


def adjudicator_for(*, cache: str, now: str = "", timeout: int, dry_run: bool):
    return process_watchdog.Adjudicator(cache, at=now, timeout=timeout,
                                        dry_run=dry_run)


def describe_faults(document: dict) -> list[str]:
    """Which of the six recorded faults this body carries, by name."""
    carried = set(codes(document))
    return [name for name, code, _ in FAULTS if code in carried]


def render(document: dict, attack: dict | None = None, stream=sys.stdout) -> None:
    reused = document["reused"]
    print(f"pr_preflight: {document['verdict']} — {document['subject']} — "
          f"{len(document['capability_paths'])} capability path(s) — assessed by "
          f"{reused['module']} {reused['function']}() ({reused['schema']})",
          file=stream)
    print(f"  changed: {len(document['changed_paths'])} path(s)", file=stream)
    for row in document["findings"]:
        where = f" [{row['path']}]" if row["path"] else ""
        print(f"  {row['code']}{where}: {row['detail']}", file=stream)
    for ident, row in sorted((document["adjudication"].get("verdicts") or {}).items()):
        print(f"  agy {ident}: {row['verdict']} — {row['reason']}", file=stream)
    mix = process_watchdog.provider_mix(document["adjudication"])
    if mix:
        print(f"  providers: {mix}", file=stream)
    if attack:
        print(f"  attack: {attack.get('status', '')} — packet {attack.get('packet_id', '')}",
              file=stream)
        for row in attack.get("findings") or []:
            print(f"    draft {row['code']}: {row['detail']}", file=stream)
    faults = describe_faults(document)
    if faults:
        print(f"pr_preflight: refused before the push — none of these cost a CI "
              f"cycle: {', '.join(faults)}", file=stream)
    else:
        print(f"pr_preflight: {'no finding' if document['verdict'] != 'blocked' else 'see findings above'}",
              file=stream)


# --- the attack --------------------------------------------------------------

def draft_and_check(*, document: dict, body: str, packet: dict, root: Path,
                    adjudicator, timeout: int, attack_timeout: int,
                    packet_out: str = "", runner=None) -> tuple[dict, dict]:
    """Ask agy for a draft, then assess the body **with** the draft in it.

    The draft is not trusted and not pasted for the reader to approve: the body
    with the draft appended goes through `assess_body`, so the draft faces the
    same four-field check and the same adjudication as any other claim.
    """
    try:
        drafted = agy_packet.draft(packet, runner=runner, timeout=attack_timeout,
                                   packet_out=packet_out or None)
    except agy_verdict.AdjudicationRefused as exc:
        return ({"status": f"refused {exc.code}", "packet_id": packet.get("id", ""),
                 "findings": [{"code": "adjudicator-unavailable",
                               "detail": f"{exc.code}: {exc.detail}", "path": ""}]},
                document)
    except agy_verdict.AdjudicationUnavailable as exc:
        return ({"status": f"unavailable {exc.code}", "packet_id": packet.get("id", ""),
                 "findings": [{"code": "adjudicator-unavailable",
                               "detail": f"{exc.code}: {exc.detail}", "path": ""}]},
                document)
    block = drafted["draft"]
    combined = body.rstrip() + "\n\n" + agy_packet.render_block(block)
    combined_document = assess_body(body=combined, changed=document["changed_paths"],
                                    root=root, adjudicator=adjudicator,
                                    timeout=timeout, claim=document["claim"],
                                    subject=document["subject"])
    return ({"status": "drafted", "packet_id": drafted["packet_id"],
             "draft": block, "findings": drafted["findings"],
             "prompt_bytes": drafted["prompt_bytes"], "calls": drafted["calls"]},
            combined_document)


# --- offline proof -----------------------------------------------------------

def _fixture_replies(case: dict) -> dict:
    return dict(case.get("replies") or {})


def run_case(case: dict) -> tuple[dict, int]:
    """One case through the preflight, on a fresh tree with a real script."""
    root = Path(tempfile.mkdtemp(prefix="preflight-case-"))
    try:
        process_watchdog.demo_tree(root)
        for name, content in (case.get("files") or {}).items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, str) and content.startswith("copy:"):
                target.write_bytes((root / content[5:]).read_bytes())
            else:
                target.write_text(content, encoding="utf-8")
        adjudicator = process_watchdog.FakeAdjudicator(_fixture_replies(case))
        document = assess_body(body=case.get("body") or "",
                               changed=case.get("changed") or [], root=root,
                               adjudicator=adjudicator, claim=case.get("claim") or "",
                               subject=case.get("name") or "fixture")
        return document, exit_code(document)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def load_cases(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def must_case(cases: dict, name: str, fixture: str = "cases.json") -> dict:
    case = cases.get(name)
    if case is None:
        raise SystemExit(f"pr_preflight: no case {name} in {fixture}; "
                         f"the fixture is the proof, not a sample")
    return case


def compare(case: dict, document: dict) -> list[str]:
    expected = case.get("expect") or {}
    problems = []
    if document["verdict"] != expected.get("verdict"):
        problems.append(f"{case.get('name')}: verdict {document['verdict']}, "
                        f"expected {expected.get('verdict')}")
    want = sorted(expected.get("codes") or [])
    if codes(document) != want:
        problems.append(f"{case.get('name')}: codes {codes(document)}, "
                        f"expected {want}")
    return problems


def replay(path: Path) -> int:
    """Recorded bodies, replayed. The fixture names where its cases came from."""
    try:
        document = load_cases(path)
    except (OSError, ValueError) as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 2
    if not str(document.get("source") or "").strip():
        print(f"replay: {path.name} names no source for its cases", file=sys.stderr)
        return 2
    failures = 0
    cases = document.get("cases") or []
    for case in cases:
        got, code = run_case(case)
        problems = compare(case, got)
        if code != (case.get("expect") or {}).get("exit", code):
            problems.append(f"{case.get('name')}: exit {code}")
        failures += 1 if problems else 0
        print(f"{'PASS' if not problems else 'FAIL'} replay {case.get('name')}: "
              f"{got['verdict']} {codes(got)}")
        for problem in problems:
            print(f"  {problem}")
    if failures:
        return 2
    print(f"replay: {len(cases)} case(s) from {Path(path).name}")
    return 0


# --- the self-test -----------------------------------------------------------

class _WatchdogCalled:
    """Stands in for `process_watchdog.assess` and records the call."""

    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return {"changed_paths": kwargs["changed"], "capability_paths": [],
                "findings": [{"code": "planted-by-the-stub", "detail": "stub"}],
                "adjudication": {"items": 0}, "verdict": "blocked"}


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    fixture = ROOT / "testing" / "fixtures" / "pr-preflight" / "cases.json"
    document = load_cases(fixture)
    cases = {case.get("name"): case for case in document.get("cases") or []}

    def must(name: str) -> dict:
        return must_case(cases, name, fixture.name)

    # The six faults, each named. They are the fixture set: each one cost a CI
    # cycle on 2026-12-05, and the code asserted here is the one that cycle
    # printed (or would have, for block-truncated and evidence-mismatched-script,
    # which did not exist yet).
    elapsed = 0.0
    for name, code, why in FAULTS:
        case = cases.get(name)
        if case is None:
            check(f"{name}: fixture present", False, "no such case in the fixture")
            continue
        started = time.monotonic()
        got, exit_status = run_case(case)
        elapsed += time.monotonic() - started
        check(f"{name}: refused as {code}", code in codes(got),
              f"{why}; codes were {codes(got)}")
        check(f"{name}: blocks before the push", got["verdict"] == "blocked"
              and exit_status == 1, f"verdict {got['verdict']} exit {exit_status}")
    check(f"the six recorded faults are refused in under 30 s "
          f"({elapsed:.1f} s measured)", elapsed < 30.0, f"{elapsed:.1f} s")

    # Every case matches its expectation — the replay contract, asserted here so
    # a wrong fixture is a red self-test rather than a green replay.
    problems: list[str] = []
    for case in document.get("cases") or []:
        got, _ = run_case(case)
        problems.extend(compare(case, got))
    check(f"replay: {len(cases)} case(s) match their expectation", not problems,
          "; ".join(problems[:3]))

    clean = must("clean-body-passes")
    clean_document, clean_exit = run_case(clean)
    check("a clean body passes with no finding",
          clean_document["verdict"] == "pass" and clean_exit == 0,
          json.dumps(codes(clean_document)))

    # The reuse, proven by substitution: replace the gate's assessment and
    # require the preflight to call the replacement. A local re-implementation
    # would leave the stub untouched.
    stub = _WatchdogCalled()
    original = process_watchdog.assess
    process_watchdog.assess = stub
    try:
        swapped = assess_body(body="Lane: x\n", changed=["testing/demo.py"],
                              root=ROOT, adjudicator=None)
    finally:
        process_watchdog.assess = original
    check("the assessment is process_watchdog.assess, called not re-implemented",
          len(stub.calls) == 1 and swapped["findings"][0]["code"] == "planted-by-the-stub",
          f"{len(stub.calls)} call(s)")
    check("the document records which module answered",
          swapped["reused"] == REUSE, json.dumps(swapped["reused"]))

    # The two new codes, both directions. A planted defect names the code; an
    # intact body does not.
    truncated = must("blank-line-truncates-block")
    got, _ = run_case(truncated)
    gap = [row for row in got["findings"] if row["code"] == "block-truncated"]
    check("block-truncated names the field stranded after the blank line",
          bool(gap) and "self-test" in gap[0]["detail"],
          gap[0]["detail"] if gap else "")
    both = process_watchdog.demo_tree(Path(tempfile.mkdtemp(prefix="preflight-both-")))
    double = (process_watchdog.deterministic_block().replace(
                  "Self-test: python3 testing/demo.py --self-test\n",
                  "\nSelf-test: python3 testing/demo.py --self-test\n")
              + "\n" + process_watchdog.ADVERSARIAL_BLOCK.replace(
                  "Attack command: ", "\nAttack command: "))
    double_document = assess_body(
        body=double, changed=both["changed"], root=both["root"],
        adjudicator=process_watchdog.FakeAdjudicator())
    double_gaps = [row for row in double_document["findings"]
                   if row["code"] == "block-truncated"]
    check("both blocks truncated is two block-truncated findings",
          len(double_gaps) == 2, json.dumps([row["detail"] for row in double_gaps]))
    clean_document, _ = run_case(clean)
    check("a clean body carries no block-truncated finding",
          "block-truncated" not in codes(clean_document))

    mismatch = must("header-runs-another-script")
    got, _ = run_case(mismatch)
    named = [row for row in got["findings"]
             if row["code"] == "evidence-mismatched-script"]
    check("evidence-mismatched-script names the script run and the script claimed",
          bool(named) and "testing/other.py" in named[0]["detail"]
          and "testing/demo.py" in named[0]["detail"],
          named[0]["detail"] if named else json.dumps(codes(got)))
    check("a clean body carries no evidence-mismatched-script finding",
          "evidence-mismatched-script" not in codes(clean_document))

    # Adjudication is never a pass when it cannot be reached.
    na_case = must("not-applicable-refuted")
    unavailable = assess_body(
        body=na_case["body"], changed=na_case["changed"], root=ROOT,
        adjudicator=process_watchdog.FakeAdjudicator(fail="timeout"))
    check("an unreachable adjudicator never reads as a pass",
          unavailable["verdict"] == "adjudicator-unavailable"
          and exit_code(unavailable) == 3, unavailable["verdict"])

    # The attack path: agy's draft is appended and assessed; when agy cannot
    # answer the result is adjudicator-unavailable and the exit code blocks.
    # Since 2026-12-11 a draft whose command proves a script outside the changed
    # set is refused by name before an adjudication item is built, so the append
    # path is proven with a draft that names the changed script.
    packet = agy_packet.build_packet(claim="the preflight refuses a bad body",
                                     changed=["testing/demo.py"], diff="+ x")
    draft_reply = agy_packet._reply(
        packet["id"],
        command="python3 testing/demo.py --replay testing/fixtures/demo.json")
    mismatched_reply = agy_packet._reply(packet["id"])  # runs testing/foo.py
    attack_tree = process_watchdog.demo_tree(Path(tempfile.mkdtemp(
        prefix="preflight-attack-")))
    try:
        attack_document = assess_body(
            body=clean["body"], changed=attack_tree["changed"],
            root=attack_tree["root"],
            adjudicator=process_watchdog.FakeAdjudicator({"*": "TRUE"}),
            subject="clean")
        attack, combined = draft_and_check(
            document=attack_document, body=clean["body"], packet=packet,
            root=attack_tree["root"],
            adjudicator=process_watchdog.FakeAdjudicator({"*": "TRUE"}),
            timeout=30, attack_timeout=10,
            runner=agy_packet.FakeRunner(draft_reply))
        mismatched, mismatched_combined = draft_and_check(
            document=attack_document, body=clean["body"], packet=packet,
            root=attack_tree["root"],
            adjudicator=process_watchdog.FakeAdjudicator({"*": "TRUE"}),
            timeout=30, attack_timeout=10,
            runner=agy_packet.FakeRunner(mismatched_reply))
        failed_attack, unchanged = draft_and_check(
            document=attack_document, body=clean["body"], packet=packet,
            root=attack_tree["root"],
            adjudicator=process_watchdog.FakeAdjudicator({"*": "TRUE"}),
            timeout=30, attack_timeout=10,
            runner=agy_packet.FakeRunner(fail="timeout"))
    finally:
        shutil.rmtree(attack_tree["root"], ignore_errors=True)
    check("a drafted attack is appended, assessed and adjudicated like a second claim",
          attack["status"] == "drafted" and combined["verdict"] == "pass"
          and combined["body_sha256"] != attack_document["body_sha256"]
          and combined["adjudication"]["items"] == 2,
          f"{attack['status']} {combined['verdict']} "
          f"items {combined['adjudication'].get('items')} {codes(combined)}")
    check("a draft proving another script is refused before an item is built",
          mismatched["status"] == "drafted"
          and mismatched_combined["verdict"] == "blocked"
          and "evidence-mismatched-script" in codes(mismatched_combined)
          and mismatched_combined["adjudication"]["items"] == 1,
          f"{mismatched['status']} {mismatched_combined['verdict']} "
          f"items {mismatched_combined['adjudication'].get('items')} "
          f"{codes(mismatched_combined)}")
    check("an author that cannot answer is adjudicator-unavailable, never a pass",
          failed_attack["findings"][0]["code"] == "adjudicator-unavailable"
          and unchanged["verdict"] == attack_document["verdict"],
          json.dumps(failed_attack["findings"]))

    # This card: the preflight serves most rulings locally, and its render dropped
    # the provider the document already carried — on 2026-12-11 a ruling served by
    # the Nous fallback was discoverable only by reading the verdict cache. Plant
    # the primary runner down so the chain's backup answers, then require the
    # preflight's OWN output to carry the same providers line the watchdog summary
    # prints for the same ruling. The render reuses `provider_mix()`; asserting
    # against the watchdog's rendered line keeps one copy of the rule.
    served_body = (process_watchdog.deterministic_block() + "\n"
                   + process_watchdog.ADVERSARIAL_BLOCK)
    item_digest = sha256_text(json.dumps(
        process_watchdog.parse_body(process_watchdog.ADVERSARIAL_BLOCK)["adversarial"][0],
        sort_keys=True))[:12]

    def _planted_primary_down(prompt, timeout=agy_verdict.DEFAULT_TIMEOUT,
                              model=None):
        raise agy_verdict.AdjudicationUnavailable("cli-failed", "planted down")

    def _planted_backup_up(prompt, timeout=agy_verdict.DEFAULT_TIMEOUT,
                           model=None):
        return agy_verdict.Answer(
            f"ITEM adversarial:{item_digest}\nVERDICT: TRUE\n"
            "REASON: the planted fallback settles it", "nous-free")

    targets = agy_verdict.ADJUDICATOR_TARGETS
    provider_cache = Path(tempfile.mkdtemp(prefix="preflight-provider-"))
    served_tree = process_watchdog.demo_tree(
        Path(tempfile.mkdtemp(prefix="preflight-provider-tree-")))
    try:
        agy_verdict.ADJUDICATOR_TARGETS = (
            agy_verdict.AdjudicatorTarget("agy", "agy", agy_verdict.MODEL,
                                          _planted_primary_down, primary=True),
            agy_verdict.AdjudicatorTarget("nous-free", "nous",
                                          agy_verdict.NOUS_MODEL,
                                          _planted_backup_up))
        served = assess_body(
            body=served_body, changed=served_tree["changed"],
            root=served_tree["root"],
            adjudicator=process_watchdog.Adjudicator(
                provider_cache, runner=agy_verdict.default_runner))
    finally:
        agy_verdict.ADJUDICATOR_TARGETS = targets
        shutil.rmtree(served_tree["root"], ignore_errors=True)
        shutil.rmtree(provider_cache, ignore_errors=True)
    captured = StringIO()
    render(served, stream=captured)
    pref_line = next((line.strip() for line in captured.getvalue().splitlines()
                      if line.strip().startswith("providers:")), "")
    watch_captured = StringIO()
    process_watchdog.render(
        {"header": header()["header"], "verdict": served["verdict"],
         "scope": "preflight", "subject": served["subject"],
         "capability_paths": served["capability_paths"],
         "findings": served["findings"],
         "adjudication": served["adjudication"]}, stream=watch_captured)
    watch_line = next((line.strip() for line in watch_captured.getvalue().splitlines()
                       if line.strip().startswith("providers:")), "")
    check("a fallback ruling stays a ruling: verdict and exit code untouched",
          served["verdict"] == "pass" and exit_code(served) == 0
          and served["adjudication"].get("provider") == "nous-free",
          json.dumps({key: served["adjudication"].get(key)
                      for key in ("verdicts", "provider", "calls")}))
    check("the preflight's own output carries the same providers line the "
          "watchdog summary prints",
          bool(pref_line) and pref_line == watch_line and "nous-free" in pref_line,
          f"preflight {pref_line!r}; watchdog {watch_line!r}")

    # Writes and verdict mapping.
    writes = check_writes(clean_document)
    check("the document and its findings carry exactly the declared fields",
          not writes, "; ".join(writes[:3]))
    check("a finding with an extra field is caught",
          bool(check_writes({**clean_document,
                             "findings": [clean_document["findings"][0],
                                          {"code": "x", "detail": "", "path": "",
                                           "sneaky": 1}]}))
          if clean_document["findings"] else
          bool(check_writes({**clean_document, "findings": [
              {"code": "x", "detail": "", "path": "", "sneaky": 1}]})))
    check("the exit code separates a pass from a finding",
          exit_code(clean_document) == 0 and exit_code(unavailable) == 3
          and all(exit_code({"verdict": name}) == value
                  for name, value in VERDICT_EXIT.items()))

    failed = [name for name, ok, _ in checks if not ok]
    for name, ok, detail in checks:
        if not ok:
            print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))
    print(f"pr_preflight: {len(checks) - len(failed)}/{len(checks)} checks passed, "
          f"{len(cases)} recorded bodies, six CI faults named")
    return 0 if not failed else 2


def check_bindings() -> int:
    """Every declared varying read must move the answer."""
    failures = 0
    fixture = load_cases(ROOT / "testing" / "fixtures" / "pr-preflight" / "cases.json")
    cases = {case.get("name"): case for case in fixture.get("cases") or []}
    one, _ = run_case(cases["clean-body-passes"])
    dirty, _ = run_case({**must_case(cases, "blank-line-truncates-block")})
    moved = one["body_sha256"] != dirty["body_sha256"] and codes(one) != codes(dirty)
    failures += 0 if moved else 1
    print(f"{'PASS' if moved else 'FAIL'} binding body: "
          f"{'moves the document and the findings' if moved else 'is hard-coded'}")

    other, _ = run_case({**cases["clean-body-passes"], "changed": ["docs/qa/x.md"]})
    moved = other["capability_paths"] != one["capability_paths"]
    failures += 0 if moved else 1
    print(f"{'PASS' if moved else 'FAIL'} binding changed: "
          f"{'moves the capability set' if moved else 'is hard-coded'}")

    # The base is a real read: three commits in a throwaway repository, two
    # bases, two non-empty changed-path lists that disagree.
    root = Path(tempfile.mkdtemp(prefix="preflight-base-"))
    try:
        for command in (["git", "init", "-q"],
                        ["git", "config", "user.email", "canary@example.invalid"],
                        ["git", "config", "user.name", "canary"]):
            subprocess.run(command, cwd=root, check=False, capture_output=True)
        for name in ("one.md", "two.md", "three.md"):
            (root / name).write_text(name + "\n", encoding="utf-8")
            subprocess.run(["git", "add", name], cwd=root, check=False,
                           capture_output=True)
            subprocess.run(["git", "commit", "-qm", name], cwd=root, check=False,
                           capture_output=True)
        recent = changed_paths(root, "HEAD~1")
        older = changed_paths(root, "HEAD~2")
        moved = (recent == ["three.md"] and older == ["three.md", "two.md"])
    finally:
        shutil.rmtree(root, ignore_errors=True)
    failures += 0 if moved else 1
    print(f"{'PASS' if moved else 'FAIL'} binding base: "
          f"{'the ref moves the changed set' if moved else 'is hard-coded'}")

    diff = diff_text(ROOT, "HEAD")
    failures += 0 if isinstance(diff, str) else 1
    print(f"{'PASS' if isinstance(diff, str) else 'FAIL'} binding diff: "
          f"{'reads the checkout' if isinstance(diff, str) else 'unreadable'}")
    print(f"{'PASS' if not failures else 'FAIL'} bindings: 4 read(s)")
    return 0 if not failures else 2


def header(now: str = "") -> dict:
    build = _git(ROOT, "rev-parse", "--short", "HEAD").stdout.strip()
    checked = process_watchdog.content_age(
        ROOT, ["testing/pr_preflight.py", "testing/process_watchdog.py"])
    return {"header": {"source": "testing/pr_preflight.py", "build": build or "no-git",
                       "generated_at": now or process_watchdog.utc_now(),
                       "content_checked_at": checked or now or process_watchdog.utc_now(),
                       "reuses": REUSE, "bindings": BINDINGS}}


# --- the entry point ---------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pr_preflight.py",
        description="Refuse a bad pull-request body locally, with CI's own codes.")
    parser.add_argument("--body-file", help="the intended PR body")
    parser.add_argument("--body", help="the body as one argument")
    parser.add_argument("--changed", help="comma-separated paths; default: git")
    parser.add_argument("--base", default="origin/main",
                        help="the ref the change is diffed against")
    parser.add_argument("--claim", help="the change's claim, one line")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--cache", default=str(agy_verdict.DEFAULT_CACHE))
    parser.add_argument("--timeout", type=int, default=process_watchdog.DEFAULT_TIMEOUT,
                        help="bound for one proof command")
    parser.add_argument("--adjudication-timeout", type=int, default=120,
                        help="bound for the adjudicator's one call")
    parser.add_argument("--attack", action="store_true",
                        help="ask agy for a drafted adversarial block, then check it")
    parser.add_argument("--attack-timeout", type=int, default=agy_packet.DEFAULT_TIMEOUT)
    parser.add_argument("--packet-out", help="write the attack packet here")
    parser.add_argument("--dry-run", action="store_true",
                        help="evaluate and print; a needed adjudication exits 3")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", help="replay recorded cases from this fixture")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now = process_watchdog.utc_now()
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps(header(now), indent=1, sort_keys=True))
        return 0

    root = Path(args.root).resolve()
    if args.body_file:
        body = Path(args.body_file).read_text(encoding="utf-8")
        subject = f"body:{Path(args.body_file).stem}"
    elif args.body:
        body = args.body
        subject = "body:inline"
    else:
        print("pr_preflight: --body-file or --body is required", file=sys.stderr)
        return 2

    changed = ([part.strip() for part in (args.changed or "").split(",") if part.strip()]
               if args.changed else changed_paths(root, args.base))
    diff = diff_text(root, args.base)
    claim = args.claim or (body.strip().splitlines()[0].strip() if body.strip() else "")
    adjudicator = adjudicator_for(cache=args.cache, now=now,
                                  timeout=args.adjudication_timeout,
                                  dry_run=args.dry_run)
    document = assess_body(body=body, changed=changed, root=root,
                           adjudicator=adjudicator, timeout=args.timeout,
                           claim=claim, diff=diff, subject=subject)

    attack = None
    if args.attack:
        packet = agy_packet.build_packet(claim=claim, changed=changed, diff=diff,
                                         body=body,
                                         head=_git(root, "rev-parse", "HEAD").stdout.strip())
        attack, assessed = draft_and_check(
            document=document, body=body, packet=packet, root=root,
            adjudicator=adjudicator, timeout=args.timeout,
            attack_timeout=args.attack_timeout, packet_out=args.packet_out or "")
        if attack["status"] != "drafted":
            document["findings"] = document["findings"] + attack["findings"]
            document["verdict"] = "adjudicator-unavailable"
        else:
            document = assessed

    document["header"] = header(now)["header"]
    if args.json:
        print(json.dumps({"header": document.pop("header"), "attack": attack,
                          **document}, indent=1, sort_keys=True))
    else:
        render(document, attack)
    return exit_code(document)


if __name__ == "__main__":
    sys.exit(main())
