#!/usr/bin/env python3
"""The ratchet: a change may add to the gate stack, never quietly weaken it.

`testing/gates_parity.py` proves the registry still matches the frozen CI
fixture — every original lane present, its command, cwd and env unchanged, and
no extra lane without a dated permit. It does not look at the fields that
decide how a lane RUNS rather than what it runs: `seal`, `slow`, the statuses
the executor accepts, the exemption sets, or whether a tool's self-test still
asserts as many things as it did yesterday. Those are the levers a loosening
uses, so this tool pins them and refuses a change that turns any of them down.

    python3 testing/gates_ratchet.py --check          # the gate
    python3 testing/gates_ratchet.py --record --why "…"  # move the baseline
    python3 testing/gates_ratchet.py --self-test      # planted loosening

Three verdicts, and only one of them blocks:

    tighten   a lane added, inputs grown, seal turned on, a status removed,
              a self-test asserting more than the baseline. Always allowed.
    neutral   a rename, a command rewritten without losing an assertion token
              or gaining a swallow. Allowed with a dated citation.
    loosen    a lane removed, seal on -> off (or seal declared -> undeclared),
              slow off -> on, an assertion token lost, a swallow (`|| true`,
              `; exit 0`, `set +e`) gained, inputs removed, a status added, an
              exemption or permit widened, a required or four-job stakeholder
              dropped, a self-test asserting fewer checks, or a self-test that
              stopped reporting a count at all. Refused unless the baseline
              carries a dated citation for that exact `key::field`.

A refusal names the key, the field, the pinned value and the live one, so the
reviewer reads one line instead of a 400-line diff.

Four rules keep the verdict honest (RATCHET-G01..G15, attack run
hermes-subagent/subagent-sa-0-400e24e5 @ 318d2cbd):

  * Tokens are read from a command's argument positions after shell comments
    are stripped — a `# --check` trailing comment mints no assertion, and
    `--check-bindings` is not `--check`.
  * A lane whose command cannot fail (`--help`, `python3 -c pass`) is a loosen
    whether or not its text mentions a token; a lane that runs a repository
    script (`.py` or `.sh`) or `pytest` asserts something.
  * The exit code is read before the printed count: a self-test that exits
    non-zero is a named refusal, and a `FAILED` line never yields a count. A
    count that vanishes is a finding ("the mode stopped reporting a count"),
    never a skip.
  * Every citation must begin with a date, `--record` refuses an undated
    reason, a count may only be lowered by a dated citation against that
    tool's own key, and `--check` boots with this tool's own self-test so a
    weakened classifier cannot vouch for the stack.

Exit 0 green, 1 red, 2 usage.
"""
import argparse
import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_BASELINE = HERE / "fixtures" / "gates-ratchet" / "baseline.json"
# Hidden flag: the self-test's verdict-path probe launches a child --check
# that must not boot into another self-test. An argv flag is chosen over an
# environment variable because an env leak would silently disable the boot
# gate; a stray flag on a command line is visible and reviewable.
PROBE_FLAG = "--_verdict-probe"

LANE_FIELDS = ("name", "cmd", "cwd", "env", "inputs", "seal", "slow")

# A construct that makes a failing command report success. Each entry is
# (printed name, pattern); the pattern tolerates the no-space spellings
# (`||true`, `;exit 0`) the spaced literals miss.
SWALLOWS = (
    ("|| true", r"\|\|\s*true\b"),
    ("|| exit 0", r"\|\|\s*exit\s+0\b"),
    ("|| :", r"\|\|\s*:(\s|$)"),
    ("; exit 0", r";\s*exit\s+0\b"),
    ("set +e", r"\bset\s+\+e\b"),
    ("|| /bin/true", r"\|\|\s*/bin/true\b"),
)
# A token that means the command asserts something rather than prints it.
ASSERT_TOKENS = ("--self-test", "--replay", "--check", "--verify", "--ratchet",
                 "--prove", "--assess", "--check-board", "--check-debt")
# Flags that make a command print help and exit 0: it cannot fail.
HELP_FLAGS = ("-h", "--help")

DATED = re.compile(r"^\d{4}-\d{2}-\d{2}")
STATUS_SEVERITY = 0  # informational; the diff decides

BINDINGS = {  # type: dict
    "reads": {
        "registry": {"kind": "source", "varies": True,
                     "why": "testing/gates.py is the lane list this ratchet pins"},
        "semantics": {"kind": "source", "varies": True,
                      "why": "the status set, exemption sets and permits are read from gates_parity"},
        "baseline": {"kind": "source", "varies": False,
                     "why": "the pinned past; a second baseline is another answer, not a second opinion"},
    },
    "writes": ["tighten", "neutral", "loosen", "refusal", "blocking", "citations"],
}


def check_bindings():
    problems = []
    for name, spec in BINDINGS["reads"].items():
        if not isinstance(spec, dict) or not spec.get("why"):
            problems.append(f"read {name} names no reason")
    for rel in ("testing/gates.py", "testing/gates_parity.py"):
        if not (ROOT / rel).is_file():
            problems.append(f"declared read missing on disk: {rel}")
    if not str(DEFAULT_BASELINE).endswith("baseline.json"):
        problems.append("the baseline path is not the pinned fixture")
    for p in problems:
        print(f"FAIL {p}")
    if not problems:
        print(f"PASS bindings: {len(BINDINGS['reads'])} declared read(s), "
              f"{len(BINDINGS['writes'])} write(s), all named")
    return 0 if not problems else 1


def header_document():
    try:
        build = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                               capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    checked = DEFAULT_BASELINE.stat().st_mtime if DEFAULT_BASELINE.is_file() else 0.0
    return {
        "source": "testing/gates_ratchet.py",
        "schema": "gates-ratchet/1",
        "build": build or "unknown",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "content_checked_at": (datetime.fromtimestamp(checked, timezone.utc)
                               .isoformat(timespec="seconds") if checked else "unknown"),
        "age_seconds": int(time.time() - checked) if checked else None,
        "bindings": BINDINGS,
        "writes": list(BINDINGS["writes"]),
    }


def load_modules():
    sys.path.insert(0, str(HERE))
    import gates
    import gates_parity
    return gates, gates_parity


def live_state():
    gates, parity = load_modules()
    lanes = {}
    for lane in gates.ALL:
        lanes[lane["id"]] = {f: lane.get(f) for f in LANE_FIELDS}
    semantics = {
        "lane_statuses": sorted(parity.LANE_STATUSES),
        "witness_lanes": sorted(parity.WITNESS_LANES),
        "additions": dict(parity.ADDITIONS),
        "renames": {k: list(v) for k, v in parity.RENAMES.items()},
        "required_jobs": sorted(parity.REQUIRED),
        "four_jobs": sorted(parity.FOUR_JOBS),
    }
    return lanes, semantics


def recorded(state):
    lanes, semantics = state
    return {
        "schema": "gates-ratchet/1",
        "lanes": lanes,
        "semantics": semantics,
        "citations": {},
        "self_tests": {},
    }


# ------------------------------------------------------------- command reading

def _code(cmd):
    """The command with shell comments removed, quotes tracked.

    A `#` that starts a word outside quotes begins a comment that runs to the
    end of the line; inside quotes it is literal. This is what keeps a
    trailing `# --check` from minting an assertion token (RATCHET-G01).
    """
    out = []
    for line in (cmd or "").split("\n"):
        res, quote, i = [], None, 0
        while i < len(line):
            c = line[i]
            if quote:
                res.append(c)
                if c == "\\" and quote == '"' and i + 1 < len(line):
                    res.append(line[i + 1])
                    i += 1
                elif c == quote:
                    quote = None
            elif c in "\"'":
                quote = c
                res.append(c)
            elif c == "\\" and i + 1 < len(line):
                res.append(line[i + 1])
                i += 1
            elif c == "#" and (i == 0 or line[i - 1] in " \t"):
                break
            else:
                res.append(c)
            i += 1
        out.append("".join(res))
    return "\n".join(out)


_WORD_SPLIT = re.compile(r"[\s|;&<>()]+")


def _words(cmd):
    """Argument-position words of the comment-free command, kept verbatim.

    Words are NOT quote-stripped: a quoted ``"--check"`` is text a program
    echoes, not a flag it acts on, so stripping quotes would let
    ``echo "--check"`` mint an assertion and pass as a tighten. Bare-word
    matching errs toward refusing instead. No lane in the pinned baseline
    quotes an assertion token, so a clean tree is unaffected.
    """
    return [w for w in _WORD_SPLIT.split(_code(cmd)) if w]


def _tokens(cmd):
    # RATCHET-G01: tokens are read from argument positions of the executable
    # text, never from comment text, and never as a substring of a longer
    # word (`--check-bindings` is not `--check`).
    found = set()
    for w in _words(cmd):
        for t in ASSERT_TOKENS:
            if w == t or w.startswith(t + "="):
                found.add(t)
    return found


def _swallows(cmd):
    code = _code(cmd)
    return [name for name, pat in SWALLOWS if re.search(pat, code)]


def _finding(severity, key, field, was, now, why=""):
    return {"severity": severity, "key": key, "field": field,
            "was": was, "now": now, "why": why}


SCRIPT_RE = re.compile(r"\b(?:python3?|bash|sh|7z)\s+(?:-\S+\s+)*([\w./-]+\.(?:py|sh))")
REPO_SCRIPT_RE = re.compile(r"(?:testing|wow-[^/]+)/[\w./-]+\.(?:py|sh)$")


def _asserting(lane):
    """Does this lane's command actually assert something, or just print?

    A lane is asserting when one of its lines carries an assertion token in
    argument position, invokes a repository script (`.py` or `.sh`), or runs
    `pytest`. Lines that carry `--help`/`-h` cannot fail and never count, and
    comment text is not argument text: `python3 -c pass  # --check` and
    `python3 testing/census.py --help` assert nothing (RATCHET-G14), while
    `bash testing/some.wrapper.sh` and `python3 -m pytest ...` do (RATCHET-G15).
    """
    for line in _code(lane.get("cmd") or "").split("\n"):
        if not line.strip():
            continue
        words = _words(line)
        if any(w in HELP_FLAGS for w in words):
            continue  # this line prints help and exits 0; it cannot assert
        if any(w == "pytest" for w in words):
            return True
        if any(w == t or w.startswith(t + "=") for w in words for t in ASSERT_TOKENS):
            return True
        if any(REPO_SCRIPT_RE.match(p) for p in SCRIPT_RE.findall(line)):
            return True
    return False


COUNT_RE = re.compile(r"(\d+)\s*/\s*(\d+)|(\d+)\s+(?:checks?|planted|defects?|probes|assertions?|cases?)",
                      re.I)
COUNT_TOOLS = ("gates_parity", "highway", "process_watchdog", "triage",
               "signed_set_check", "trustprobes", "determinism", "numbers_gate")


def _count_from_output(rc, text):
    """(count, refusal) from one self-test run.

    The exit code is read first (RATCHET-G03): a non-zero exit is a refusal and
    never a count. Among the surviving lines, a line announcing FAILED is never
    a count source — its numerator is the passing residue, not the assertion
    count. The count is the last remaining `N/M` or `N <noun>` figure.
    """
    if rc != 0:
        return None, f"exited {rc}"
    for line in reversed((text or "").splitlines()):
        if "FAILED" in line:
            continue
        m = COUNT_RE.search(line)
        if m:
            return int(m.group(1) or m.group(3)), None
    return None, None


def self_test_counts():
    """The number each tool's own self-test says it asserted, plus refusals.

    Returns (counts, refusals): counts maps tool -> int | None (None = the mode
    reported no count), refusals maps tool -> reason for a self-test that
    exited non-zero. A tool whose script is gone or whose run times out yields
    None, which diff_counts reads as a mode that stopped reporting (RATCHET-G02).
    """
    counts, refusals = {}, {}
    for tool in COUNT_TOOLS:
        script = HERE / f"{tool}.py"
        if not script.is_file():
            counts[tool] = None
            continue
        try:
            proc = subprocess.run([sys.executable, str(script), "--self-test"],
                                  cwd=ROOT, capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            counts[tool] = None
            continue
        except (OSError, subprocess.SubprocessError):
            counts[tool] = None
            continue
        count, refusal = _count_from_output(proc.returncode, proc.stdout + proc.stderr)
        counts[tool] = count
        if refusal:
            refusals[tool] = refusal
    return counts, refusals


# ------------------------------------------------------------------- the diff

def diff_lane(lid, base, live):
    out = []
    if base is None:
        # Report the command, not just the name: the finding must show what
        # was added, or the named-loosening promise is hollow evidence.
        if not _asserting(live):
            out.append(_finding("loosen", lid, "lane", None, live.get("cmd"),
                                "a lane whose command asserts nothing"))
        else:
            out.append(_finding("tighten", lid, "lane", None, live.get("cmd")))
        return out
    if live is None:
        out.append(_finding("loosen", lid, "lane", base.get("cmd"), None))
        return out

    if base.get("name") != live.get("name"):
        out.append(_finding("neutral", lid, "name", base.get("name"), live.get("name")))

    bcmd, lcmd = base.get("cmd") or "", live.get("cmd") or ""
    if bcmd != lcmd:
        lost = _tokens(bcmd) - _tokens(lcmd)
        swallows = [s for s in _swallows(lcmd) if s not in _swallows(bcmd)]
        if not _asserting(live):
            out.append(_finding("loosen", lid, "cmd", bcmd, lcmd,
                                "the command asserts nothing after the change"))
        elif lost or swallows:
            detail = []
            if lost:
                detail.append("lost " + ", ".join(sorted(lost)))
            if swallows:
                detail.append("gained " + ", ".join(swallows))
            out.append(_finding("loosen", lid, "cmd", bcmd, lcmd, "; ".join(detail)))
        else:
            extra = _tokens(lcmd) - _tokens(bcmd)
            if extra:
                out.append(_finding("tighten", lid, "cmd", bcmd, lcmd,
                                    "gained " + ", ".join(sorted(extra))))
            else:
                # A rewrite that neither loses nor gains an assertion token is
                # not provably stricter: `--self-test` -> `--self-test --only=1`
                # keeps the token set and narrows the work. Only a citation
                # makes that a decision rather than a quiet narrowing. A token
                # minted only inside a trailing comment does not count as
                # gained (RATCHET-G01), so the narrowing stays a loosen.
                out.append(_finding("loosen", lid, "cmd", bcmd, lcmd,
                                    "command rewritten without gaining an assertion"))

    # seal: True is the strict setting. An absent key reads as None, and a
    # sealed lane that stops declaring itself is no longer sealed (RATCHET-G11).
    bseal, lseal = base.get("seal"), live.get("seal")
    if bseal is True and lseal is not True:
        out.append(_finding("loosen", lid, "seal", True, lseal,
                            "" if lseal is False else
                            "the seal declaration was removed; an absent key is not a seal"))
    elif bseal is not True and lseal is True:
        out.append(_finding("tighten", lid, "seal", bseal, True))

    # slow: True lets the fast loop skip the lane, so on is the loose setting.
    bslow, lslow = base.get("slow"), live.get("slow")
    if bslow is not True and lslow is True:
        out.append(_finding("loosen", lid, "slow", bslow, True))
    elif bslow is True and not lslow:
        out.append(_finding("tighten", lid, "slow", True, lslow,
                            "" if lslow is False else
                            "the slow declaration was removed; the lane now runs in every mode"))

    b_inputs, l_inputs = set(base.get("inputs") or []), set(live.get("inputs") or [])
    if b_inputs - l_inputs:
        out.append(_finding("loosen", lid, "inputs", sorted(b_inputs - l_inputs), []))
    elif l_inputs - b_inputs:
        out.append(_finding("tighten", lid, "inputs", [], sorted(l_inputs - b_inputs)))

    if base.get("cwd") != live.get("cwd"):
        out.append(_finding("neutral", lid, "cwd", base.get("cwd"), live.get("cwd")))
    if base.get("env") != live.get("env"):
        gained = {k: v for k, v in (live.get("env") or {}).items()
                  if (base.get("env") or {}).get(k) != v}
        out.append(_finding("loosen" if gained else "tighten", lid, "env",
                            base.get("env"), live.get("env"),
                            "env gains a key" if gained else ""))
    return out


def diff_semantics(base, live):
    out = []
    bstat, lstat = set(base.get("lane_statuses") or []), set(live.get("lane_statuses") or [])
    if lstat - bstat:
        out.append(_finding("loosen", "semantics", "lane_statuses",
                            sorted(bstat), sorted(lstat),
                            "a status added: an executor may now accept a lane it used to refuse"))
    if bstat - lstat:
        out.append(_finding("tighten", "semantics", "lane_statuses", sorted(bstat - lstat), []))

    bwit, lwit = set(base.get("witness_lanes") or []), set(live.get("witness_lanes") or [])
    if lwit - bwit:
        out.append(_finding("loosen", "semantics", "witness_lanes", sorted(bwit), sorted(lwit),
                            "a lane exempted from its own CI step"))
    if bwit - lwit:
        out.append(_finding("tighten", "semantics", "witness_lanes", sorted(bwit - lwit), []))

    # RATCHET-G13: REQUIRED and FOUR_JOBS are pinned in the baseline; dropping
    # a member is a loosening and must be named like every other dropped stake.
    breq, lreq = set(base.get("required_jobs") or []), set(live.get("required_jobs") or [])
    if breq - lreq:
        out.append(_finding("loosen", "semantics", "required_jobs",
                            sorted(breq), sorted(lreq),
                            "a required job removed: the executor demands less of the build"))
    if lreq - breq:
        out.append(_finding("tighten", "semantics", "required_jobs", sorted(lreq - breq), []))

    bfou, lfou = set(base.get("four_jobs") or []), set(live.get("four_jobs") or [])
    if bfou - lfou:
        out.append(_finding("loosen", "semantics", "four_jobs",
                            sorted(bfou), sorted(lfou),
                            "a four-job stakeholder dropped"))
    if lfou - bfou:
        out.append(_finding("tighten", "semantics", "four_jobs", sorted(lfou - bfou), []))

    badd, ladd = base.get("additions") or {}, live.get("additions") or {}
    for key, why in ladd.items():
        if badd.get(key) == why:
            continue
        dated = bool(DATED.match(str(why or "")))
        out.append(_finding("neutral" if dated else "loosen", key, "addition",
                            badd.get(key), why,
                            "" if dated else "a registry permit without a dated citation"))
    for key in badd:
        if key not in ladd:
            out.append(_finding("tighten", key, "addition", badd.get(key), None))

    bren, lren = base.get("renames") or {}, live.get("renames") or {}
    for key, val in lren.items():
        if bren.get(key) != val:
            out.append(_finding("neutral", key, "rename", bren.get(key), val))
    return out


def diff_counts(base, live):
    """A self-test that asserts fewer things than it used to has lost a canary.

    RATCHET-G02: a count that becomes None is not a skip — the mode stopped
    reporting a count, which is a named loosening when the baseline pinned one.
    """
    out = []
    for tool in sorted(set(base) | set(live)):
        was, now = base.get(tool), live.get(tool)
        if was is None and now is None:
            continue
        if was is not None and now is None:
            out.append(_finding("loosen", tool, "self-test", was, None,
                                "the mode stopped reporting a count"))
            continue
        if was is None and now is not None:
            out.append(_finding("tighten", tool, "self-test", None, now,
                                "the mode began reporting a count"))
            continue
        if now < was:
            out.append(_finding("loosen", tool, "self-test", was, now,
                                "the self-test asserts fewer checks than the baseline"))
        elif now > was:
            out.append(_finding("tighten", tool, "self-test", was, now))
    return out


def _citation_key(f):
    # RATCHET-G08: a citation covers one exact key::field, so a dated permit
    # for a seal flip cannot vouch for a later slow flip on the same lane.
    return f"{f['key']}::{f['field']}"


def resolve(findings, citations):
    blocking = []
    for f in findings:
        if f["severity"] != "loosen":
            continue
        key = _citation_key(f)
        cit = citations.get(key)
        dated = bool(cit) and bool(DATED.match(str(cit)))
        f["citation"] = cit if dated else None
        if not dated:
            if cit:
                f["why"] = ((f["why"] + "; ") if f["why"] else "") + \
                    f"the citation {cit!r} carries no date, so it is not a citation"
            blocking.append(f)
    return blocking


def check(baseline, state, quiet=False, counts=None, refusals=None):
    lanes, semantics = state
    findings = []
    base_lanes = baseline.get("lanes") or {}
    for lid in sorted(set(base_lanes) | set(lanes)):
        findings += diff_lane(lid, base_lanes.get(lid), lanes.get(lid))
    findings += diff_semantics(baseline.get("semantics") or {}, semantics)
    if counts is not None:
        findings += diff_counts(baseline.get("self_tests") or {}, counts)

    # RATCHET-G03: a red self-test is a named refusal before any verdict. It
    # is not citable away — the stack is only as trustworthy as its tools.
    refusal_block = []
    for tool, reason in sorted((refusals or {}).items()):
        f = _finding("refusal", tool, "self-test", None, reason,
                     "a red self-test is not a green canary")
        refusal_block.append(f)
        if not quiet:
            print(f"REFUSED {tool} · self-test: {reason} — {f['why']}")

    blocking = resolve(findings, baseline.get("citations") or {})
    blocking = refusal_block + blocking
    if not quiet:
        for f in findings:
            tag = f["severity"].upper()
            note = f" [{f['citation']}]" if f.get("citation") else ""
            if f["why"]:
                note += f" — {f['why']}"
            print(f"{tag} {f['key']} · {f['field']}: {f['was']!r} -> {f['now']!r}{note}")
        counts_by = {s: sum(1 for f in findings if f["severity"] == s)
                     for s in ("tighten", "neutral", "loosen")}
        print(f"RATCHET: {'RED' if blocking else 'GREEN'} — "
              f"{counts_by['tighten']} tighten, {counts_by['neutral']} neutral, "
              f"{counts_by['loosen']} loosen, {len(blocking)} unpermitted"
              + (f", {len(refusal_block)} red self-test(s)" if refusal_block else ""))
    return blocking


def _why_refusal(why):
    """The record gate on --why: dated or nothing (RATCHET-G06).

    Returns the refusal text, or None when the reason is a usable dated
    citation. Checked before any probing or writing: an undated reason must
    not cost a self-test sweep, and must move nothing.
    """
    why_s = str(why or "").strip()
    if not why_s:
        return "--why is required; a baseline move is a dated citation"
    if not DATED.match(why_s):
        return ("--why must begin with a date (YYYY-MM-DD); a baseline move is a "
                "dated citation, and an undated reason moves nothing")
    return None


def record(baseline_path, why, counts=None, refusals=None):
    refusal = _why_refusal(why)
    if refusal:
        print(f"REFUSED record: {refusal}")
        return 2
    why_s = str(why).strip()
    # RATCHET-G03/G07: a red self-test blocks the record too.
    for tool, reason in sorted((refusals or {}).items()):
        print(f"REFUSED record: {tool} · self-test: {reason} — a red self-test "
              "cannot be baselined as a green canary")
        return 1

    lanes, semantics = live_state()
    document = recorded((lanes, semantics))
    previous = {}
    if baseline_path.is_file():
        try:
            previous = json.loads(baseline_path.read_text())
        except ValueError:
            previous = {}
    document["citations"] = dict(previous.get("citations") or {})
    # Carry forward a citation for everything THIS move loosens, keyed exactly
    # so a later, different loosening of the same lane is not covered (G08).
    # A first record cites nothing: there is no earlier state to have loosened.
    if previous.get("lanes") or previous.get("semantics"):
        old_lanes = previous.get("lanes") or {}
        findings = []
        for lid in sorted(set(old_lanes) | set(lanes)):
            findings += diff_lane(lid, old_lanes.get(lid), lanes.get(lid))
        findings += diff_semantics(previous.get("semantics") or {}, semantics)
        for f in findings:
            if f["severity"] == "loosen":
                document["citations"][_citation_key(f)] = why_s
    # RATCHET-G07: a count may only be lowered with a dated citation against
    # that tool's own key; the diff is computed here, never overwritten blind.
    prev_counts = previous.get("self_tests") or {}
    if counts is not None:
        lowered = []
        for tool in sorted(set(prev_counts) | set(counts)):
            was, now = prev_counts.get(tool), counts.get(tool)
            if was is None:
                continue
            if (now is None) or now < was:
                document["citations"][f"{tool}::self-test"] = why_s
                lowered.append(tool)
        document["self_tests"] = dict(counts)
        if lowered:
            print(f"record: count lowered for {', '.join(lowered)}; "
                  "each carries a dated citation against its own tool key")
    else:
        document["self_tests"] = dict(prev_counts)
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
    print(f"record: wrote {baseline_path} — {len(lanes)} lanes, "
          f"{len(document['citations'])} citation(s)")
    return 0


# ------------------------------------------------------------------ self-test

REPLAY_FIXTURE = HERE / "fixtures" / "gates-ratchet" / "cases.json"


def replay(path):
    """Replay recorded loosening cases against the classifier.

    The fixture carries its own `source`; every expectation is the severity the
    rules require, written by hand from the attack, never dumped from this tool.
    """
    try:
        document = json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        print(f"REPLAY FAIL: fixture unreadable: {exc}")
        return 1
    if not (document.get("source") or "").strip():
        print("REPLAY FAIL: the fixture names no source")
        return 1
    bad = 0
    cases = document.get("cases") or []
    for case in cases:
        kind = case.get("kind")
        if kind == "lane":
            got = diff_lane(case["id"], case.get("baseline"), case.get("live"))
        elif kind == "semantics":
            got = diff_semantics(case.get("baseline") or {}, case.get("live") or {})
        elif kind == "counts":
            got = diff_counts(case.get("baseline") or {}, case.get("live") or {})
        else:
            print(f"REPLAY FAIL {case.get('name')}: unknown kind {kind!r}")
            bad += 1
            continue
        sev = sorted({f["severity"] for f in got})
        if sev != sorted(set(case.get("expect") or [])):
            print(f"REPLAY FAIL {case.get('name')}: expected {case.get('expect')} got {sev}")
            bad += 1
    print(f"replay: {len(cases) - bad}/{len(cases)} case(s) match {Path(path).name}")
    return 0 if not bad else 1


def self_test():
    checks = []

    def check(name, condition, detail=""):
        checks.append((name, bool(condition), detail))

    base = {"lane-x": {"name": "X", "cmd": "python3 testing/x.py --self-test",
                       "cwd": ".", "env": {}, "inputs": ["testing/x.py"],
                       "seal": True, "slow": False}}
    live = json.loads(json.dumps(base))

    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("an unchanged lane yields no finding", not f, str(f))

    live["lane-x"]["seal"] = False
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("seal on -> off is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "seal" for x in f), str(f))

    # RATCHET-G11: deleting the seal key entirely is the same loosening.
    del live["lane-x"]["seal"]
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("G11: deleting the seal key is a loosen naming seal",
          any(x["severity"] == "loosen" and x["field"] == "seal"
              and "absent key" in x["why"] for x in f), str(f))

    live = json.loads(json.dumps(base))
    live["lane-x"]["cmd"] = "python3 testing/x.py --self-test || true"
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("a swallow is a loosen",
          any(x["severity"] == "loosen" and "gained" in x["why"] for x in f), str(f))

    live["lane-x"]["cmd"] = "python3 testing/x.py --self-test ||true"
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("G01: a no-space swallow is still gained",
          any(x["severity"] == "loosen" and "|| true" in x["why"] for x in f), str(f))

    live["lane-x"]["cmd"] = "python3 testing/x.py"
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("losing --self-test is a loosen",
          any(x["severity"] == "loosen" and "lost" in x["why"] for x in f), str(f))

    live = json.loads(json.dumps(base))
    live["lane-x"]["inputs"] = []
    f = diff_lane("lane-x", base["lane-x"], live["lane-x"])
    check("removing an input is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "inputs" for x in f), str(f))

    live = json.loads(json.dumps(base))
    f = diff_lane("lane-y", None, {"name": "Y", "cmd": "python3 testing/y.py --check"})
    check("a new lane is a tighten", f and f[0]["severity"] == "tighten", str(f))

    f = diff_lane("lane-x", base["lane-x"], None)
    check("a removed lane is a loosen",
          f and f[0]["severity"] == "loosen", str(f))

    sem_b = {"lane_statuses": ["pass", "cached"], "witness_lanes": [], "additions": {}, "renames": {}}
    sem_l = {"lane_statuses": ["pass", "cached", "skip"], "witness_lanes": [], "additions": {}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("a new accepted status is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "lane_statuses" for x in f), str(f))

    sem_l = {"lane_statuses": [], "witness_lanes": ["lane-x"], "additions": {}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("widening an exemption is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "witness_lanes" for x in f), str(f))

    sem_l = {"lane_statuses": [], "witness_lanes": [], "additions": {"lane-y": "because"}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("a permit without a date is a loosen",
          any(x["severity"] == "loosen" and x["field"] == "addition" for x in f), str(f))

    sem_l = {"lane_statuses": [], "witness_lanes": [], "additions": {"lane-y": "2026-12-12: cart t_1"}, "renames": {}}
    f = diff_semantics(sem_b, sem_l)
    check("a dated permit is neutral",
          all(x["severity"] == "neutral" for x in f if x["field"] == "addition"), str(f))

    # RATCHET-G13: the executor's required and four-job tables are diffed.
    sem_b = {"required_jobs": ["pipeline", "portability (static)"],
             "four_jobs": ["trust-root", "data-accuracy"]}
    sem_l = {"required_jobs": ["portability (static)"], "four_jobs": ["data-accuracy"]}
    f = diff_semantics(sem_b, sem_l)
    check("G13: dropping a required job is a loosen naming required_jobs",
          any(x["severity"] == "loosen" and x["field"] == "required_jobs" for x in f), str(f))
    check("G13: dropping a four-job stakeholder is a loosen naming four_jobs",
          any(x["severity"] == "loosen" and x["field"] == "four_jobs" for x in f), str(f))

    blocking = resolve([_finding("loosen", "lane-x", "seal", True, False)], {})
    check("an unpermitted loosen blocks", len(blocking) == 1, str(blocking))
    blocking = resolve([_finding("loosen", "lane-x", "seal", True, False)],
                       {"lane-x::seal": "2026-12-12: owner approved"})
    check("a dated, exactly-keyed citation does not block", not blocking, str(blocking))

    # RATCHET-G08: an undated citation is not a citation, and a citation for
    # one field never covers a different field of the same lane.
    blocking = resolve([_finding("loosen", "lane-x", "seal", True, False)],
                       {"lane-x::seal": "owner approved"})
    check("G08: an undated citation does not unblock",
          len(blocking) == 1 and "carries no date" in blocking[0]["why"], str(blocking))
    blocking = resolve([_finding("loosen", "lane-x", "slow", False, True)],
                       {"lane-x::seal": "2026-12-12: owner approved"})
    check("G08: a citation for one field does not cover another field",
          len(blocking) == 1, str(blocking))

    f = diff_lane("free-pass", None, {"name": "Free pass", "cmd": "python3 -c pass"})
    check("a new lane that asserts nothing is a loosen",
          f and f[0]["severity"] == "loosen" and "asserts nothing" in f[0]["why"], str(f))

    f = diff_lane("real", None, {"name": "Real", "cmd": "python3 testing/x.py --self-test"})
    check("a new lane with a real self-test is a tighten",
          f and f[0]["severity"] == "tighten", str(f))

    # RATCHET-G14: comment text and help pages never make a lane assert.
    check("G14: a trailing comment token mints no assertion",
          _tokens("python3 testing/x.py --self-test --only=1  # --check") == {"--self-test"},
          str(_tokens("python3 testing/x.py --self-test --only=1  # --check")))
    check("G14: --check-bindings is not --check",
          _tokens("python3 testing/x.py --check-bindings") == set(),
          str(_tokens("python3 testing/x.py --check-bindings")))
    check("G14: a comment token on a no-op lane does not make it assert",
          not _asserting({"cmd": "python3 -c pass  # --check"}), "")
    check("G14: a real script run with --help asserts nothing",
          not _asserting({"cmd": "python3 testing/census.py --help"}), "")

    # RATCHET-G15: repository scripts and pytest assert; only a command that
    # cannot fail is a loosen.
    f = diff_lane("sh-lane", None, {"name": "S", "cmd": "bash testing/notthott-repin.wrapper.sh"})
    check("G15: a new lane running a repo shell script is a tighten",
          f and f[0]["severity"] == "tighten", str(f))
    f = diff_lane("pt-lane", None, {"name": "P", "cmd": "python3 -m pytest testing/test_census.py"})
    check("G15: a new pytest lane is a tighten",
          f and f[0]["severity"] == "tighten", str(f))

    f = diff_lane("lane-x", base["lane-x"],
                  {"name": "X", "cmd": "python3 -c pass", "cwd": ".", "env": {},
                   "inputs": ["testing/x.py"], "seal": True, "slow": False})
    check("a command neutered to a no-op is a loosen",
          any(x["severity"] == "loosen" and "asserts nothing" in x["why"] for x in f), str(f))

    f = diff_lane("lane-x", base["lane-x"],
                  {"name": "X", "cmd": "python3 testing/x.py --self-test --only=1",
                   "cwd": ".", "env": {}, "inputs": ["testing/x.py"],
                   "seal": True, "slow": False})
    check("a narrowing rewrite that keeps the token set is a loosen",
          any(x["severity"] == "loosen" and "without gaining" in x["why"] for x in f), str(f))

    # RATCHET-G01: the narrowing that hides behind a comment-minted token is
    # still a loosen, not a tighten.
    f = diff_lane("lane-x", base["lane-x"],
                  {"name": "X", "cmd": "python3 testing/x.py --self-test --only=1  # --check",
                   "cwd": ".", "env": {}, "inputs": ["testing/x.py"],
                   "seal": True, "slow": False})
    check("G01: a narrowing with a comment-minted token is a loosen, not a tighten",
          any(x["severity"] == "loosen" for x in f) and not any(x["severity"] == "tighten" for x in f),
          str(f))

    # RATCHET-G03: the exit code is read first; FAILED lines never count.
    check("G03: a non-zero self-test exit is a refusal, not a count",
          _count_from_output(3, "FAILED — 1 of 46 checks\n") == (None, "exited 3"), "")
    check("G03: a FAILED line on a zero exit never yields a count",
          _count_from_output(0, "FAILED — 45/46 checks passed\n") == (None, None), "")
    check("G03: a green self-test still yields its count",
          _count_from_output(0, "triage: self-test PASS — 45 checks, 7 fixture case(s)\n") == (45, None), "")

    # RATCHET-G02: a vanished count is a finding, never a skip.
    f = diff_counts({"triage": 45}, {"triage": None})
    check("G02: a pinned count becoming None is a loosen naming the stoppage",
          f and f[0]["severity"] == "loosen" and "stopped reporting" in f[0]["why"], str(f))
    f = diff_counts({"triage": None}, {"triage": 45})
    check("G02: a count that appears is a tighten",
          f and f[0]["severity"] == "tighten", str(f))
    f = diff_counts({"triage": None}, {"triage": None})
    check("G02: two absent counts yield nothing", not f, str(f))

    f = diff_counts({"triage": 45}, {"triage": 44})
    check("a self-test that asserts one fewer check is a loosen",
          f and f[0]["severity"] == "loosen", str(f))
    f = diff_counts({"triage": 45}, {"triage": 46})
    check("a self-test that asserts more is a tighten",
          f and f[0]["severity"] == "tighten", str(f))
    f = diff_counts({"triage": 45}, {"triage": 45})
    check("an unchanged count yields nothing", not f, str(f))

    # RATCHET-G06/G07: record refuses an undated reason, and a lowered count
    # is carried by a dated citation against the tool's own key. The probes
    # run for real; their prints are buffered so only failures surface.
    with tempfile.TemporaryDirectory() as td:
        rp = Path(td) / "baseline.json"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = record(rp, "owner approved, no date")
        check("G06: record refuses an undated --why",
              rc == 2 and not rp.exists(), f"rc={rc} exists={rp.exists()} out={buf.getvalue()!r}")
        rp.write_text(json.dumps({"schema": "gates-ratchet/1", "lanes": {},
                                  "semantics": {}, "citations": {},
                                  "self_tests": {"triage": 45}}))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = record(rp, "2026-12-11: attack closure, count drop acknowledged",
                        counts={"triage": 44})
        doc = json.loads(rp.read_text()) if rp.exists() else {}
        check("G07: a lowered count is cited against the tool's own key",
              rc == 0 and doc.get("citations", {}).get("triage::self-test", "").startswith("2026-12-11"),
              f"rc={rc} citations={doc.get('citations')} out={buf.getvalue()!r}")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = record(rp, "2026-12-11: dated", refusals={"triage": "exited 1"})
        check("G03/G07: record refuses while a self-test is red",
              rc == 1 and "REFUSED record" in buf.getvalue(), f"rc={rc} out={buf.getvalue()!r}")

    # RATCHET-G10: the verdict path is pinned. A planted loosen in a temporary
    # baseline must make a child --check exit 1; a verdict path forced green
    # (`blocking = []`) fails this check, so the boot self-test goes red and
    # --check refuses to run at all.
    try:
        planted_base: dict = json.loads(DEFAULT_BASELINE.read_text())
        if not isinstance(planted_base.get("lanes"), dict):
            planted_base["lanes"] = {}
    except (OSError, ValueError):
        planted_base = {"schema": "gates-ratchet/1", "lanes": {}, "semantics": {},
                        "citations": {}, "self_tests": {}}
    planted_base.setdefault("citations", {})
    planted_base["lanes"]["planted-loosen-g10"] = {
        "name": "Planted", "cmd": "python3 testing/x.py --self-test", "cwd": ".",
        "env": {}, "inputs": [], "seal": True, "slow": False}
    with tempfile.TemporaryDirectory() as td:
        pb = Path(td) / "baseline.json"
        pb.write_text(json.dumps(planted_base))
        try:
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--check",
                 "--baseline", str(pb), PROBE_FLAG],
                cwd=ROOT, capture_output=True, text=True, timeout=300)
            ok = proc.returncode == 1 and "LOOSEN planted-loosen-g10" in proc.stdout
            detail = f"rc={proc.returncode} out={proc.stdout[-300:]!r}"
        except (OSError, subprocess.SubprocessError) as exc:
            ok, detail = False, str(exc)
        check("G10: a child --check exits 1 on a planted loosen (verdict path pinned)",
              ok, detail)

    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        if not ok:
            print(f"FAIL {name}: {detail}")
    print(f"gates_ratchet: self-test {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--why", default="")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", type=Path)
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true")
    ap.add_argument("--counts", action="store_true",
                    help="also ratchet the assertion count each self-test prints")
    ap.add_argument("--json", action="store_true")
    ap.add_argument(PROBE_FLAG, action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.replay:
        return replay(a.replay)
    if a.check_bindings:
        return check_bindings()
    if a.header:
        print(json.dumps(header_document(), indent=2, sort_keys=True))
        return 0
    if a.record:
        refusal = _why_refusal(a.why)
        if refusal:
            print(f"REFUSED record: {refusal}")
            return 2
        counts = refusals = None
        if a.counts:
            counts, refusals = self_test_counts()
        return record(a.baseline, a.why, counts=counts, refusals=refusals)

    if not a.baseline.is_file():
        print(f"REFUSED: no baseline at {a.baseline}; record one first (--record --why …)")
        return 1
    try:
        baseline = json.loads(a.baseline.read_text())
    except ValueError as exc:
        print(f"REFUSED: baseline unparsable: {exc}")
        return 1

    # RATCHET-G10: --check boots with this tool's own self-test. A classifier
    # weakened enough to vouch for a loosening is red here, and refuses. The
    # child launched by the self-test's verdict-path check carries PROBE_FLAG
    # so the boot does not recurse.
    if a.check and not getattr(a, "_verdict_probe", False):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            st_rc = self_test()
        if st_rc != 0:
            sys.stdout.write(buf.getvalue())
            print(f"REFUSED --check: the ratchet's own self-test is red "
                  f"(exit {st_rc}); a weakened classifier cannot vouch for the stack")
            return 1

    counts = refusals = None
    if a.counts:
        counts, refusals = self_test_counts()
    try:
        state = live_state()
    except Exception as exc:  # a registry that cannot be read is not a green
        print(f"REFUSED: registry unreadable: {type(exc).__name__}: {exc}")
        return 1
    blocking = check(baseline, state, quiet=a.json, counts=counts, refusals=refusals)
    if a.json:
        print(json.dumps([{"key": f["key"], "field": f["field"],
                           "was": f["was"], "now": f["now"], "why": f["why"]}
                          for f in blocking], indent=2, default=str))
    return 0 if not blocking else 1


if __name__ == "__main__":
    sys.exit(main())
