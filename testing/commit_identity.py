#!/usr/bin/env python3
"""Refuse a commit trailer that credits an address we do not own.

GitHub resolves `Co-authored-by:` by email, not by name: any address verified on
some account makes that account a co-author of the commit. A trailer naming
`hermes@nousresearch.com` put an unrelated account (Rafa-Ross) on 17 commits in
this repository, because that address is verified on that account and not on any
of ours.

So the rule is an allowlist of addresses, checked on the message rather than on
who typed it:

    python3 testing/commit_identity.py                 # the last 30 commits
    python3 testing/commit_identity.py --range A..B
    python3 testing/commit_identity.py --message-file .git/COMMIT_EDITMSG
    python3 testing/commit_identity.py --self-test     # plants a bad trailer
    python3 testing/commit_identity.py --replay testing/fixtures/commit-identity/expected.json
    python3 testing/commit_identity.py --check-bindings
    python3 testing/commit_identity.py --header

Exit 0 when every trailer address is ours, 1 when one is not, 2 when git cannot
answer or an expectation cannot be read. `--message-file` is the commit-msg
hook's shape; the hook is installed by `ops/hooks/commit-msg` when
`core.hooksPath` points at `ops/hooks`.

Bindings: reads the message text (input: varies true — a different trailer must
move the verdict) and `ALLOWED` (source: the single copy of the rule, varies
false — flipping it flips the verdict). Writes nothing. Every row carries
`name`, `email` and `allowed`; the refused rows are the ones with `allowed`
false.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = "testing/fixtures/commit-identity/expected.json"

# Addresses that resolve to an account we control. Everything else is refused.
ALLOWED = {
    "351139622+damnithermes@users.noreply.github.com",  # the agent account
    "hermes@weedlun.me",                                 # the owner
}

TRAILER = re.compile(r"^\s*co-authored-by:\s*(?P<name>[^<]*)<(?P<email>[^>]+)>\s*$", re.I | re.M)

# The declared write set: one row per trailer, and nothing else. A row that
# grows a field must grow it here first.
ROW_FIELDS = ("name", "email", "allowed")
BINDINGS = {
    "reads": (
        {"path": "the commit message text", "kind": "input", "varies": True,
         "note": "a different trailer must move the verdict"},
        {"path": "ALLOWED", "kind": "source", "varies": False,
         "note": "the single copy of the allowlist; flipping it flips the verdict"},
    ),
    "writes": ROW_FIELDS,
}

# The day the self-test cases and the replay fixture's rows were last checked
# against CONTRIBUTING.md by hand.
CONTENT_CHECKED_AT = "2026-12-11T00:00:00+00:00"


def rows(message):
    """One row per `Co-authored-by:` trailer: name, email, allowed.

    The decision is made here and only here, so the range scan, the hook, the
    replay and the self-test cannot disagree about what the rule is.
    """
    out = []
    for match in TRAILER.finditer(message or ""):
        email = match.group("email").strip().lower()
        out.append({"name": match.group("name").strip(), "email": email,
                    "allowed": email in ALLOWED})
    return out


def bad_trailers(message):
    """Every trailer in one message whose address is not ours, as a row."""
    return [row for row in rows(message) if not row["allowed"]]


def report(items, where):
    for row in items:
        print(f"refused: Co-authored-by {row['name'] or '(no name)'} "
              f"<{row['email']}> in {where}")
        print("         not an address we control; GitHub will credit that "
              "account as a co-author")
    return 1 if items else 0


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout


def scan_range(rev_range):
    try:
        shas = git("log", "--format=%H", rev_range).split()
    except (subprocess.CalledProcessError, OSError):
        return None
    bad = 0
    for sha in shas:
        bad |= report(bad_trailers(git("log", "-1", "--format=%B", sha)), sha[:9])
    return bad


def self_test():
    good = "fix: x\n\nCo-authored-by: Farnsworth <351139622+damnithermes@users.noreply.github.com>\n"
    bad = "fix: x\n\nCo-authored-by: Hermes Conrad <hermes@nousresearch.com>\n"
    cases = [(good, 0, "an allowed trailer"), (bad, 1, "an address we do not own"),
             ("fix: no trailer at all", 0, "no trailer")]
    failures = 0
    for message, want, label in cases:
        got = 1 if bad_trailers(message) else 0
        ok = got == want
        print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {got}, wanted {want}")
        failures += 0 if ok else 1
    print(f"self-test: {len(cases) - failures}/{len(cases)} cases")
    return 1 if failures else 0


def shape_problems(rowset, where):
    """A row that drops a declared field is a refusal, not a formatting detail."""
    return [f"{where}: a row carries {tuple(row)}, the declared write set is "
            f"{ROW_FIELDS}" for row in rowset if tuple(row) != ROW_FIELDS]


def check_bindings():
    """Both declared reads must reach the answer, proved by moving each one."""
    global ALLOWED
    problems = []
    probe = "351139622+damnithermes@users.noreply.github.com"
    foreign = "hermes@nousresearch.com"
    allowed_message = f"fix: x\n\nCo-authored-by: A <{probe}>\n"
    foreign_message = f"fix: x\n\nCo-authored-by: A <{foreign}>\n"

    if bad_trailers(allowed_message) == bad_trailers(foreign_message):
        problems.append("the message does not reach the verdict: an allowed "
                        "address and a foreign one answered the same")
    else:
        print(f"PASS - bindings: the message moves the verdict "
              f"({len(bad_trailers(allowed_message))} refusal(s) for an allowed "
              f"address, {len(bad_trailers(foreign_message))} for a foreign one)")

    saved = set(ALLOWED)
    try:
        ALLOWED = saved | {foreign}
        if bad_trailers(foreign_message):
            problems.append("ALLOWED does not reach the verdict: adding the "
                            "foreign address to the allowlist left it refused")
        else:
            print("PASS - bindings: ALLOWED is the decision — adding the "
                  "address to the allowlist flips the verdict to allowed")
    finally:
        ALLOWED = saved

    problems += shape_problems(rows(foreign_message), "the probe message")
    if problems:
        for problem in problems:
            print(f"FAIL - {problem}")
        return 1
    print("PASS - 2/2 declared reads proven to reach the answer, and rows carry "
          "exactly the declared write set")
    return 0


def replay(path):
    """Compare the verdict against a hand-written expectation, never a dump."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"replay: cannot read {path}: {error}", file=sys.stderr)
        return 2
    if not str(document.get("source") or "").strip():
        print(f"replay: {path} names no source; an expectation says where its "
              f"rows came from", file=sys.stderr)
        return 2
    cases = document.get("cases") or []
    if not cases:
        print(f"replay: {path} holds no cases", file=sys.stderr)
        return 2
    problems = 0
    for case in cases:
        label = case.get("name") or "(unnamed)"
        want = [tuple(item) for item in case.get("expect") or []]
        got = [(row["name"], row["email"]) for row in bad_trailers(case.get("message") or "")]
        if got == want:
            print(f"ok   {label}: {len(got)} refusal(s), as expected")
        else:
            print(f"FAIL {label}: expected {want}, got {got}")
            problems += 1
    print(f"replay: {len(cases) - problems}/{len(cases)} cases agree with {path}")
    return 1 if problems else 0


def header():
    """Provenance: the rule, the bytes that carry it, and when it was last read."""
    try:
        build = git("rev-parse", "--short", "HEAD").strip()
    except (subprocess.CalledProcessError, OSError):
        build = "no-git"
    print(json.dumps({"header": {
        "source": "commit messages (git log --format=%B)",
        "build": f"testing/commit_identity.py at {build}",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "content_checked_at": CONTENT_CHECKED_AT,
        "allowlist": sorted(ALLOWED),
        "bindings": {read["path"]: read["varies"] for read in BINDINGS["reads"]},
        "writes": list(BINDINGS["writes"]),
    }}))
    return 0


def main():
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--range", default="HEAD~30..HEAD", help="a git range to scan")
    p.add_argument("--message-file", help="check one message file instead of history")
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--replay", metavar="FILE",
                   help="compare the verdict against a frozen expectation")
    p.add_argument("--check-bindings", action="store_true",
                   help="prove both declared reads reach the verdict")
    p.add_argument("--header", action="store_true", help="print the header as JSON")
    a = p.parse_args()

    if a.self_test:
        return self_test()
    if a.replay:
        return replay(a.replay)
    if a.check_bindings:
        return check_bindings()
    if a.header:
        return header()
    if a.message_file:
        return report(bad_trailers(Path(a.message_file).read_text(encoding="utf-8")),
                      a.message_file)
    result = scan_range(a.range)
    if result is None:
        print(f"git cannot answer for {a.range}", file=sys.stderr)
        return 2
    return result


if __name__ == "__main__":
    raise SystemExit(main())
