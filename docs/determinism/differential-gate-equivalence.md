# Differential gate equivalence

**Status:** proposal, with a measured first step. Not wired into the merge gate and
not authorised to sign anything.

**Question it answers (owner, 2026-12-09):** can a mechanism replace the human
signature on a routine gate change, and is determinism enough to do it?

## The claim, narrowed until it is checkable

An automated signer that *judges* a gate change is self-dealing whatever account it
runs under. The judge is the judged, and a second agent on the same host with the
same tools is not a second control. What a machine can assert is narrower:

> this change altered no verdict the gate has already produced.

That claim is reproducible, it is falsifiable, and it says nothing about whether
the gate is correct. A defect class the corpus never contained still passes; that is
the same limit the pinned manifest already carries.

## Who may run it

The mechanism has to live in the root-owned gatekeeper, not in the repository and
not in Morgan's or any agent's account. The reason is the one in
[morgan-proctor.md](morgan-proctor.md): the corpus, the runner and the comparison
are code. If the delivery agent can edit them, it can make every gate change look
equivalent. The root install is the policy decision the owner signs once; the
per-change receipt is then produced by code the agent cannot move.

This does not settle Morgan's signing medium. It gives a signer, human or root
timer, a check that is cheap to rerun and independent of the agent's account.

## The three checks

1. **Corpus.** Every lane verdict already recorded, with the input tree it ran on.
   `testing/gate_equivalence.py collect` reads the last N merged pull requests,
   the CI run for each head, and every pipeline step's conclusion, plus the two
   required jobs outside the pipeline as whole-job pseudo lanes. The corpus file
   carries a digest over its rows; the digest is the receipt.
2. **Calibration.** Re-run every recorded verdict locally against the same tree.
   The corpus is only a baseline if it reproduces today: a mismatch means the
   environment, not the gate, moved.
3. **Differential.** Run the gate at the pinned revision and the candidate
   revision over the same corpus trees. Require identical verdicts, and by default
   identical output bytes. The candidate may move only the gate surface
   (`testing/`, `.github/workflows/ci.yml`, `.determinism.toml`); markdown and
   changelog fragments ride along as prose, and any other path is refused because
   the input moved too.

The mutation floor is already inside most lane commands (`--self-test` runs before
the scan) and in `testing/trustprobes.py`. It matters more than the corpus for one
reason: **every recorded verdict in a merged-PR corpus is `success`.** A gate that
loosens passes an all-green corpus unchanged. The negative cases are the mutation
suites, and the byte comparison, not the verdict count.

## Measured on this tree (2026-12-09)

Corpus, 100 merged PRs:

```
5714 rows, 100 head shas, 59 gate surfaces (57 lanes + 2 required jobs)
window 2026-12-05 → 2026-12-09; 5714/5714 recorded conclusions are "success"
digest 170641206ab978e5…  ·  2.3 MB  ·  1m48s to collect
```

There are no rejected PRs in the window. Failing verdicts would have to come from
closed-unmerged pull requests, which this first step does not collect.

Calibration over the three newest head shas, gate code as each tree carried it
(`--tree head`):

```
177/177 verdicts reproduced, 0 mismatches
683 lane-seconds over three trees (sequential, the order CI runs them)
```

The same input reconstructed as the merge tree CI actually checked out
(`refs/pull/<n>/merge`, built from the merge commit's parent and the head)
reproduced 59 of 59 verdicts on the newest sha.

The 97 older trees are not calibrated yet. A lane that reads the host (the live
server, `/etc/notthott`, the client install) can reproduce on a recent tree and
drift on an older one; the per-lane report is what makes that visible.

Differential, two real gate revisions over one corpus tree (adding
`testing/trustprobes.py`, #324):

```
4/5 identical; 1 bytes-diff
  determinism-ratchet: "72 capability script(s); 71 frozen identities"
```

The added test script moved the audit's own inventory, not a verdict. That is the
cost of byte equality: a gate change that adds a test file is flagged. The default
is therefore to escalate byte drift, never to sign it, until the inventory-style
output is either stabilised or declared.

Planted defects, to prove the comparator is not blind:

| Candidate change | Result |
|---|---|
| docs gate forced to fail every input | `verdict-mismatch` |
| docs gate returns 0 without checking anything | `bytes-diff` (verdict still `pass`) |

The second row is the useful one. The loosening survived the verdict comparison
and was caught only because the real gate prints a summary and the blinded one
prints nothing. A gate that loosened while printing identical bytes would pass.

## What it does not assert

- **Not correctness.** A novel defect class is invisible.
- **Not adversarial safety.** The candidate's code is what runs the corpus, so it
  can detect the harness and behave differently under it. This is a regression
  gate, not a security boundary.
- **Not history's bytes.** GitHub records step conclusions, not output digests.
  "Byte-identical" can be required between two revisions and from the first
  calibration forward; it cannot be checked against the recorded 100.
- **Not every lane.** Lanes that read live host state are only as reproducible as
  the host. Calibration has to name them per lane before any of them sign.
- **Not a rename.** A renamed lane starts a new series; 29 rows of the old
  `Trust root: pinned gate bytes match the manifest` name sit outside the current
  registry. Renaming a lane is itself a gate change that cannot self-sign.

## Decision this supports, not makes

Recommended ladder, cheapest first:

1. **Shadow mode.** Run calibration and the differential on every gate pull
   request, attach the receipt to the audit row, and let the human or Morgan sign.
   A receipt that is never read is decoration; this phase measures whether it is.
2. **Trial window.** Only if shadow receipts are clean and a defect is caught that
   a reviewer would otherwise have missed. Log the tier, the cost, the catch and
   its materiality, and retire the mechanism if the window produces nothing — the
   same rule as the tiered review gate.
3. **Auto-sign, narrowly.** Only when all of these hold: calibration 100 % over the
   calibrated window, differential identical including bytes, mutation suites
   green, candidate touches only the gate surface, and the runner is the installed
   root-owned copy. Never `ops/trustgate/trustgate.py`, the `PINNED` list,
   `REQUIRED_CHECKS`, the ruleset fingerprint or platform scopes.

## What remains before any signing

- Calibrate the 97 older trees and record per-lane reproducibility.
- Stabilise or declare the inventory-style outputs that move when a test file is
  added.
- Decide the failing-verdict corpus: closed-unmerged pull requests, or planted
  defects only.
- Lift `gate_equivalence.py` into the root install and give the corpus a
  root-owned path.
- Run shadow mode long enough to count catches and misses.
- Owner authorises the install and the auto-sign scope; that authorisation is the
  only signature this design removes.

## Commands

```bash
python3 testing/gate_equivalence.py collect --limit 100
python3 testing/gate_equivalence.py reproduce --shas 3 --out /tmp/calibration.json
python3 testing/gate_equivalence.py diff --pinned <sha> --candidate <sha> \
    --shas 1 --lanes <lane-id> --out /tmp/diff.json
python3 testing/gate_equivalence.py self-test
```

`reproduce --tree merge` reconstructs the tree CI actually checked out
(`refs/pull/<n>/merge`) from the merge commit's parent and the head; `--tree head`
uses the head tree and is the fallback when the merge conflicts. `--workers`
above 1 runs lanes concurrently and no longer matches CI's sequential order.
