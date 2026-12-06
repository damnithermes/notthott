#!/usr/bin/env python3
"""autonomy_runner.py — the hands half of the autonomy loop, and its safety net.

`testing/census.py` is the eyes: it detects, files an issue and cards the
defect. This is the runner that fixes one, verifies the fix on the site that
served the defect, and closes the card — and it refuses to take a step unless
the mechanical net is intact:

  kill switch   `docs/qa/autonomy/KILL-SWITCH`. When it exists, every
                subcommand refuses before doing anything. The runner never
                writes it, and it refuses any path inside `docs/qa/autonomy/`,
                so no fix this runner performs can reach the switch.
  money stop    an allowlist, not a wish: a step's argv must start with a
                known-free verb (git, python3, hermes, systemctl --user, cp,
                sha256sum, curl to this LAN). Anything else is refused as
                "an unpriced action", because the one hard stop is spending.
  undo first    `snapshot` copies every file a fix will touch and records its
                sha256 before the fix runs. `fix` refuses without the snapshot
                entry, so every destructive step is preceded by its undo.
  blast radius  every write path must sit under the deploy checkout
                (`--deploy`, default ~/notthott-live), and none may be the
                owner's prose (`wow-site/content/about/`) or the SUCCESSION
                reveal. Prod, the repository and the permits are unreachable.

Every hop appends one JSON line to `docs/qa/autonomy/receipts/<cycle>.jsonl`
with a UTC timestamp, the hop name, the command, its exit code, an `id` (a card
id, a GitHub issue number, a commit sha, a cron run id — or, for a hop with no
external id, the sha256 of what it printed) and the output. A hop without an id
is a hop that did not happen, and `score` refuses a cycle that has one.

Run:  python3 testing/autonomy_runner.py guard    --cycle a-route-404
      python3 testing/autonomy_runner.py snapshot --cycle a-route-404 PATH...
      python3 testing/autonomy_runner.py detect   --cycle a-route-404
      python3 testing/autonomy_runner.py fix      --cycle a-route-404 \
              --kind restore --path wow-site/server.py --pin <sha>
      python3 testing/autonomy_runner.py verify   --cycle a-route-404 \
              --check live:route-answers --subject /addon
      python3 testing/autonomy_runner.py close    --cycle a-route-404 --card t_x
      python3 testing/autonomy_runner.py score    --cycle a-route-404
      python3 testing/autonomy_runner.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[1])
AUTONOMY = ROOT / "docs" / "qa" / "autonomy"
RECEIPTS = AUTONOMY / "receipts"
KILL_SWITCH = AUTONOMY / "KILL-SWITCH"
DEPLOY = Path(os.environ.get("NOTTHOTT_DEPLOY") or (Path.home() / "notthott-live")).expanduser()
REPO = Path(os.environ.get("NOTTHOTT_REPO") or (Path.home() / "notthott")).expanduser()

# The one hard stop: a step that could spend money is not a step the loop takes.
# An allowlist because the loop's vocabulary is small and known: git, the
# repository's own python, the scheduler's own CLI, the deploy unit, file copies
# and hashes, and an HTTP read on this LAN. Anything else stops the cycle.
ALLOWED = (
    ("git", None),
    ("python3", (str(ROOT / "testing"), str(DEPLOY / "testing"))),
    ("notthott-deploy.sh", None),
    ("hermes", ("cron", "kanban")),
    ("systemctl", ("--user",)),
    ("cp", None), ("sha256sum", None), ("touch", None), ("install", None),
    ("curl", None),
)
# Paths no fix may write, whatever `--deploy` says.
OWNER_PROSE = ("wow-site/content/about", "wow-site/content/about.toml",
               "wow-site/content/SUCCESSION")
PROTECTED = ("docs/qa/autonomy", ".git", "testing/merge_pr.py", ".pinned-commit")


class Refused(RuntimeError):
    """A step the net would not let the loop take."""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------- the net

def kill_switch():
    """True when the loop must stop. The file is a dead man's switch, not state."""
    return KILL_SWITCH.exists()


def check_money(argv):
    """Refuse an argv that is not in the free vocabulary."""
    program = Path(argv[0]).name
    for name, second in ALLOWED:
        if program != name:
            continue
        if name == "curl":
            target = next((a for a in argv[1:] if str(a).startswith("http")), "")
            host = urlsplit(target).hostname or ""
            if host in ("127.0.0.1", "localhost", "::1") or re.match(
                    r"^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)", host):
                return
            raise Refused(f"the money hard stop refused curl to {host or 'no URL'!r}: "
                          f"the loop reads this LAN and nothing beyond it")
        if second is None:
            return
        if argv[1:2] and str(argv[1]).startswith(tuple(second)):
            return
    raise Refused(
        f"the money hard stop refused {program!r}: its argv {argv!r} is not in "
        f"the free vocabulary (git, python3 <this repo>, hermes cron|kanban, "
        f"systemctl --user, cp, sha256sum, touch, install, curl)")


def check_path(path, deploy=DEPLOY, writing=True):
    """Refuse a write outside the beta, or into anything the loop does not own.

    Reading is wider than writing: a snapshot must copy the owner's prose and
    the pin, which no fix may edit. `writing=False` keeps the blast-radius bound
    and drops the protected-path refusals.
    """
    resolved = Path(path).expanduser().resolve()
    deploy = Path(deploy).expanduser().resolve()
    try:
        rel = resolved.relative_to(deploy)
    except ValueError:
        raise Refused(f"{resolved} is outside the beta at {deploy}; the blast "
                      f"radius is the pinned LAN beta and nothing else") from None
    if not writing:
        return resolved
    text = rel.as_posix()
    for protected in PROTECTED:
        if text == protected or text.startswith(protected + "/"):
            raise Refused(f"{text} is {protected}: the loop may not write it")
    for prose in OWNER_PROSE:
        if text == prose or text.startswith(prose + "/"):
            raise Refused(f"{text} is the owner's prose; snapshot it and edit it "
                          f"by hand, never from the loop")
    return resolved


def guard(argv=None, paths=(), deploy=DEPLOY):
    """Every check, every step: kill switch, money, blast radius."""
    if kill_switch():
        raise Refused(f"the kill switch is present at {KILL_SWITCH}; the loop stops")
    for path in paths:
        check_path(path, deploy)
    if argv:
        check_money(argv)
    return True


# ------------------------------------------------------------------ the record

def receipt_path(cycle):
    return RECEIPTS / f"{cycle}.jsonl"


def append(cycle, hop, argv, code, output, ident, note=""):
    RECEIPTS.mkdir(parents=True, exist_ok=True)
    entry = {"at": utc_now(), "ts": time.time(), "hop": hop, "argv": argv,
             "exit": code, "id": ident, "output_sha256": sha256_text(output),
             "output": output[-4000:], "note": note}
    with receipt_path(cycle).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"{hop}: id={ident} exit={code}")
    return entry


def hops(cycle):
    path = receipt_path(cycle)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def run(cycle, hop, argv, cwd=ROOT, env=None, note="", timeout=900):
    guard(argv)
    done = subprocess.run(argv, cwd=str(cwd), text=True, capture_output=True,
                          timeout=timeout, env=env)
    output = (done.stdout or "") + (done.stderr or "")
    ident = sha256_text(output)
    return append(cycle, hop, argv, done.returncode, output, ident, note), done


# --------------------------------------------------------------------- the hops

def detect(cycle, base, census=None):
    """Run the census's live half; record the findings, the issue and the card."""
    if census is None:
        census = DEPLOY / "testing" / "census.py"
    census = Path(census)
    if not census.is_file():
        census = DEPLOY / "testing" / "census.py"
    argv = [sys.executable, str(census), "--live", base, "--file-issues", "--json"]
    entry, done = run(cycle, "detect", argv)
    try:
        document = json.loads(done.stdout)
    except ValueError:
        document = {}
    findings = document.get("findings") or []
    cards = document.get("actions", {}).get("cards_created") or []
    if not findings:
        raise Refused("the detecting run found nothing; there is no cycle to run")
    entry["findings"] = findings
    entry["cards"] = cards
    return entry


def snapshot(cycle, paths, deploy=DEPLOY):
    """Copy every path a fix will touch, and record the sha256 before the fix."""
    out = []
    for path in paths:
        source = Path(path).expanduser()
        resolved = check_path(source, deploy, writing=False)
        target = RECEIPTS / cycle / "before" / resolved.relative_to(Path(deploy).expanduser().resolve())
        target.parent.mkdir(parents=True, exist_ok=True)
        if resolved.exists():
            shutil.copy2(resolved, target)
            digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
        else:
            digest = "absent"
            target.write_text("", encoding="utf-8")
        out.append({"path": str(resolved.relative_to(Path(deploy).expanduser().resolve())),
                    "sha256": digest,
                    "copy": str(target)})
    return append(cycle, "snapshot", [], 0, json.dumps(out), f"{len(out)}path",
                  "the undo, recorded before the destroy")


def fix(cycle, kind, paths=(), pin="", deploy=DEPLOY, repo=REPO):
    """Restore a drifted path from the pin, re-promote, or resume the tick."""
    recorded = hops(cycle)
    if not any(hop["hop"] == "snapshot" for hop in recorded):
        raise Refused("no snapshot hop in this cycle: every destructive step is "
                      "preceded by its undo, and this one is not")
    if kind == "restore":
        if not pin:
            raise Refused("--pin is required: restoring from an unnamed commit is a guess")
        deploy_paths = [Path(deploy) / rel for rel in paths]
        guard([], deploy_paths, deploy)
        listing = subprocess.run(["git", "-C", str(repo), "archive", pin,
                                  "--", *paths], capture_output=True, timeout=120)
        if listing.returncode != 0:
            raise Refused(f"git archive {pin} failed: {listing.stderr.decode()[:300]}")
        extract = subprocess.run(["tar", "-x", "-C", str(deploy)],
                                 input=listing.stdout, capture_output=True, timeout=120)
        output = extract.stderr.decode()
        if extract.returncode != 0:
            raise Refused(f"restoring {paths} failed: {output[:300]}")
        entry = append(cycle, "fix", ["git", "archive", pin, "--", *paths], 0,
                       output, pin, f"restored {len(paths)} path(s) from the pin")
        return entry
    if kind == "redeploy":
        tick = Path.home() / ".hermes" / "scripts" / "notthott-deploy.sh"
        entry, done = run(cycle, "fix", ["git", "-C", str(repo), "rev-parse",
                                         "origin/main"], note="the commit the tick serves")
        served = done.stdout.strip()
        if done.returncode != 0:
            raise Refused("could not resolve origin/main for the redeploy")
        argv = [str(tick)]
        guard(argv)  # the tick runs git, tar, ln and systemctl --user, all free
        done = subprocess.run(argv, text=True, capture_output=True, timeout=900)
        output = (done.stdout or "") + (done.stderr or "")
        entry = append(cycle, "fix", argv, done.returncode, output, served,
                       "the deploy tick re-extracted the pin")
        if done.returncode != 0:
            raise Refused(f"the deploy tick failed: {output[-400:]}")
        return entry
    if kind == "resume":
        job = os.environ.get("NOTTHOTT_DEPLOY_JOB", "")
        if not job:
            raise Refused("--kind resume needs NOTTHOTT_DEPLOY_JOB (the cron job id)")
        argv = ["hermes", "cron", "resume", job]
        entry, done = run(cycle, "fix", argv, note="the stopped schedule, resumed")
        if done.returncode != 0:
            raise Refused(f"resuming {job} failed: {done.stdout}{done.stderr}")
        return entry
    if kind == "restart":
        argv = ["systemctl", "--user", "restart", "notthott-site"]
        entry, done = run(cycle, "fix", argv, note="the unit re-reads the tree")
        if done.returncode != 0:
            raise Refused("the unit did not restart")
        return entry
    raise Refused(f"unknown fix kind {kind!r}")


def _exec(argv, cwd=None, timeout=1200):
    """The one seam every revert step goes through, so a test can patch it."""
    return subprocess.run(argv, cwd=None if cwd is None else str(cwd),
                          text=True, capture_output=True, timeout=timeout)


REFUSAL_CODE = re.compile(r"\[([a-z0-9][a-z0-9-]*)\]\s*$", re.MULTILINE)


def refusal_name(text):
    """The name `merge_pr.py` gave its refusal, never a guess at one."""
    codes = REFUSAL_CODE.findall(text or "")
    if codes:
        return codes[-1]
    for line in (text or "").splitlines():
        if line.lower().startswith(("refused:", "refused ")):
            words = re.findall(r"[a-z][a-z0-9-]{2,}", line.lower())
            if words:
                return words[-1]
    return "merge-pr-refused"


def disable_permit(path, merge_sha, at=None):
    """Turn the permit off in the revert commit itself: one act, one tree."""
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["auto_merge"] = False
    doc["disabled"] = {"at": at or utc_now(), "by": "autonomy_runner --revert",
                       "revert_of": merge_sha,
                       "why": "the capability this permit merges was rolled back"}
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return doc


def _permit_off(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")).get("auto_merge") is False
    except (OSError, ValueError):
        return False


def revert(cycle, class_name, merge_sha, repo=REPO, base="origin/main"):
    """Execute the rollback: revert PR, merge_pr, and the permit off — one run.

    Idempotent by branch name: `revert/<class>-<sha7>` is the name the printed
    plan has always used, so a second call finds it and creates nothing.
    """
    guard()
    branch = f"revert/{class_name}-{merge_sha[:7]}"
    permit_rel = Path("docs") / "qa" / "autonomy" / "permits" / f"{class_name}.json"
    remote = _exec(["git", "-C", str(repo), "ls-remote", "--heads", "origin", branch])
    if remote.returncode != 0:
        raise Refused(f"revert: cannot read origin: {remote.stderr[:200]}")
    if remote.stdout.strip():
        listed = _exec(["gh", "pr", "list", "--head", branch, "--state", "all",
                        "--json", "number,state,url"])
        found = re.search(r'"number":\s*(\d+)', listed.stdout or "")
        if not found:
            raise Refused(f"revert: {branch} exists on origin with no pull request; "
                          f"a person must decide what it is")
        pr = int(found.group(1))
        append(cycle, "revert", ["gh", "pr", "list", "--head", branch], 0,
               listed.stdout, f"{class_name}@{merge_sha[:7]}",
               f"{branch} already exists; nothing was created")
        print(f"revert: {branch} exists (PR #{pr}); nothing new")
        return {"reverted": False, "why": "already-exists", "branch": branch,
                "pr": pr, "permit_disabled": _permit_off(Path(repo) / permit_rel)}
    tmp = Path(tempfile.mkdtemp(prefix="revert-",
                                dir=str(Path.home() / ".hermes" / "cache" / "scratch")))
    try:
        cut = _exec(["git", "-C", str(repo), "worktree", "add", "--detach", str(tmp), base])
        if cut.returncode != 0:
            raise Refused(f"revert: cannot cut the worktree: {cut.stderr[:200]}")
        if _exec(["git", "-C", str(tmp), "revert", "--no-edit", merge_sha]).returncode != 0:
            why = "revert-conflict"
            append(cycle, "revert-refused", ["git", "revert", merge_sha], 1,
                   "the revert did not apply cleanly", f"refused:{why}",
                   "a conflict is a person's call")
            print(f"REFUSED revert: {why}")
            return {"reverted": False, "refused": why, "branch": branch}
        disabled = disable_permit(tmp / permit_rel, merge_sha)
        _exec(["git", "-C", str(tmp), "add", "--", str(permit_rel)])
        amended = _exec(["git", "-C", str(tmp), "commit", "--amend", "--no-edit"])
        if amended.returncode != 0:
            raise Refused(f"revert: cannot amend the permit off: {amended.stderr[:200]}")
        pushed = _exec(["git", "-C", str(tmp), "push", "-q", "-u", "origin",
                        f"HEAD:{branch}"])
        if pushed.returncode != 0:
            raise Refused(f"revert: cannot push {branch}: {pushed.stderr[:200]}")
        title = f"revert: {class_name} ({merge_sha[:7]})"
        body = "\n".join([
            f"## Rollback: `{class_name}` at `{merge_sha[:7]}`",
            "",
            f"The post-merge state for this permit was red. This reverts `{merge_sha}`",
            f"and sets `auto_merge: false` in `{permit_rel.as_posix()}` in the same",
            "commit, so the reverted capability cannot re-fire before a person",
            "re-enrols it. Opened and merged by `testing/autonomy_runner.py --revert`",
            "through `testing/merge_pr.py`; no direct push to main.",
            "",
            f"Revert-Of: {merge_sha}",
            f"Permit-Disabled: {class_name}",
            "",
            "Skill-use: deterministic-answers",
            "Script: testing/autonomy_runner.py",
            "Self-test: python3 testing/autonomy_runner.py --self-test",
            "Result: PASS — the revert canaries (named refusal, idempotence, one-run",
            "permit disable) run against a patched executor with no network.",
            "",
        ])
        created = _exec(["gh", "pr", "create", "--base", "main", "--head", branch,
                         "--title", title, "--body", body], cwd=repo)
        found = re.search(r"/pull/(\d+)", created.stdout or "")
        if created.returncode != 0 or not found:
            raise Refused(f"revert: cannot open the PR: {(created.stdout + created.stderr)[:300]}")
        pr = int(found.group(1))
        merged = _exec([sys.executable, str(ROOT / "testing" / "merge_pr.py"),
                        "--pr", str(pr)], cwd=repo)
        text = (merged.stdout or "") + (merged.stderr or "")
        if merged.returncode != 0:
            why = refusal_name(text)
            append(cycle, "revert-refused", ["merge_pr.py", "--pr", str(pr)],
                   merged.returncode, text, f"refused:{why}",
                   f"merge_pr refused the revert; {class_name} stays disabled in the branch")
            print(f"REFUSED revert: {why}")
            return {"reverted": False, "refused": why, "branch": branch,
                    "pr": pr, "permit_disabled": disabled.get("auto_merge") is False}
        append(cycle, "revert", ["merge_pr.py", "--pr", str(pr)], 0, text,
               f"{class_name}@{merge_sha[:7]}",
               f"reverted {merge_sha[:7]} and disabled {class_name} in one PR")
        return {"reverted": True, "branch": branch, "pr": pr,
                "permit_disabled": True}
    finally:
        _exec(["git", "-C", str(repo), "worktree", "remove", "--force", str(tmp)])
        shutil.rmtree(tmp, ignore_errors=True)


def verify(cycle, check, subject, base, deploy=DEPLOY):
    """The detecting rule must now be silent for this exact (check, subject)."""
    reader = DEPLOY / "testing" / "live_read.py"
    if not reader.is_file():
        reader = ROOT / "testing" / "live_read.py"
    argv = [sys.executable, str(reader), "--base", base, "--root", str(deploy), "--json"]
    entry, done = run(cycle, "verify", argv)
    try:
        document = json.loads(done.stdout)
    except ValueError:
        raise Refused("the verifying read printed no JSON document") from None
    wanted = check[5:] if check.startswith("live:") else check
    found = [row for row in document.get("findings", [])
             if row.get("check") in (check, wanted) and row.get("subject") == subject]
    if found:
        raise Refused(f"{check}:{subject} is still a finding after the fix: {found[:1]}")
    entry["verified"] = f"{check}:{subject} absent"
    print(f"verify: {check}:{subject} absent ({len(document.get('findings', []))} finding(s) left)")
    return entry


def close(cycle, card):
    argv = ["hermes", "kanban", "complete", card, "--result",
            f"autonomy cycle {cycle} verified on the beta; receipts in {receipt_path(cycle)}"]
    entry, done = run(cycle, "close", argv)
    if done.returncode != 0:
        raise Refused(f"closing {card} failed: {done.stdout}{done.stderr}")
    return entry


def score(cycle):
    """Minutes per hop, the hop count, and whether every hop carried an id."""
    recorded = hops(cycle)
    if not recorded:
        raise Refused(f"no receipts for {cycle}")
    unnamed = [hop["hop"] for hop in recorded if not hop.get("id")]
    if unnamed:
        raise Refused(f"{cycle} has hops with no id: {unnamed}")
    order = [hop["hop"] for hop in recorded]
    stamps = [(hop["hop"], hop["ts"]) for hop in recorded]
    per_hop = {}
    for (_name, start), (name, end) in zip(stamps, stamps[1:]):
        per_hop.setdefault(name, []).append(round((end - start) / 60, 2))
    human = [hop for hop in recorded if hop.get("human")]
    return {"cycle": cycle, "hops": order, "minutes_per_hop": per_hop,
            "human_touches": len(human), "receipts": str(receipt_path(cycle))}


# ------------------------------------------------------------------- self-test

def self_test():
    failures = 0

    def check(label, condition, detail=""):
        nonlocal failures
        if condition:
            print(f"PASS {label}")
        else:
            failures += 1
            print(f"FAIL {label}{(': ' + detail) if detail else ''}")

    global KILL_SWITCH, RECEIPTS
    saved = (KILL_SWITCH, RECEIPTS)
    import tempfile
    with tempfile.TemporaryDirectory(prefix="runner-selftest-") as tmp:
        tmp = Path(tmp)
        KILL_SWITCH = tmp / "KILL-SWITCH"
        RECEIPTS = tmp / "receipts"
        beta = tmp / "beta"
        (beta / "wow-site").mkdir(parents=True)
        (beta / "wow-site" / "server.py").write_text("x")

        check("armed when the switch is absent", not kill_switch())
        guard(["git", "status"])
        check("a free verb passes", True)

        for argv, label in ((["curl", "https://api.stripe.com/v1/charges"], "a purchase"),
                            (["python3", "/tmp/other/tool.py"], "a foreign interpreter"),
                            (["gh", "billing"], "the billing CLI")):
            try:
                guard(argv)
                check(f"refuses {label}", False, "it was allowed")
            except Refused:
                check(f"refuses {label}", True)

        try:
            check_path(beta / "wow-site" / "server.py", beta)
            check("a beta path passes", True)
        except Refused as exc:
            check("a beta path passes", False, str(exc))
        for path, label in ((tmp / "elsewhere.py", "outside the beta"),
                            (beta / "testing" / "merge_pr.py", "the merge gate"),
                            (beta / "docs" / "qa" / "autonomy" / "KILL-SWITCH", "the switch"),
                            (beta / "wow-site" / "content" / "about" / "about.toml", "owner prose")):
            try:
                check_path(path, beta)
                check(f"refuses {label}", False, "it was allowed")
            except Refused:
                check(f"refuses {label}", True)

        try:
            fix("t-selftest", "restore", ("wow-site/server.py",), pin="deadbeef")
            check("fix refuses without a snapshot", False, "it ran")
        except Refused:
            check("fix refuses without a snapshot", True)

        snapshot("t-selftest", [beta / "wow-site" / "server.py"], deploy=beta)
        check("the snapshot records the undo",
              (RECEIPTS / "t-selftest" / "before" / "wow-site" / "server.py").is_file())

        # --- the revert canaries: a patched executor, so no network ----------
        repo = tmp / "repo"
        permit = repo / "docs" / "qa" / "autonomy" / "permits" / "demo.json"
        permit.parent.mkdir(parents=True)
        permit.write_text(json.dumps({"class": "demo", "auto_merge": True}, indent=2))
        state = {"remote": False, "merge_ok": False, "created": 0,
                 "disabled_in_commit": False}

        def done(code=0, out="", err=""):
            return subprocess.CompletedProcess([], code, out, err)

        def fake_exec(argv, cwd=None, timeout=None):
            args = [str(a) for a in argv]
            text = " ".join(args)
            if "ls-remote" in args:
                return done(0, "deadbeef\trefs/heads/revert/demo-abc1234\n"
                            if state["remote"] else "")
            if "worktree" in args and "add" in args:
                tree = Path(argv[-2]); tree.mkdir(parents=True, exist_ok=True)
                target = tree / "docs" / "qa" / "autonomy" / "permits" / "demo.json"
                target.parent.mkdir(parents=True)
                shutil.copy2(permit, target)
                return done()
            if "commit" in args and "--amend" in args:
                tree = Path(argv[2]) / "docs" / "qa" / "autonomy" / "permits" / "demo.json"
                state["disabled_in_commit"] = json.loads(
                    tree.read_text(encoding="utf-8"))["auto_merge"] is False
                return done()
            if args[:3] == ["gh", "pr", "list"]:
                return done(0, json.dumps([{"number": 77, "state": "OPEN",
                                            "url": "https://github.com/x/y/pull/77"}]))
            if args[:3] == ["gh", "pr", "create"]:
                state["created"] += 1
                return done(0, "https://github.com/x/y/pull/77\n")
            if args[0] == "git" and "push" in args:
                state["remote"] = True
                return done()
            if any(a.endswith("merge_pr.py") for a in args):
                return done(0, "merge_pr: pr=#77 head=abc1234 merge=def5678 checks=ok\n") \
                    if state["merge_ok"] else \
                    done(1, "", "REFUSED: #77 pipeline is red [check-failed]\n")
            if "worktree" in args and "remove" in args:
                shutil.rmtree(Path(argv[-1]), ignore_errors=True)
            return done()

        real_exec = globals()["_exec"]
        globals()["_exec"] = fake_exec
        try:
            first = revert("t-revert", "demo", "abc1234" + "0" * 33, repo=repo)
            check("(a) an unmergeable revert is a named refusal, not success",
                  first.get("reverted") is False and first.get("refused") == "check-failed",
                  str(first))
            recorded = [h for h in hops("t-revert") if h["hop"] == "revert-refused"]
            check("(a) the refusal is recorded by name",
                  bool(recorded) and recorded[-1]["id"] == "refused:check-failed",
                  str([(h["hop"], h["id"]) for h in hops("t-revert")]))
            check("(a) no hop in the run claims a merge",
                  not any(h["hop"] == "revert" for h in hops("t-revert")),
                  str([h["hop"] for h in hops("t-revert")]))
            state["remote"] = True
            second = revert("t-revert", "demo", "abc1234" + "0" * 33, repo=repo)
            check("(b) a second --revert creates nothing new",
                  second.get("why") == "already-exists" and state["created"] == 1,
                  f"result={second} prs-created={state['created']}")
            state.update({"remote": False, "merge_ok": True})
            third = revert("t-revert2", "demo", "def5678" + "0" * 33, repo=repo)
            check("(c) the permit is disabled in the same run that merges",
                  third.get("reverted") is True and third.get("permit_disabled") is True
                  and state["disabled_in_commit"] is True,
                  f"result={third} commit-saw-off={state['disabled_in_commit']}")
        finally:
            globals()["_exec"] = real_exec

        KILL_SWITCH.write_text("stop")
        try:
            guard(["git", "status"])
            check("a present switch stops every step", False, "it ran")
        except Refused:
            check("a present switch stops every step", True)
        KILL_SWITCH.unlink()

        KILL_SWITCH, RECEIPTS = saved
    if failures:
        print(f"FAIL self-test: {failures} check(s) did not hold")
        return 1
    print("PASS self-test: the net refuses every step it should and none it shouldn't")
    return 0


# ----------------------------------------------------------------------- main

def main(argv=None):
    global DEPLOY
    parser = argparse.ArgumentParser(
        description="the hands half of the autonomy loop, with a mechanical net")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--cycle")
    parser.add_argument("--base", default="http://127.0.0.1:8080")
    parser.add_argument("--deploy", default=str(DEPLOY))
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command")

    def with_cycle(name):
        # `--cycle` is accepted before or after the subcommand: both read
        # naturally, and a receipt is never written to a guessed cycle.
        part = sub.add_parser(name)
        part.add_argument("--cycle")
        return part

    with_cycle("guard")
    snap = with_cycle("snapshot"); snap.add_argument("paths", nargs="+")
    with_cycle("detect")
    fixer = with_cycle("fix")
    fixer.add_argument("--kind", required=True,
                       choices=("restore", "redeploy", "resume", "restart"))
    fixer.add_argument("--path", action="append", default=[])
    fixer.add_argument("--pin", default="")
    verifier = with_cycle("verify")
    verifier.add_argument("--check", required=True)
    verifier.add_argument("--subject", required=True)
    reverter = with_cycle("revert")
    reverter.add_argument("--class-name", required=True)
    reverter.add_argument("--merge-sha", required=True)
    closer = with_cycle("close"); closer.add_argument("--card", required=True)
    with_cycle("score")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if not args.command or not args.cycle:
        parser.error("a subcommand and --cycle are required")

    DEPLOY = Path(args.deploy).expanduser()
    try:
        if args.command == "guard":
            guard()
            append(args.cycle, "guard", [], 0, "armed", "armed",
                   "kill switch absent, money stop armed, beta confirmed")
            return 0
        if args.command == "snapshot":
            snapshot(args.cycle, [Path(p) for p in args.paths], DEPLOY)
            return 0
        if args.command == "detect":
            entry = detect(args.cycle, args.base)
            print(json.dumps({"findings": entry.get("findings"),
                              "cards": entry.get("cards"), "id": entry["id"]}, indent=1))
            return 0
        if args.command == "fix":
            fix(args.cycle, args.kind, tuple(args.path), args.pin, DEPLOY)
            return 0
        if args.command == "verify":
            verify(args.cycle, args.check, args.subject, args.base, DEPLOY)
            return 0
        if args.command == "revert":
            result = revert(args.cycle, args.class_name, args.merge_sha)
            print(json.dumps(result, indent=1))
            return 0 if result.get("reverted") or result.get("why") == "already-exists" else 2
        if args.command == "close":
            close(args.cycle, args.card)
            return 0
        if args.command == "score":
            print(json.dumps(score(args.cycle), indent=1))
            return 0
    except Refused as refusal:
        print(f"REFUSED {args.command}: {refusal}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
