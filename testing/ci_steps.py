#!/usr/bin/env python3
"""Read the CI pipeline's steps without a YAML dependency, with run ranges, so
the registry and the parity checker see exactly what the workflow says."""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "ci-steps-before.json")
CI = os.path.join(HERE, "..", ".github", "workflows", "ci.yml")


def parse_pipeline(path=CI):
    lines = open(path).read().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("  pipeline:"))
    end = next(i for i, l in enumerate(lines) if l.startswith("  portability:"))
    block = lines[start:end]
    idx = [i for i, l in enumerate(block) if re.match(r"^      - name: ", l)]
    steps = []
    for n, i in enumerate(idx):
        j = idx[n + 1] if n + 1 < len(idx) else len(block)
        seg = block[i:j]
        name = re.match(r"^      - name: (.*)", seg[0]).group(1).strip().strip('"')
        run = None; env = {}; cwd = None; run_start = run_end = None; k = 1
        while k < len(seg):
            l = seg[k]
            if re.match(r"^        env:\s*$", l):
                k += 1
                while k < len(seg) and re.match(r"^          [A-Za-z_]+:", seg[k]):
                    m = re.match(r"^          ([A-Za-z_]+):\s*(.*)$", seg[k])
                    env[m.group(1)] = m.group(2).strip(); k += 1
                continue
            if re.match(r"^        working-directory:\s*", l):
                cwd = re.match(r"^        working-directory:\s*(.*)$", l).group(1).strip().strip('"'); k += 1; continue
            if re.match(r"^        run: \|$", l):
                run_start = i + k; k += 1; rl = []
                while k < len(seg) and (seg[k].startswith("          ") or seg[k].strip() == ""):
                    rl.append(seg[k][10:] if seg[k].startswith("          ") else ""); k += 1
                run = "\n".join(rl).strip("\n"); run_end = i + k
                continue
            m = re.match(r"^        run:\s*(.+)$", l)
            if m:
                run = m.group(1).strip()
                # Strip one matching outer quote pair only: a command may use
                # quotes inside it (`--receipt "$RUNNER_TEMP/x.json"`), and
                # stripping every quote at the edges truncates it.
                if len(run) >= 2 and run[0] == run[-1] and run[0] in ("'", '"'):
                    run = run[1:-1]
                run_start = run_end = i + k; k += 1; continue
            k += 1
        steps.append({"name": name, "run": run, "env": env, "cwd": cwd,
                      "run_start": start + run_start if run_start is not None else None,
                      "run_end": start + run_end if run_end is not None else None})
    return steps


def old_steps():
    return json.load(open(FIXTURE))


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:64]


def unique_ids(steps):
    ids, out = {}, []
    for s in steps:
        base = slug(s["name"]); i = base; n = 2
        while i in ids:
            i = f"{base}-{n}"; n += 1
        ids[i] = s["name"]; out.append(i)
    return out
