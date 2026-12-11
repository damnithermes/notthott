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

Exit 0 when every trailer address is ours, 1 when one is not, 2 when git cannot
answer. `--message-file` is the commit-msg hook's shape; the hook is installed by
`ops/hooks/commit-msg` when `core.hooksPath` points at `ops/hooks`.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Addresses that resolve to an account we control. Everything else is refused.
ALLOWED = {
    "351139622+damnithermes@users.noreply.github.com",  # the agent account
    "hermes@weedlun.me",                                 # the owner
}

TRAILER = re.compile(r"^\s*co-authored-by:\s*(?P<name>[^<]*)<(?P<email>[^>]+)>\s*$", re.I | re.M)


def bad_trailers(message):
    """Every trailer in one message whose address is not ours, as (name, email)."""
    return [(m.group("name").strip(), m.group("email").strip().lower())
            for m in TRAILER.finditer(message)
            if m.group("email").strip().lower() not in ALLOWED]


def report(items, where):
    for name, email in items:
        print(f"refused: Co-authored-by {name or '(no name)'} <{email}> in {where}")
        print("         not an address we control; GitHub will credit that account as a co-author")
    return 1 if items else 0


def scan_range(rev_range):
    try:
        shas = subprocess.run(["git", "log", "--format=%H", rev_range], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.split()
    except subprocess.CalledProcessError:
        return None
    bad = 0
    for sha in shas:
        msg = subprocess.run(["git", "log", "-1", "--format=%B", sha], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout
        bad |= report(bad_trailers(msg), sha[:9])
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


def main():
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--range", default="HEAD~30..HEAD", help="a git range to scan")
    p.add_argument("--message-file", help="check one message file instead of history")
    p.add_argument("--self-test", action="store_true")
    a = p.parse_args()

    if a.self_test:
        return self_test()
    if a.message_file:
        return report(bad_trailers(Path(a.message_file).read_text(encoding="utf-8")), a.message_file)
    result = scan_range(a.range)
    if result is None:
        print(f"git cannot answer for {a.range}", file=sys.stderr)
        return 2
    return result


if __name__ == "__main__":
    raise SystemExit(main())
