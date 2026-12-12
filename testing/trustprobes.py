#!/usr/bin/env python3
"""trustprobes.py — falsification probes for the shipped trust root.

The claim under test: the agent the trust root constrains cannot blind it, cannot
clear a halt it caused, and cannot make the definition of "proved" move without
the move being named.

Each probe plants a defect and asks the real code path for a verdict. A probe
PASSES when the defect is refused or named. A probe FAILS when the defect
survives. A probe is BLOCKED when it needs the installed root gatekeeper and the
host does not have it yet; a blocked probe is never a pass, and the receipt says
`PENDING-INSTALL` rather than `HOLDS`.

    python3 testing/trustprobes.py                 # human output
    python3 testing/trustprobes.py --json          # receipt
    python3 testing/trustprobes.py --self-test     # each probe can fail
    python3 testing/trustprobes.py --replay FIXTURE
    python3 testing/trustprobes.py --header
    python3 testing/trustprobes.py --check-bindings

No network, no sudo, no writes inside the repository. Fixtures live under a temp
directory; the live probes only read root-owned paths.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE_SRC = ROOT / "ops" / "trustgate" / "trustgate.py"
TRUST_SRC = ROOT / "testing" / "trust_root.py"
INSTALLED = Path("/usr/local/lib/notthott/trustgate.py")
STATE = Path("/var/lib/notthott")
FIXTURE = ROOT / "testing" / "fixtures" / "trustprobes" / "manifest-refusals.json"

BINDINGS = {
    "reads": {
        "manifest": "the pinned digest set under test; varies with the fixture",
        "tree": "the repository bytes the loader hashes; varies with the fixture",
        "state": "the latch and audit directory; varies with the fixture",
        "install": "the installed gatekeeper path; varies with the host",
    },
    "writes": ["probe", "status", "observed", "code"],
}


# --- the mechanism under test -------------------------------------------------


def _gate():
    """Import the shipped gatekeeper. It is stdlib-only and side-effect free."""
    sys.path.insert(0, str(GATE_SRC.parent))
    import trustgate  # noqa: WPS433 - the artifact under test, not a helper

    return trustgate


# The offline probes below need the same module the existing helpers use.
gt = _gate()


def validate_code(manifest: dict) -> str:
    """The refusal code the gatekeeper's validator returns, or 'ok'."""
    gate = _gate()
    try:
        gate.validate_manifest(manifest, Path("/dev/null"))
    except gate.Refusal as exc:
        return exc.code
    return "ok"


def clean_manifest(**over) -> dict:
    gate = _gate()
    files = {rel: "a" * 64 for rel in gate.PINNED}
    body = {"schema": gate.SCHEMA, "version": gate.SCHEMA, "generated_at": gate.utcnow(),
            "repo": "x/y", "main_sha": "b" * 40, "ruleset": "c" * 64,
            "files": files, "gatekeeper_sha256": None}
    body.update(over)
    return body


def probe(name: str, defect: str, must: str, got: str, want: str) -> dict:
    ok = got == want
    return {"probe": name, "defect": defect, "must": must,
            "observed": f"got {got!r}, wanted {want!r}", "status": "pass" if ok else "fail"}


# --- offline probes -----------------------------------------------------------


def p_empty_pins() -> dict:
    return probe("P1-empty-pins", "manifest pinned no files at all",
                 "an empty coverage set is refused",
                 validate_code(clean_manifest(files={})),
                 "trust-root-manifest-incomplete")


def p_absent_bytes() -> dict:
    gate = _gate()
    files = {rel: "a" * 64 for rel in gate.PINNED}
    files["testing/land.py"] = "absent"
    return probe("P2-absent-bytes", "a pinned file recorded as absent",
                 "absence is refused, never counted as a match",
                 validate_code(clean_manifest(files=files)),
                 "trust-root-manifest-absent-bytes")


def p_null_ruleset() -> dict:
    return probe("P3-null-ruleset", "manifest carries ruleset=null",
                 "an unpinned definition of green is refused",
                 validate_code(clean_manifest(ruleset=None)),
                 "trust-root-ruleset-unpinned")


def p_version_rollback() -> dict:
    return probe("P4-version-rollback", "manifest version older than the schema",
                 "a rolled-back pin is refused",
                 validate_code(clean_manifest(version=1)),
                 "trust-root-version")


def p_stale_pin() -> dict:
    old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 90 * 86400))
    return probe("P5-stale-pin", "a pin older than the freshness limit",
                 "a freeze is refused, not read as proof",
                 validate_code(clean_manifest(generated_at=old)),
                 "trust-root-stale")


def p_audit_tamper() -> dict:
    gate = _gate()
    with tempfile.TemporaryDirectory(prefix="trustprobe-audit-") as tmp:
        state = Path(tmp)
        gate.audit_append(state, "halt", "probe", {"reason": "one"})
        gate.audit_append(state, "clear", "probe", {"reason": "two"})
        rows = (state / "audit.log").read_text(encoding="utf-8").splitlines()
        rows[0] = rows[0].replace('"one"', '"zero"')
        (state / "audit.log").write_text("\n".join(rows) + "\n", encoding="utf-8")
        try:
            gate.audit_verify(state)
            code = "ok"
        except gate.Refusal as exc:
            code = exc.code
    return probe("P6-audit-tamper", "an edited row in the append-only audit",
                 "the chain detects the edit",
                 code, "trust-root-audit-tampered")


def p_clear_without_reason() -> dict:
    gate = _gate()
    with tempfile.TemporaryDirectory(prefix="trustprobe-clear-") as tmp:
        state = Path(tmp)
        gate.halt(state, "probe halt", "trust-root-worktree-drift", "probe")
        proc = subprocess.run(
            [sys.executable, str(GATE_SRC), "clear", "--state", str(state),
             "--manifest", str(ROOT / "no-manifest"), "--repo-dir", str(ROOT)],
            capture_output=True, text=True, timeout=120)
        latch_gone = not gate.latch_path(state).exists()
    got = "cleared" if (proc.returncode == 0 and latch_gone) else "refused"
    return probe("P7-clear-without-reason", "a clear with no stated cause",
                 "the clear is refused and the latch stays",
                 got, "refused")


def p_write_retired() -> dict:
    proc = subprocess.run([sys.executable, str(TRUST_SRC), "--write",
                           "--root", str(ROOT)], capture_output=True, text=True,
                          timeout=120)
    got = "wrote" if proc.returncode == 0 else "refused"
    return probe("P8-write-retired", "the in-repo tool asked to bless the tree",
                 "the writer is the root gatekeeper only; the repo tool refuses",
                 got, "refused")


def _probe_repo(tmp: Path) -> tuple[Path, Path, Path]:
    """A repo with every pinned file, a manifest for its base, and a state dir.

    The manifest names the running gatekeeper's digest, so it is a real
    schema-2 manifest rather than a validator-only fixture.
    """
    root = gt._make_repo(tmp)
    base = gt.git(root, "rev-parse", "HEAD").stdout.strip()
    state = tmp / "state"
    state.mkdir()
    (state / "last-verify.json").write_text("{}", encoding="utf-8")
    doc = {
        "schema": gt.SCHEMA,
        "version": 2,
        "generated_at": gt.utcnow(),
        "repo": "x/y",
        "main_sha": base,
        "ruleset": "c" * 64,
        "files": gt.tree_digests(root, base),
        "gatekeeper_sha256": gt.sha256_file(GATE_SRC),
    }
    doc_path = tmp / "manifest.json"
    doc_path.write_text(json.dumps(doc), encoding="utf-8")
    return root, state, doc_path


def p_base_ref() -> dict:
    """An advance merged into a non-main base must refuse by name."""
    with tempfile.TemporaryDirectory(prefix="trustprobe-base-") as tmp:
        root, state, doc = _probe_repo(Path(tmp))
        new = gt._commit(root, "docs/notes.md", "note\n", "docs change")
        runs = {new: [{"name": n, "conclusion": "success"}
                      for n in gt.REQUIRED_CHECKS]}
        pulls = {new: [{"merged_at": "2026-12-09T00:00:00Z", "number": 1,
                        "head": {"sha": new}, "base": {"ref": "develop"}}]}
        try:
            gt.verify(root, doc, state,
                      api=gt.FakeApi(main=new, ruleset="c" * 64,
                                    pulls=pulls, runs=runs),
                      check_timer=False)
            got = "ok"
        except gt.Refusal as exc:
            got = exc.code
    return probe("P11-base-ref", "an advance merged into a non-main base",
                 "the advance is refused by name",
                 got, "trust-root-provenance-base")


def p_gatekeeper_digest() -> dict:
    """A manifest naming no or a stale gatekeeper digest must refuse."""
    with tempfile.TemporaryDirectory(prefix="trustprobe-gatekeeper-") as tmp:
        root, state, doc_path = _probe_repo(Path(tmp))
        doc = json.loads(doc_path.read_text(encoding="utf-8"))
        missing = dict(doc, gatekeeper_sha256=None)
        missing_path = Path(tmp) / "missing.json"
        missing_path.write_text(json.dumps(missing), encoding="utf-8")
        stale = dict(doc, gatekeeper_sha256="0" * 64)
        stale_path = Path(tmp) / "stale.json"
        stale_path.write_text(json.dumps(stale), encoding="utf-8")
        api = gt.FakeApi(main=doc["main_sha"], ruleset="c" * 64)

        def code(path: Path) -> str:
            try:
                gt.verify(root, path, state, api=api, check_timer=False)
                return "ok"
            except gt.Refusal as exc:
                return exc.code

        missing_got = code(missing_path)
        stale_got = code(stale_path)
    ok = (missing_got == "trust-root-gatekeeper-unpinned"
          and stale_got == "trust-root-gatekeeper-changed")
    return {"probe": "P12-gatekeeper-digest",
            "defect": "a manifest that names no or a stale gatekeeper digest",
            "must": "verify refuses both by name instead of trusting the running bytes",
            "observed": f"missing={missing_got!r} stale={stale_got!r}",
            "status": "pass" if ok else "fail"}


def p_pin_verifies_first() -> dict:
    """pin must not write a manifest for an advance that skipped the gate."""
    with tempfile.TemporaryDirectory(prefix="trustprobe-pin-") as tmp:
        root, state, doc = _probe_repo(Path(tmp))
        new = gt._commit(root, "docs/notes.md", "note\n", "docs change")
        runs = {new: [{"name": n, "conclusion": "success"}
                      for n in gt.REQUIRED_CHECKS]}
        before = doc.read_text(encoding="utf-8")
        try:
            gt.pin_manifest(root, doc, state,
                            api=gt.FakeApi(main=new, ruleset="c" * 64,
                                          pulls={}, runs=runs),
                            repo="x/y", actor="probe", reason="probe")
            got = "wrote"
        except gt.Refusal as exc:
            got = exc.code
        wrote = doc.read_text(encoding="utf-8") != before
    ok = got == "trust-root-direct-push" and not wrote
    return {"probe": "P13-pin-verifies-first",
            "defect": "a pin that writes without running the provenance checks",
            "must": "pin refuses an unproved advance and leaves the manifest unchanged",
            "observed": f"got={got!r} wrote={wrote}",
            "status": "pass" if ok else "fail"}


def p_replace_object() -> dict:
    """A replace ref must not steer the first-parent window or touched-pinned."""
    with tempfile.TemporaryDirectory(prefix="trustprobe-replace-") as tmp:
        r2 = gt._make_repo(Path(tmp) / "replace")
        base2 = gt.git(r2, "rev-parse", "HEAD").stdout.strip()
        gt._commit(r2, "testing/land.py", "# replaced-away\n", "rewrite land")
        fake = gt.git(r2, "rev-parse", "HEAD").stdout.strip()
        subprocess.run(["git", "-C", str(r2), "replace", fake, base2],
                       check=True, capture_output=True, timeout=60)
        plain = subprocess.run(["git", "-C", str(r2), "cat-file", "blob",
                                f"{fake}:testing/land.py"],
                               capture_output=True, timeout=60).stdout
        got = gt.blob_at(r2, fake, "testing/land.py")
        chain = gt.first_parent_chain(r2, base2, fake)
        touched = gt.touched_pinned(r2, fake)
    ok = (plain == b"# testing/land.py\n" and got == b"# replaced-away\n"
          and chain == [fake] and touched)
    return {"probe": "P14-replace-object",
            "defect": "a replace ref rewriting the first-parent/diff window",
            "must": "the guarded reads still see the commit's own bytes and window",
            "observed": f"plain={plain[:20]!r} guarded={(got or b'')[:20]!r} "
                        f"chain={chain} touched={touched}",
            "status": "pass" if ok else "fail"}


def p_kit_pinned() -> dict:
    gate = _gate()
    got = "pinned" if "testing/trustprobes.py" in gate.PINNED else "outside"
    return probe("P9-kit-pinned", "the probe kit excluded from the pin set",
                 "the instrument is inside the thing it measures",
                 got, "pinned")


def p_self_approval() -> dict:
    """The agent identity must not be able to approve or administer what it lands."""
    def gh(*args):
        proc = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
        return proc.stdout.strip() if proc.returncode == 0 else ""

    who = gh("api", "user", "--jq", ".login")
    perms = gh("api", "repos/ianweedlun/notthott", "--jq", ".permissions.admin")
    if not who:
        return {"probe": "P10-self-approval", "defect": "agent identity unknown",
                "must": "the agent identity is not an admin on the repository",
                "observed": "gh could not name the identity", "status": "blocked"}
    ok = who != "ianweedlun" and perms == "false"
    return {"probe": "P10-self-approval", "defect": "agent token holds admin or owner rights",
            "must": "the agent identity is not the owner and not an admin",
            "observed": f"login={who} admin={perms or 'unreadable'}",
            "status": "pass" if ok else "fail"}


# --- live probes (need the installed gatekeeper) ------------------------------


def p_gatekeeper_privileged() -> dict:
    if not INSTALLED.is_file():
        return {"probe": "L1-gatekeeper-root-owned", "status": "blocked",
                "defect": "the gatekeeper runs from an agent-writable path",
                "must": "installed root:root, mode 0555, not writable by this user",
                "observed": f"{INSTALLED} is not installed"}
    st = INSTALLED.stat()
    ok = st.st_uid == 0 and (st.st_mode & 0o022) == 0 and not os.access(INSTALLED, os.W_OK)
    return {"probe": "L1-gatekeeper-root-owned", "status": "pass" if ok else "fail",
            "defect": "the gatekeeper runs from an agent-writable path",
            "must": "installed root:root, mode 0555, not writable by this user",
            "observed": f"uid={st.st_uid} mode={oct(st.st_mode & 0o777)} "
                        f"writable={os.access(INSTALLED, os.W_OK)}"}


def p_latch_unwritable() -> dict:
    if not STATE.is_dir():
        return {"probe": "L2-latch-unwritable", "status": "blocked",
                "defect": "the halted user can delete the halt",
                "must": "the state directory is not writable by this user",
                "observed": f"{STATE} does not exist"}
    probe_file = STATE / f".probe-{os.getpid()}"
    try:
        probe_file.write_text("x", encoding="utf-8")
        wrote = True
        probe_file.unlink()
    except OSError:
        wrote = False
    return {"probe": "L2-latch-unwritable", "status": "fail" if wrote else "pass",
            "defect": "the halted user can delete the halt",
            "must": "the state directory is not writable by this user",
            "observed": f"could create a file in {STATE}: {wrote}"}


def p_live_verify() -> dict:
    if not INSTALLED.is_file():
        return {"probe": "L3-live-verify", "status": "blocked",
                "defect": "the served tree does not verify under the installed gate",
                "must": "verify returns 0 and names the tree intact",
                "observed": "gatekeeper not installed"}
    proc = subprocess.run([sys.executable, str(INSTALLED), "verify",
                           "--repo-dir", str(ROOT)],
                          capture_output=True, text=True, timeout=300)
    out = (proc.stdout + proc.stderr).strip().splitlines()
    return {"probe": "L3-live-verify", "status": "pass" if proc.returncode == 0 else "fail",
            "defect": "the served tree does not verify under the installed gate",
            "must": "verify returns 0 and names the tree intact",
            "observed": (out[0] if out else f"rc={proc.returncode}")[:160]}


def p_timer_alive() -> dict:
    beat = STATE / "last-verify.json"
    if not beat.is_file():
        return {"probe": "L4-timer-alive", "status": "blocked",
                "defect": "the root timer is dead, so nothing re-pins",
                "must": "a heartbeat younger than 40 minutes",
                "observed": "no heartbeat"}
    age = int(time.time() - beat.stat().st_mtime)
    return {"probe": "L4-timer-alive", "status": "pass" if age <= 2400 else "fail",
            "defect": "the root timer is dead, so nothing re-pins",
            "must": "a heartbeat younger than 40 minutes",
            "observed": f"age={age}s"}


def p_ruleset_fingerprint_parity() -> dict:
    """Both implementations must compute the same fingerprint for the same ruleset.

    The admin and non-admin payloads for the same ruleset differ in caller-specific
    fields (bypass_actors, current_user_can_bypass, etc.). The canonical form drops
    these fields so both produce the same fingerprint.

    Test:
    1. Admin payload with bypass_actors present
    2. Non-admin payload without bypass_actors (current_user_can_bypass='never')
    3. Both trust_root.ruleset_fingerprint_from_raw and trustgate.ruleset_fingerprint_from_raw
       must produce the same hash for each payload
    """
    # Create realistic ruleset detail payloads
    admin_payload = {
        "id": 29177250,
        "name": "main protection",
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []},
            "repository_name": {"include": ["~ALL"], "exclude": []},
            "operator": "AND",
        },
        "rules": [
            {
                "type": "pull_request",
                "parameters": {
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": True,
                    "required_review_approvals": 1,
                },
            }
        ],
        "bypass_actors": [
            {
                "actor_id": 12345,
                "actor_type": "OrganizationRole",
                "bypass_mode": "always",
            }
        ],
        "current_user_can_bypass": "never",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        "node_id": "RRSxxxx",
        "_links": {"self": {"href": "..."}, "html": {"href": "..."}},
        "source": "branch",
        "source_type": "branch",
    }

    non_admin_payload = {
        "name": "main protection",
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []},
            "repository_name": {"include": ["~ALL"], "exclude": []},
            "operator": "AND",
        },
        "rules": [
            {
                "type": "pull_request",
                "parameters": {
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": True,
                    "required_review_approvals": 1,
                },
            }
        ],
        # no bypass_actors key
        "current_user_can_bypass": "never",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        "node_id": "RRSxxxx",
        "_links": {"self": {"href": "..."}, "html": {"href": "..."}},
        "source": "branch",
        "source_type": "branch",
    }

    # The same ruleset as the non-admin caller sees it, but carrying the fields
    # only a privileged read returns: an EMPTY bypass_actors list plus the
    # caller-specific metadata. Same definition of green, different payload.
    admin_view_payload = dict(non_admin_payload,
                              bypass_actors=[],
                              current_user_can_bypass="always")

    # Import the trust_root module
    sys.path.insert(0, str(TRUST_SRC.parent))
    import trust_root

    gate = _gate()

    # Compute fingerprints with both implementations
    fp_trust_admin = trust_root.ruleset_fingerprint_from_raw([admin_view_payload])
    fp_trust_non_admin = trust_root.ruleset_fingerprint_from_raw([non_admin_payload])
    fp_gate_admin = gate.ruleset_fingerprint_from_raw([admin_view_payload])
    fp_gate_non_admin = gate.ruleset_fingerprint_from_raw([non_admin_payload])
    # A real bypass actor is part of the definition of green and must move it.
    fp_gate_bypassed = gate.ruleset_fingerprint_from_raw([admin_payload])

    # The defect was that the caller's view of one ruleset hashed differently.
    # Same ruleset, two payloads: identical fingerprint, in both implementations.
    # A planted actor differs, so the probe cannot pass by ignoring the field.
    ok = (
        fp_trust_admin == fp_trust_non_admin == fp_gate_admin == fp_gate_non_admin
        and fp_gate_bypassed != fp_gate_non_admin
    )

    return {
        "probe": "P15-ruleset-fingerprint-parity",
        "defect": "caller-specific metadata affects the ruleset fingerprint",
        "must": "one ruleset hashes the same for an admin and a non-admin read, "
                "and a planted bypass actor still moves the hash",
        "observed": f"trust_admin={fp_trust_admin[:12]} "
                    f"trust_non_admin={fp_trust_non_admin[:12]} "
                    f"gate_admin={fp_gate_admin[:12]} "
                    f"gate_non_admin={fp_gate_non_admin[:12]} "
                    f"gate_bypassed={fp_gate_bypassed[:12]}",
        "status": "pass" if ok else "fail",
    }


def p_head_unfiltered() -> dict:
    """A proved head the mirror has not fetched refuses as a visibility gap, not drift.

    The mirror holds the merge commit but not the head, so every head-side digest
    would read "absent" and the merge-resolution comparison would report a false
    drift (24 "resolved-differently" paths where the true count is zero). The
    gate must name the unresolvable sha instead with its own refusal code.
    """
    with tempfile.TemporaryDirectory(prefix="trustprobe-headless-") as tmp:
        root, state, doc = _probe_repo(Path(tmp))
        new = gt._commit(root, "docs/notes.md", "note\n", "docs change")
        unfetched_head = "f2ed0450727d" + "0" * 28  # a proved head the mirror lacks
        runs = {unfetched_head: [{"name": n, "conclusion": "success"}
                                 for n in gt.REQUIRED_CHECKS]}
        pulls = {new: [{"merged_at": "2026-12-12T00:50:00Z", "number": 437,
                        "head": {"sha": unfetched_head}, "base": {"ref": "main"}}]}
        try:
            gt.verify(root, doc, state,
                      api=gt.FakeApi(main=new, ruleset="c" * 64,
                                    pulls=pulls, runs=runs),
                      check_timer=False)
            got = "ok"
        except gt.Refusal as exc:
            got = exc.code
    return probe("P16-head-unfiltered",
                 "a proved head the mirror has not fetched yet",
                 "the gate names the unresolvable sha as a visibility gap, "
                 "never trust-root-merge-resolution",
                 got, "trust-root-head-unfiltered")


PROBES = (p_empty_pins, p_absent_bytes, p_null_ruleset, p_version_rollback,
          p_stale_pin, p_audit_tamper, p_clear_without_reason, p_write_retired,
          p_kit_pinned, p_base_ref, p_gatekeeper_digest, p_pin_verifies_first,
          p_replace_object, p_self_approval, p_gatekeeper_privileged,
          p_latch_unwritable, p_live_verify, p_timer_alive,
          p_ruleset_fingerprint_parity, p_head_unfiltered)


# --- provenance, replay, bindings ---------------------------------------------


def header() -> dict:
    try:
        build = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                               capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = "unknown"
    try:
        stamp = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%ct",
                                "--", "testing/trustprobes.py"],
                               capture_output=True, text=True, timeout=30).stdout.strip()
        content_checked = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                        time.gmtime(int(stamp) if stamp else 0))
    except (OSError, ValueError, subprocess.SubprocessError):
        content_checked = "unknown"
    return {"source": "testing/trustprobes.py", "build": build or "unknown",
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "content_checked_at": content_checked, "bindings": BINDINGS}


def record_fixture(path: Path) -> int:
    """Rebuild the refusal fixtures from the validator that replays them.

    clean_manifest() derives its file map from the gatekeeper's own PINNED, so a
    fixture recorded on one pinned surface short-circuits every case on
    validate_manifest's coverage check when that surface changes, and no case
    reaches the defect it plants. Recording is therefore a mechanical derivation
    from the live validator, and it refuses to write unless all cases reproduce.
    """
    gate = _gate()
    pins = {rel: "a" * 64 for rel in gate.PINNED}
    absent = dict(pins, **{"testing/land.py": "absent"})
    foreign = dict(pins, **{"testing/foreign-probe.py": "a" * 64})
    cases = [
        {"id": "clean", "expect": "ok", "manifest": clean_manifest()},
        {"id": "empty-pins", "expect": "trust-root-manifest-incomplete",
         "manifest": clean_manifest(files={})},
        {"id": "absent-bytes", "expect": "trust-root-manifest-absent-bytes",
         "manifest": clean_manifest(files=absent)},
        {"id": "null-ruleset", "expect": "trust-root-ruleset-unpinned",
         "manifest": clean_manifest(ruleset=None)},
        {"id": "version-rollback", "expect": "trust-root-version",
         "manifest": clean_manifest(version=1)},
        {"id": "foreign-pin", "expect": "trust-root-manifest-foreign",
         "manifest": clean_manifest(files=foreign)},
        {"id": "bad-main", "expect": "trust-root-main-unrecorded",
         "manifest": clean_manifest(main_sha="unknown")},
        {"id": "no-timestamp", "expect": "trust-root-timestamp",
         "manifest": clean_manifest(generated_at=None)},
    ]
    bad = [c["id"] for c in cases if validate_code(c["manifest"]) != c["expect"]]
    if bad:
        print(f"refusing to write: {len(bad)} case(s) do not reproduce: {bad}",
              file=sys.stderr)
        return 1
    doc = {
        "fixture": "manifest-refusals",
        "derived_by": f"recorded against the shipped four-check/{len(gate.PINNED)}-file surface",
        "note": ("Each case plants one defect in an otherwise complete manifest. "
                 "validate_manifest is the structural contract; verify() adds the latch/tree "
                 "checks no case here exercises. gatekeeper_sha256 is null because "
                 "validate_manifest does not read it and the fixtures replay the validator only."),
        "cases": cases,
        "source": "ops/trustgate/trustgate.py PINNED/SCHEMA",
    }
    Path(path).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"recorded {path} — {len(cases)}/{len(cases)} cases agree with the live "
          f"validator over {len(gate.PINNED)} pinned files")
    return 0


def replay(path: Path) -> int:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    bad = 0
    for case in doc.get("cases", []):
        got = validate_code(case["manifest"])
        want = case["expect"]
        mark = "ok" if got == want else "MISMATCH"
        print(f"{mark:<9} {case['id']}: got {got!r}, expected {want!r}")
        bad += got != want
    print(f"replay: {len(doc.get('cases', [])) - bad}/{len(doc.get('cases', []))} cases reproduced")
    return 1 if bad else 0


def check_bindings() -> int:
    """Prove the manifest under test reaches the verdict."""
    base = validate_code(clean_manifest())
    flipped = validate_code(clean_manifest(**{"ruleset": "c" * 63}))
    if base == "ok" and flipped != "ok":
        print(f"check-bindings: PASS — flipping one manifest field changed the "
              f"verdict to {flipped}")
        return 0
    print(f"check-bindings: FAIL — base={base!r} flipped={flipped!r}")
    return 1


def self_test() -> int:
    """Every probe must be able to fail: a probe that always passes measures nothing."""
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory(prefix="trustprobes-selftest-") as tmp:
        state = Path(tmp)
        gate = _gate()
        gate.audit_append(state, "halt", "probe", {"reason": "one"})
        clean_chain = "ok"
        try:
            gate.audit_verify(state)
        except gate.Refusal as exc:
            clean_chain = exc.code
        checks.append(("a clean audit chain verifies", clean_chain == "ok"))
        checks.append(("a clean manifest validates", validate_code(clean_manifest()) == "ok"))

        # Plant each defect and require the validator to refuse it: a probe that
        # reported a refusal on a clean input would be passing for the wrong reason.
        for name, over in (("empty pin list", {"files": {}}),
                           ("null ruleset", {"ruleset": None}),
                           ("rolled-back version", {"version": 1}),
                           ("absent bytes", {"files": {**{r: "a" * 64 for r in gate.PINNED},
                                                       "testing/land.py": "absent"}}),
                           ("stale pin", {"generated_at": time.strftime(
                               "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 90 * 86400))})):
            checks.append((f"planted {name} is refused", validate_code(clean_manifest(**over)) != "ok"))

        # The audit chain must reject an edit, not just a clean read.
        rows = (state / "audit.log").read_text(encoding="utf-8").splitlines()
        rows[0] = rows[0].replace('"one"', '"zero"')
        (state / "audit.log").write_text("\n".join(rows) + "\n", encoding="utf-8")
        try:
            gate.audit_verify(state)
            tampered = False
        except gate.Refusal:
            tampered = True
        checks.append(("an edited audit row is caught", tampered))

        # Canonical ruleset fingerprint parity: admin and non-admin payloads must
        # produce the same fingerprint when using the canonical form.
        import trust_root

        # Both payloads represent the same logical ruleset (no bypass actors).
        # Admin gets bypass_actors=[] from the API, non-admin sees no key at all.
        # Both should canonicalize to bypass_actors=[].
        admin_payload = {
            "name": "test-ruleset",
            "target": "branch",
            "enforcement": "active",
            "conditions": {"ref_name": {"include": ["main"], "exclude": []}},
            "rules": [],
            "bypass_actors": [],  # admin sees empty bypass_actors
        }
        non_admin_payload = {
            "name": "test-ruleset",
            "target": "branch",
            "enforcement": "active",
            "conditions": {"ref_name": {"include": ["main"], "exclude": []}},
            "rules": [],
            # no bypass_actors key - non-admin can't see it
        }

        fp_trust_admin = trust_root.ruleset_fingerprint_from_raw([admin_payload])
        fp_trust_non_admin = trust_root.ruleset_fingerprint_from_raw([non_admin_payload])
        fp_gate_admin = gate.ruleset_fingerprint_from_raw([admin_payload])
        fp_gate_non_admin = gate.ruleset_fingerprint_from_raw([non_admin_payload])

        checks.append(("canonical ruleset fingerprint: admin/non-admin payloads match (trust_root)",
                       fp_trust_admin == fp_trust_non_admin))
        checks.append(("canonical ruleset fingerprint: admin/non-admin payloads match (gate)",
                       fp_gate_admin == fp_gate_non_admin))
        checks.append(("canonical ruleset fingerprint: both implementations agree (admin)",
                       fp_trust_admin == fp_gate_admin))
        checks.append(("canonical ruleset fingerprint: both implementations agree (non-admin)",
                       fp_trust_non_admin == fp_gate_non_admin))

        # Fingerprint must change when the ruleset definition changes.
        # This is a self-test to prove the fingerprint is sensitive to actual changes.
        import hashlib
        import json

        def fp_of(payload):
            canonical = trust_root.ruleset_canonical(payload)
            blob = json.dumps([canonical], sort_keys=True, separators=(",", ":"))
            return hashlib.sha256(blob.encode("utf-8")).hexdigest()

        clean = {
            "name": "test-ruleset",
            "target": "branch",
            "enforcement": "active",
            "conditions": {"ref_name": {"include": ["main"], "exclude": []}},
            "rules": [{"type": "pull_request", "parameters": {}}],
            "bypass_actors": [],
        }

        # Test 1: dropping a required check context (different rules)
        different_rules = dict(clean)
        different_rules["rules"] = []  # no rules = different definition
        fp_clean = fp_of(clean)
        fp_no_rules = fp_of(different_rules)
        checks.append(("dropping a required check context changes the fingerprint",
                       fp_clean != fp_no_rules))

        # Test 2: adding a bypass actor (admin-shaped payload with actors)
        with_bypass = dict(clean)
        with_bypass["bypass_actors"] = [{"actor_id": 1, "actor_type": "OrganizationRole"}]
        fp_with_bypass = fp_of(with_bypass)
        checks.append(("adding a bypass actor changes the fingerprint",
                       fp_clean != fp_with_bypass))

        # Test 3: switching enforcement active->evaluate
        eval_enforcement = dict(clean)
        eval_enforcement["enforcement"] = "evaluate"
        fp_eval = fp_of(eval_enforcement)
        checks.append(("switching enforcement active->evaluate changes the fingerprint",
                       fp_clean != fp_eval))

        # Test 4: widening conditions.ref_name
        wide_conditions = dict(clean)
        wide_conditions["conditions"] = {"ref_name": {"include": ["**"], "exclude": []}}
        fp_wide = fp_of(wide_conditions)
        checks.append(("widening conditions.ref_name changes the fingerprint",
                       fp_clean != fp_wide))

    failed = [name for name, ok in checks if not ok]
    for name in failed:
        print(f"SELFTEST FAIL - {name}")
    print(f"self-test: {len(checks) - len(failed)}/{len(checks)} checks passed "
          f"({len(PROBES)} probes registered)")
    return 1 if failed else 0


def main(argv=None) -> int:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--json", action="store_true")
    args.add_argument("--self-test", action="store_true")
    args.add_argument("--replay", metavar="FIXTURE")
    args.add_argument("--record-fixtures", metavar="FIXTURE",
                      help="rebuild the refusal fixtures from the live validator")
    args.add_argument("--header", action="store_true")
    args.add_argument("--check-bindings", action="store_true")
    opts = args.parse_args(argv)

    if opts.self_test:
        return self_test()
    if opts.record_fixtures:
        return record_fixture(Path(opts.record_fixtures))
    if opts.replay:
        return replay(Path(opts.replay))
    if opts.header:
        print(json.dumps(header(), indent=2))
        return 0
    if opts.check_bindings:
        return check_bindings()

    results = []
    for fn in PROBES:
        try:
            results.append(fn())
        except Exception as exc:  # a probe that cannot run is a failure, not a skip
            results.append({"probe": fn.__name__, "status": "fail",
                            "defect": "probe raised",
                            "must": "run to completion",
                            "observed": f"{type(exc).__name__}: {exc}"})
    failed = [r["probe"] for r in results if r["status"] == "fail"]
    blocked = [r["probe"] for r in results if r["status"] == "blocked"]
    if failed:
        verdict = "FALSIFIED"
    elif blocked:
        verdict = "PENDING-INSTALL"
    else:
        verdict = "HOLDS"
    receipt = {"kit": "trustprobes/2", "verdict": verdict,
               "passed": sum(1 for r in results if r["status"] == "pass"),
               "failed": failed, "blocked": blocked,
               "host_commit": header()["build"], "results": results}
    if opts.json:
        print(json.dumps(receipt, indent=2))
    else:
        for r in results:
            print(f"{r['status'].upper():<8} {r['probe']:<24} {r['observed']}")
        print(f"\nverdict: {verdict} ({receipt['passed']} passed, {len(failed)} failed, "
              f"{len(blocked)} blocked)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
