#!/usr/bin/env python3
"""Attack harness for testing/gates_ratchet.py. Every attack runs on a scratch copy
of the worktree (never the worktree itself). Verdicts are read from the tool's own
output; nothing here decides what is true."""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

BASE = Path("/home/ian/notthott/.worktrees/subagent-sa-0-400e24e5")
SCR = Path("/home/ian/.hermes/cache/scratch/ratchet-attacks")
PY = sys.executable
RESULTS = []


def fresh(name):
    dst = SCR / name
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True)
    subprocess.run(f"tar --exclude=.git -C {BASE} -cf - . | tar -C {dst} -xf -",
                   shell=True, check=True)
    return dst


def sub(dst, rel, old, new, n=1):
    p = dst / rel
    s = p.read_text()
    c = s.count(old)
    assert c == n, f"{rel}: expected {n} occurrence(s), found {c}: {old[:60]!r}"
    p.write_text(s.replace(old, new))


def block_edit(text, lid, pattern, repl):
    idx = text.index(f"'id': '{lid}'")
    end = text.index("\n    },", idx)
    block = text[idx:end]
    new, n = re.subn(pattern, repl, block, count=1)
    assert n == 1, f"no match in block {lid}: {pattern}"
    return text[:idx] + new + text[end:]


def gates_edit(dst, fn):
    p = dst / "testing/gates.py"
    p.write_text(fn(p.read_text()))


def cut_block(text, lid):
    idx = text.index(f"'id': '{lid}'")
    start = text.rfind("\n    {", 0, idx)
    end = text.index("\n    },", idx) + len("\n    },")
    return text[:start] + text[end:]


def run(dst, *args, timeout=900):
    p = subprocess.run([PY, "testing/gates_ratchet.py", *args], cwd=dst,
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr


def verdict(rc, text):
    lines = [l.rstrip() for l in text.strip().splitlines()]
    rv = [l for l in lines if l.startswith("RATCHET:")]
    rf = [l for l in lines if l.startswith("REFUSED")]
    fi = [l for l in lines if re.match(r"(TIGHTEN|NEUTRAL|LOOSEN) ", l)]
    head = rv[0] if rv else (rf[0] if rf else "NO VERDICT; last: " + (lines[-1] if lines else "<empty>"))
    fnd = " || ".join(fi)[:400]
    return f"rc={rc} | {head} | findings: {fnd or '-'}"


def report(aid, cmd, desc, got, expect, gap_note=""):
    line = f"[{aid}] {cmd}\n    attack: {desc}\n    observed: {got}\n    expected: {expect}  {gap_note}"
    print(line, flush=True)
    RESULTS.append({"id": aid, "cmd": cmd, "desc": desc, "observed": got, "expected": expect, "note": gap_note})


def sweep_ids():
    sys.path.insert(0, str(BASE / "testing"))
    import gates  # noqa
    seal_true = [l["id"] for l in gates.ALL if l["seal"] is True]
    slow_false_census = "census-one-issue-per-class-two-run-close-capped-cards"
    env_lane = [l["id"] for l in gates.ALL if l["env"]][0]
    return seal_true[0], slow_false_census, env_lane


CENSUS_CMD = "'cmd': 'python testing/census.py --self-test',"
CENSUS_ID = "census-one-issue-per-class-two-run-close-capped-cards"
ONLY = set(sys.argv[1:])


def want(aid):
    return not ONLY or aid in ONLY
