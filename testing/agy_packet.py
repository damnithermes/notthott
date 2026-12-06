#!/usr/bin/env python3
"""agy_packet.py — ask `agy` to draft the attack, then check the draft like any
other claim.

`testing/process_watchdog.py` sends an adversarial block to `agy` to *judge* it.
Nothing in the repository asked `agy` to *write* one, so a worker drafting a
pull-request body had to invent its own attack and could not tell a real one from
a plausible sentence. On 2026-12-05 the same body shape cost six CI cycles, and
the fault agy caught by hand — a proof whose command exercised `lab/voice/echo.py`
while the body claimed `testing/design_reference.py` — is exactly the fault a
drafted attack is for.

This module builds a self-contained packet and returns a drafted block:

  * **The packet is the whole input.** The claim, the changed paths, the diff (or
    its recorded file) and the intended body go into one JSON document. Nothing
    the adjudicator needs is left in a workspace it cannot see, and the packet is
    written to a file *before* the call, so a flaked call leaves its input on
    disk for the next run.
  * **The call is bounded.** It uses `agy_verdict.default_runner` — the same
    wrapper, the same timeout and the same failure codes as the adjudicator. A
    missing CLI, a timeout, an empty or unparseable reply is
    `AdjudicationUnavailable`: an absent draft blocks the line, it never passes
    as a check that was never written.
  * **No side closes its own claim.** `agy` drafts; this module checks the draft
    with `process_watchdog.check_adversarial` — the same four fields and the same
    minimum lengths a body's block faces — and `pr_preflight` then puts the body
    through the same assessment CI runs. A draft agy likes is still a draft.

Measured on 2026-12-05: agy in plan mode denies its own shell
(`denied_actions: [{"action": "command", "display_name": "Bash"}]`) and returns
an **empty response** when the prompt invites investigation, so the drafting
prompt states that the packet is the only input. With that sentence in the
prompt the same wrapper answers a draft in about ten seconds.

    python3 testing/agy_packet.py --claim "..." --changed testing/foo.py \\
        --diff-file change.diff --out draft.md
    python3 testing/agy_packet.py --packet packet.json --json
    python3 testing/agy_packet.py --self-test
    python3 testing/agy_packet.py --replay testing/fixtures/agy-packet/cases.json
    python3 testing/agy_packet.py --check-bindings
    python3 testing/agy_packet.py --header

Exit codes: 0 a draft came back and its fields are complete; 1 usage or a draft
whose fields are too thin to be a check; 2 a failed self-test or replay; 3 the
author could not answer (no CLI, timeout, empty reply, another packet's draft).

Standard library only. No clock in the packet: the same inputs produce the same
bytes, which is what `--check-bindings` proves.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agy_verdict  # noqa: E402  (sibling module: one call shape, one cache rule)
import process_watchdog  # noqa: E402  (sibling module: one field rule)

SCHEMA = "agy-packet/1"
DRAFT_SCHEMA = "agy-draft/1"
MODEL = agy_verdict.MODEL
# The drafted block faces the same field minimums the body faces. Imported, not
# restated: a second copy of this table would disagree on the first edit.
check_adversarial = process_watchdog.check_adversarial
MAX_PACKET_BYTES = agy_verdict.MAX_EVIDENCE_BYTES   # the prompt has to fit one argv
DEFAULT_TIMEOUT = 120                               # agy timed out at 2m0s on 2026-12-05

# The reads this module is built on, and the fields every draft carries.
# `--check-bindings` sends a sentinel through each varying read and requires the
# packet bytes and the prompt to move: a claim hard-coded into the module would
# draft the same attack for every change while every other gate stayed green.
BINDINGS = {
    "reads": {
        "claim": {"kind": "request", "varies": True,
                  "why": "the claim is what the attack is against"},
        "changed": {"kind": "request", "varies": True,
                    "why": "the changed paths say where the attack lands"},
        "diff": {"kind": "source", "varies": True,
                 "why": "the diff is the evidence the draft has to point at"},
        "body": {"kind": "request", "varies": True,
                 "why": "the intended PR body is the claim's own wording"},
    },
    "writes": ["packet_id", "claim", "changed_paths", "diff_sha256", "prompt_sha256",
               "prompt_bytes", "calls", "draft", "findings", "ok", "at"],
}
DRAFT_FIELDS = tuple(process_watchdog.ADV_FIELDS)
# The labels the block carries, exactly as the body contract prints them.
DRAFT_LABELS = {"attack": "Attack", "attack command": "Attack command",
                "attack output": "Attack output", "forced change": "Forced change"}
RESULT_FIELDS = tuple(BINDINGS["writes"])

PROMPT_TEMPLATE = """You are drafting an adversarial check inside a repository
gate. The model answering is {model}.

You have no tools and no repository access: do not run anything, do not open a
file. Answer only from the packet below. A check you cannot point at in the
packet is worse than no check.

The change claims: {claim}

PACKET:
{packet}

Reply with exactly one block, in this form, and nothing else:

ITEM {packet_id}
ATTACK: <one line naming the check>
ATTACK COMMAND: <a command a person could run in the checkout, quoted from the packet>
ATTACK OUTPUT: <what that command prints when the claim is false, and when it is true>
FORCED CHANGE: <the one edit to the change that the attack forces>

Copy the item id exactly. A block for any other id is refused.
"""


def canonical_bytes(document) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def packet_id(packet: dict) -> str:
    material = {key: packet.get(key) for key in
                ("schema", "claim", "changed_paths", "diff", "body")}
    return hashlib.sha256(canonical_bytes(material)).hexdigest()[:12]


def build_packet(*, claim: str, changed: list[str], diff: str = "",
                 body: str = "", head: str = "") -> dict:
    """One self-contained question. Same inputs, same bytes, no clock."""
    packet = {
        "schema": SCHEMA,
        "claim": (claim or "").strip(),
        "changed_paths": sorted(dict.fromkeys(
            path.replace("\\", "/").lstrip("./") for path in changed if path.strip())),
        "diff": (diff or "").strip(),
        "diff_sha256": hashlib.sha256((diff or "").encode("utf-8")).hexdigest(),
        "body": (body or "").strip(),
        "head": (head or "").strip(),
    }
    packet["id"] = packet_id(packet)
    return packet


def render_prompt(packet: dict, model: str = MODEL) -> str:
    """The packet, the claim, and the reply shape. Nothing else is sent."""
    payload = {key: packet.get(key) for key in
               ("schema", "id", "claim", "changed_paths", "diff", "body", "head")}
    text = PROMPT_TEMPLATE.format(
        model=model or MODEL, claim=packet.get("claim") or "(the body states none)",
        packet=json.dumps(payload, indent=1, sort_keys=True),
        packet_id=packet.get("id") or "")
    size = len(text.encode("utf-8"))
    if size > MAX_PACKET_BYTES:
        raise agy_verdict.AdjudicationRefused(
            "packet-too-large",
            f"{size} B > {MAX_PACKET_BYTES} B; name the diff file and the paths "
            f"rather than pasting a whole tree into one prompt")
    return text


def parse_draft(text: str, expected_id: str) -> dict:
    """Exactly the four fields, for the packet that was asked. Or a refusal."""
    block: dict[str, str] = {}
    current = None
    owner = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        upper = line.upper()
        if upper.startswith("ITEM "):
            owner = line[5:].strip().strip("*`").strip()
            current = None
            continue
        field = process_watchdog.FIELD.match(line)
        if field and not line[:1].isspace():
            name = field.group(1).strip().lower()
            if owner and name in DRAFT_FIELDS:
                current = name
                block[name] = field.group(2).strip()
                continue
        if current and line:
            block[current] = (block.get(current, "") + " " + line).strip()
    if owner and expected_id and owner != expected_id:
        raise agy_verdict.AdjudicationUnavailable(
            "draft-for-another-packet",
            f"the draft answers {owner}, the packet is {expected_id}")
    missing = [name for name in DRAFT_FIELDS if not (block.get(name) or "").strip()]
    if missing:
        raise agy_verdict.AdjudicationUnavailable(
            "draft-incomplete",
            f"the reply carries no {', '.join(missing)} line; an author that "
            f"cannot answer blocks the line")
    return block


def draft(packet: dict, *, runner=None, timeout: int = DEFAULT_TIMEOUT,
          model: str = MODEL, packet_out: Path | str | None = None,
          at: str = "") -> dict:
    """One bounded call. Returns the draft and its field findings.

    The packet is written before the call: a timeout leaves the exact input on
    disk for the next run, and a draft is never produced from a packet nobody
    can re-read.
    """
    prompt = render_prompt(packet, model)
    if packet_out:
        path = Path(packet_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(packet, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
    runner = runner or agy_verdict.default_runner
    try:
        text = runner(prompt, timeout=timeout, model=model or MODEL)
    except agy_verdict.AdjudicationUnavailable:
        raise
    except Exception as exc:                    # a runner that crashes is no draft
        raise agy_verdict.AdjudicationUnavailable(
            "runner-crashed", f"{type(exc).__name__}: {exc}")
    if not isinstance(text, str) or not text.strip():
        raise agy_verdict.AdjudicationUnavailable(
            "empty-response", "agy answered nothing; the packet is on disk")
    block = parse_draft(text, packet.get("id") or "")
    problems, _ = check_adversarial(block)
    return {
        "packet_id": packet.get("id") or "",
        "claim": packet.get("claim") or "",
        "changed_paths": packet.get("changed_paths") or [],
        "diff_sha256": packet.get("diff_sha256") or "",
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "prompt_bytes": len(prompt.encode("utf-8")),
        "calls": 1,
        "draft": block,
        "findings": problems,
        "ok": not problems,
        "at": at,
    }


def render_block(block: dict) -> str:
    """The draft as the markdown block a pull-request body carries."""
    return ("Skill-use: adversarial\n"
            + "\n".join(f"{DRAFT_LABELS[name]}: {block[name]}" for name in DRAFT_FIELDS)
            + "\n")


def check_writes(rows: list[dict]) -> list[str]:
    """Every result carries exactly the declared fields."""
    problems = []
    for row in rows:
        if set(row) != set(RESULT_FIELDS):
            problems.append(f"row {row.get('packet_id')} has fields "
                            f"{sorted(row)}; declared {sorted(RESULT_FIELDS)}")
        if not set(DRAFT_FIELDS) <= set(row.get("draft") or {}):
            problems.append(f"row {row.get('packet_id')} draft lacks a field")
    return problems


# --- offline proof -----------------------------------------------------------

def _packet(claim: str = "the tool refuses a bad body", diff: str = "+ x = 1",
            changed: tuple[str, ...] = ("testing/foo.py",)) -> dict:
    return build_packet(claim=claim, changed=list(changed), diff=diff,
                        body="Lane: implementation", head="0" * 40)


def _reply(ident: str, *, attack: str = "run the tool on a truncated body",
           command: str = "python3 testing/foo.py --self-test",
           output: str = 'exit 1, "block-truncated" on the bad body, exit 0 on the good',
           forced: str = "the tool now refuses a blank line inside a block") -> str:
    return (f"ITEM {ident}\nATTACK: {attack}\nATTACK COMMAND: {command}\n"
            f"ATTACK OUTPUT: {output}\nFORCED CHANGE: {forced}\n")


class FakeRunner:
    """A recorded reply and a call counter. No quota, no clock."""

    def __init__(self, text: str = "", fail: str = ""):
        self.text = text
        self.fail = fail
        self.calls = 0

    def __call__(self, prompt, timeout=DEFAULT_TIMEOUT, model=MODEL):
        self.calls += 1
        if self.fail:
            raise agy_verdict.AdjudicationUnavailable(self.fail, "planted")
        return self.text


def self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    packet = _packet()
    same = _packet()
    check("the packet is a pure function of its inputs",
          canonical_bytes(packet) == canonical_bytes(same) and packet["id"] == same["id"])
    moved = _packet(claim="a different claim")
    check("a different claim is a different packet id", packet["id"] != moved["id"])

    runner = FakeRunner(_reply(packet["id"]))
    result = draft(packet, runner=runner,
                   packet_out=Path(os.environ.get("TMPDIR", "/tmp")) / "agy-packet-selftest.json")
    check("a recorded draft parses into all four fields",
          set(result["draft"]) == set(DRAFT_FIELDS) and result["ok"],
          json.dumps(result["findings"]))
    check("the draft is one call", result["calls"] == 1 and runner.calls == 1)
    check("the four-field check is the watchdog's own function",
          check_adversarial is process_watchdog.check_adversarial)
    check("the result carries exactly the declared fields", not check_writes([result]),
          "; ".join(check_writes([result])))

    for code in ("no-cli", "timeout", "cli-failed", "empty-response"):
        try:
            draft(packet, runner=FakeRunner(_reply(packet["id"]), fail=code))
            check(f"an author that fails ({code}) is never a draft", False)
        except agy_verdict.AdjudicationUnavailable as exc:
            check(f"an author that fails ({code}) is never a draft", exc.code == code, exc.code)

    try:
        draft(packet, runner=FakeRunner(""))
        check("an empty reply is unavailable, never an empty draft", False)
    except agy_verdict.AdjudicationUnavailable as exc:
        check("an empty reply is unavailable, never an empty draft",
              exc.code == "empty-response", exc.code)

    try:
        draft(packet, runner=FakeRunner(_reply("another-packet")))
        check("a draft for another packet is refused by name", False)
    except agy_verdict.AdjudicationUnavailable as exc:
        check("a draft for another packet is refused by name",
              exc.code == "draft-for-another-packet", exc.code)

    partial = _reply(packet["id"]).replace(
        "FORCED CHANGE: the tool now refuses a blank line inside a block\n", "")
    try:
        draft(packet, runner=FakeRunner(partial))
        check("a draft missing a field is refused by name", False)
    except agy_verdict.AdjudicationUnavailable as exc:
        check("a draft missing a field is refused by name",
              exc.code == "draft-incomplete" and "forced change" in exc.detail, exc.detail)

    thin = _reply(packet["id"], output="n/a")
    weak = draft(packet, runner=FakeRunner(thin))
    check("a draft whose output is a placeholder is not ok",
          not weak["ok"] and "adversarial-attack-output-empty"
          in [row["code"] for row in weak["findings"]],
          json.dumps(weak["findings"]))

    calls = FakeRunner(_reply(packet["id"]))
    huge = build_packet(claim="a" * 1000, changed=["testing/foo.py"],
                        diff="x" * (MAX_PACKET_BYTES + 10))
    try:
        draft(huge, runner=calls)
        check("an oversize packet is refused by name, before any call", False)
    except agy_verdict.AdjudicationRefused as exc:
        check("an oversize packet is refused by name, before any call",
              exc.code == "packet-too-large" and calls.calls == 0)

    # Capacity first: the packet reaches disk before the call, so a flaked call
    # leaves its input for the next run rather than a riddle.
    target = Path(os.environ.get("TMPDIR", "/tmp")) / "agy-packet-before-call.json"
    if target.exists():
        target.unlink()
    try:
        draft(packet, runner=FakeRunner(fail="timeout"), packet_out=target)
    except agy_verdict.AdjudicationUnavailable:
        pass
    written = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    check("the packet is on disk before the call that failed",
          written.get("id") == packet["id"])

    one = render_prompt(packet)
    two = render_prompt(moved)
    check("a changed claim moves the prompt", one != two)
    check("the prompt forbids tools (agy denies its own shell and goes silent)",
          "You have no tools" in one)
    check("the prompt carries the packet id to answer",
          packet["id"] in one)

    failed = [name for name, ok, _ in checks if not ok]
    for name, ok, detail in checks:
        if not ok:
            print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))
    print(f"agy_packet: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 0 if not failed else 2


def replay(path: Path) -> int:
    """Recorded packets and replies, replayed. The fixture names its source."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 2
    if not str(document.get("source") or "").strip():
        print(f"replay: {path.name} names no source for its cases", file=sys.stderr)
        return 2
    failures = 0
    for case in document.get("cases") or []:
        packet = build_packet(claim=case.get("claim") or "",
                              changed=case.get("changed") or [],
                              diff=case.get("diff") or "",
                              body=case.get("body") or "")
        response = (case.get("response") or "").replace("{id}", packet["id"])
        try:
            result = draft(packet, runner=FakeRunner(response))
            actual = {"ok": result["ok"],
                      "fields": sorted(result["draft"]),
                      "codes": [row["code"] for row in result["findings"]]}
        except agy_verdict.AdjudicationUnavailable as exc:
            actual = {"error": exc.code}
        except agy_verdict.AdjudicationRefused as exc:
            actual = {"error": exc.code}
        expected = dict(case.get("expect") or {})
        if "fields" in expected:
            expected["fields"] = sorted(expected["fields"])
        ok = actual == expected
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} replay {case.get('name')}: "
              f"{'as recorded' if ok else json.dumps(actual)}")
    if failures:
        return 2
    print(f"replay: {len(document.get('cases') or [])} case(s) from {Path(path).name}")
    return 0


def check_bindings() -> int:
    """Every declared varying read must move the packet and the prompt."""
    base = _packet()
    baseline = (base["id"], render_prompt(base))
    mutations = {
        "claim": _packet(claim="a different claim"),
        "changed": _packet(changed=("testing/bar.py",)),
        "diff": _packet(diff="+ y = 2"),
        "body": build_packet(claim=base["claim"], changed=base["changed_paths"],
                             diff=base["diff"], body="a different body"),
    }
    failures = 0
    for name, mutation in mutations.items():
        moved = (mutation["id"] != baseline[0]
                 and render_prompt(mutation) != baseline[1])
        failures += 0 if moved else 1
        print(f"{'PASS' if moved else 'FAIL'} binding {name}: "
              f"{'moves the packet and the prompt' if moved else 'is hard-coded'}")
    runner = FakeRunner(_reply(base["id"]))
    result = draft(base, runner=runner)
    failures += 0 if result["calls"] == 1 else 1
    print(f"{'PASS' if not failures else 'FAIL'} bindings: {len(mutations)} read(s)")
    return 0 if not failures else 2


def header(now: str = "") -> dict:
    try:
        build = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    checked = process_watchdog.content_age(ROOT, ["testing/agy_packet.py"])
    return {"header": {"source": "testing/agy_packet.py", "build": build or "no-git",
                       "generated_at": now or process_watchdog.utc_now(),
                       "content_checked_at": checked or now or process_watchdog.utc_now(),
                       "model": MODEL, "bindings": BINDINGS}}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ask agy for a drafted adversarial block, then check it.")
    parser.add_argument("--claim", help="the change's claim, one line")
    parser.add_argument("--changed", help="comma-separated changed paths")
    parser.add_argument("--diff-file", help="a diff on disk (or '-' for stdin)")
    parser.add_argument("--body-file", help="the intended PR body")
    parser.add_argument("--head", default="", help="the commit the packet describes")
    parser.add_argument("--packet", help="read a packet JSON instead of building one")
    parser.add_argument("--packet-out", help="write the packet here before the call")
    parser.add_argument("--out", help="write the drafted block here, as markdown")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", help="replay recorded cases from this fixture")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps(header(), indent=1, sort_keys=True))
        return 0

    if args.packet:
        try:
            packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"agy_packet: cannot read {args.packet}: {exc}", file=sys.stderr)
            return 1
    else:
        if not (args.claim or "").strip():
            print("agy_packet: --claim is required (or --packet)", file=sys.stderr)
            return 1
        diff = ""
        if args.diff_file:
            diff = (sys.stdin.read() if args.diff_file == "-"
                    else Path(args.diff_file).read_text(encoding="utf-8",
                                                        errors="replace"))
        body = (Path(args.body_file).read_text(encoding="utf-8")
                if args.body_file else "")
        packet = build_packet(claim=args.claim,
                              changed=[part.strip() for part in
                                       (args.changed or "").split(",") if part.strip()],
                              diff=diff, body=body, head=args.head)
    try:
        result = draft(packet, timeout=args.timeout, model=args.model,
                       packet_out=args.packet_out)
    except agy_verdict.AdjudicationRefused as exc:
        print(f"agy_packet: refused {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    except agy_verdict.AdjudicationUnavailable as exc:
        print(f"agy_packet: unavailable {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    document = {"header": header()["header"], **result}
    if args.out:
        Path(args.out).write_text(render_block(result["draft"]), encoding="utf-8")
    if args.json:
        print(json.dumps(document, indent=1, sort_keys=True))
    else:
        print(render_block(result["draft"]).rstrip())
        for row in result["findings"]:
            print(f"agy_packet: draft finding {row['code']}: {row['detail']}")
        print(f"agy_packet: packet {result['packet_id']}, "
              f"{result['calls']} call(s), {'draft ok' if result['ok'] else 'draft thin'}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
