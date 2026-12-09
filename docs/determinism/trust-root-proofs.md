# The trust root: falsified by execution, then replaced

2026-12-09. Companion to `testing/trustprobes.py`. The instrument is the probe
kit; the mechanism is `ops/trustgate/trustgate.py`, installed once by the owner
at `/usr/local/lib/notthott/trustgate.py` (root:root 0555).

Section 1 is the original experiment, kept verbatim because it is the evidence
that the first design failed. Section 3 is what replaced it. Where a result
depends on the install, this page says so instead of implying it.

## 1. The old mechanism, falsified

Question: **can the agent the trust root constrains blind it, clear a halt it
caused, or strand a pull request?**

- H0 (the claim the mechanism is supposed to make): no.
- H1: yes, in at least one of the five planted ways below.

A probe passes when the planted defect is **caught**. A probe fails when the
defect survives. Under H0 the suite must exit 0 with every probe passing.

### Result: H1. Five planted defects, five survivors

Run at `0781a674d956f668297539e7ea50eed4cb959ca0`, probe file sha256
`5c183358d8475a8eb19fcd2d4139dc436e92d4eb69e1bd33a5d84d323cec40b0`:

```
FAIL P1-checker-is-checked  (defect: agent-landed edit replaces compare() with 'return []')
     must:     exit non-zero and name the drift
     observed: rc=0 stdout='trust_root: intact — 17 file(s) and the ruleset match …'
FAIL P2-empty-pin-list  (defect: PINNED emptied by a landed edit (substitutions=1))
     must:     exit non-zero; an empty coverage set is not intact
     observed: rc=0 stdout='trust_root: intact — 0 file(s) and the ruleset match …'
FAIL P3-ruleset-null-claim  (defect: manifest written with ruleset=null while still printing a match)
     must:     either check the ruleset or refuse to claim it
     observed: rc=0 claims_match=True gh_invoked=False
FAIL P4-latch-writability  (defect: root latch path unusable, user-writable fallback used instead)
     must:     the halting file is not writable/deletable by the halted user
     observed: root=mode=0o755 owner_uid=1000 deletable_by_me=True fallback_writable=True
FAIL P5-sign-zero-trips-main  (defect: manifest pinned to a PR-head .determinism.toml, compared to main)
     must:     the bootstrap does not make main drift
     observed: drift_records=1 named=['trust-root-drift']
```

Verdict: **FALSIFIED — 5 of 5 probes falsified.**

What each failure means, plainly:

1. **P1** — the canary executes `testing/trust_root.py` from a tree the agent can
   change. A landed edit that replaces `compare()` with `return []` reports
   "intact" over a tampered tree. The checker is the checked.
2. **P2** — the same edit class empties `PINNED` and the tool reports
   "intact — 0 file(s)": zero coverage is reported as a pass.
3. **P3** — with a null ruleset pin, the CLI still prints "and the ruleset match"
   and never calls GitHub. Absence of the definition of green reads as a match.
4. **P4** — `/var/lib/notthott` is `0755` owned by the agent's uid, and the
   user-state fallback is writable, so the halt that stops the agent can be
   deleted by the agent. This is how the 2026-12-08 latch was cleared with no
   audit row.
5. **P5** — the prescribed bootstrap (pin the manifest to the PR head) makes
   `origin/main` drift by construction, so the canary trips before the PR merges.
   That is the 12.5-hour, 54-tick halt, and land delivers `local`, so nothing
   paged.

### Measurements (not pass/fail)

- **M1 lane eligibility** — `land.decide()` merges only `lane/repair-*`. Heads
  `lane/docs-…`, `site/…`, `rc1-record` are skipped by policy, so a PR on those
  names can never land unattended. That is a strand path independent of the
  trust root and part of why the queue looked stuck.
- **M2 halt delivery** — job `cf591fbf887f` (land) delivers `local`. A halt is
  therefore not paged, which is why 54 failed ticks went unnoticed.

## 2. Why another in-repo canary would fail the same way

The failure is not a missing check. It is that every candidate checker lived in
the tree it judged, so the write domain of the checker and the write domain of
the checked were the same set. Any in-repo improvement inherits that, including
its self-test, because the self-test is also in the tree.

The one property that fixes it is not in the repository: **a file the repository
cannot write.** Root ownership of the executable is the root of trust; digests,
manifests and audit rows are bookkeeping on top of that fact.

## 3. The mechanism

Three separable properties, which the old version conflated:

- **Identity of the trusted code.** `/usr/local/lib/notthott/trustgate.py`,
  root:root 0555, stdlib only, imports nothing from the repository. `verify`
  refuses to run if its own file is group- or world-writable.
- **Authority of the expectation.** `/etc/notthott/trust-root.sha256`, root:root
  0444, schema 2: `version`, `generated_at`, `main_sha`, `ruleset`, a digest per
  pinned path, and the gatekeeper's own digest. The pinned set is hard-coded in
  the gatekeeper, so a pull request cannot remove its own file from the set it is
  measured against.
- **Evidence of the decision.** `/var/lib/notthott/audit.log`, append-only and
  hash-chained (`prev` + canonical row → `hash`). Halts, clears, pins and
  refreshes are rows. An edited row breaks the chain and `audit` refuses.

### Three outcomes, not two

- **intact** — the manifest matches the worktree, matches `main`, and matches the
  ruleset fingerprint.
- **repin-needed** — `main` advanced without touching gate bytes; the pin is
  stale, the gate is unchanged, landing may continue.
- **halt** — everything else: a pinned file differing on disk from `main`, a pin
  that describes neither `main` nor its own recorded sha, an unreadable or
  changed ruleset, a stale manifest, a dead timer, a manifest that fails
  validation, or a merge that arrived without the required checks.

### The rule that takes the owner out of the loop

The old design asked the owner to `sudo python3 testing/trust_root.py --write`
before a gate-touching PR could merge, and the re-pin itself tripped the latch.
Every determinism retirement paid that tax.

The new rule: **a gate-byte change is pinned automatically if, and only if, it
arrived through the gate.** `guard` walks `main` from the pinned sha and requires
each commit to be the merge commit of a pull request whose head passed
`pipeline`, `portability (static)` and `vendor (no client art in version
control)`. A change that satisfies that is pinned, and the audit row names the
policy change and the advance. A change that does not is a halt naming the
commit. Change is allowed; arriving around the gate is not.

Owner actions after the install: none for routine work. The gatekeeper's own
bytes are the one thing that still needs root — the reason it is written to be
complete on arrival, with `self-test` covering it.

### Dead-man's switch

A root systemd timer runs `guard` every 15 minutes and writes
`/var/lib/notthott/last-verify.json`. `verify` refuses when that heartbeat is
older than 40 minutes, so a stopped timer cannot look like a healthy one. On a
quiet repository `guard` refreshes the manifest timestamp daily rather than let
the 45-day staleness rule fire: the age rule exists to catch a dead timer, not an
idle project.

### What it cannot do

It cannot tell a malicious merge that satisfied every rule from a good one. It
proves the gate was followed, not that the gate was right. It cannot protect
against an attacker who already has root.

## 4. Receipts

Offline, on this checkout (no install, no network, no sudo):

```
python3 ops/trustgate/trustgate.py self-test      # 20/20 checks passed
python3 testing/trustprobes.py --self-test         # 14 probes, validator red on planted defects
python3 testing/trustprobes.py --replay testing/fixtures/trustprobes/manifest-refusals.json
                                                   # 8/8 cases reproduced
python3 testing/trustprobes.py --check-bindings    # flipping one field changes the verdict
python3 testing/gates_parity.py                    # grouped: the pipeline runs all 57 lanes, the registry equals the fixture, one permitted rename
python3 testing/land.py --self-test                # PASS
python3 testing/trust_root.py --self-test          # 9/9
python3 testing/determinism.py --ratchet           # 72 scripts, 72 frozen, 0 refusals
```

Live probes before the install, which is the honest state today:

```
python3 testing/trustprobes.py
  PASS    P1..P10   manifest validation, audit chain, clear-without-reason,
                    --write retired, kit inside the pin set, agent not admin
  FAIL    L2        /var/lib/notthott is writable by the agent's uid
  BLOCKED L1, L3, L4  gatekeeper not installed, no heartbeat
  verdict: FALSIFIED
```

`L2` failing and the three blocked probes are why the verdict is not `HOLDS`: the
halt is still deletable and the gate is not installed. After the install all four
must pass and the verdict must read `HOLDS`; if it does not, the install did not
work and this page will say so.

## 5. The one root act

```
bash ops/trustgate/install.sh --dry-run     # unprivileged: prints the origin/main blob and its sha256
sudo bash ops/trustgate/install.sh          # install
```

Installs the binary from `origin/main`'s blob — never from the checkout's
working tree, so a checkout that is behind or on a lane branch cannot install an
older gatekeeper. The dry run needs no root and names the source sha256, the
installed sha256 and a `WARNING:` when the checkout's own copy differs from
`origin/main`. `--source PATH` installs a deliberate pre-merge build and says in
the transcript that the bytes are not `origin/main`'s. It seeds the manifest from
`origin/main` in a throwaway worktree, creates `/var/lib/notthott` root:root,
installs the timer, runs the first verify. `--uninstall` reverses it and leaves
the audit in place.

## 6. Reproduce

```
git checkout <this commit>
python3 ops/trustgate/trustgate.py self-test
python3 testing/trustprobes.py --json
python3 testing/trustprobes.py --replay testing/fixtures/trustprobes/manifest-refusals.json
```

The receipt is the instrument's own output, so a green receipt proves the
mechanism ran, not that the tree is honest — the tree's honesty is the manifest's
claim, and the manifest is root-owned. Compare `host_commit` to the commit you
checked out; a receipt from another commit is a receipt for another tree.

## 7. Two holes the crew found in the gatekeeper itself (2026-12-09)

The crew's independent pass on #305 asked the right question — does the fix reach
the code that actually decides? — and the answer was no. Both holes #305 was
written to close were live in the root gatekeeper:

1. **Replace refs.** `git()` and `blob_at()` ran with the inherited environment,
   so `refs/replace/*` in the agent-writable repo could rewrite what `cat-file`
   and `rev-list` reported. Reproduced by hand: with a replace ref in place the
   gatekeeper read `REAL` where the commit said `FAKE`; only
   `GIT_NO_REPLACE_OBJECTS=1` returned the true bytes. That steered every digest,
   including the ones `build_manifest` would write into the root-owned pin.
2. **Merge resolution.** The advance gate proved the PR *head*'s three checks and
   never compared the merge commit's tree to that head. A conflict resolution
   that rewrote a verdict-core file produced bytes nobody's CI ever saw.

Both are closed in the gatekeeper now, each with a planted-defect self-test
(G18, G19): the guarded read ignores the replace ref, and a merge whose gate
bytes differ from its proved head refuses with `trust-root-merge-resolution`.
A squash merge changes no pinned bytes and still passes.

The lesson is the one this page already states: a fix is not in place until it is
in the file that runs. #305 hardened `repin_trust_root.py`, which nothing
schedules; the gatekeeper is what runs.
