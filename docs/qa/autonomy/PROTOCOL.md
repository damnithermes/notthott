# The planted-fault protocol

This is the method behind `receipts/`: how a fault is planted, which part of the
loop is supposed to see it, what a fix has to prove, and what the receipts must
carry before a cycle counts. The scores and the places the loop stopped are in
[`CEILING.md`](CEILING.md).

## 1. What the loop is

Three standing pieces, all already in the repository, plus one new rule module:

| Piece | Runs | Owns |
|---|---|---|
| `testing/census.py --live --file-issues --close-fixed` | hourly, no-agent cron `notthott census` | detection, the GitHub issue, the board card, closing the issue after two healthy runs |
| `testing/live_read.py` | inside the census's live half | the three rules this proof plants against |
| `testing/autonomy_runner.py` | the fix hop | the safety net and the receipts |
| `testing/merge_pr.py` | a code fix | the three required checks, then the merge |
| `~/.hermes/scripts/notthott-deploy.sh` | `*/15`, no-agent cron | what the beta serves: `git archive <pin>` into `~/notthott-live`, then restart the unit |

The census is the only thing that files. The runner never files: it fixes,
verifies and closes what the census already carded. That split is deliberate —
one control plane for findings, one for repair.

A fix hop is **not** automatic for these three classes. `docs/qa/autonomy/CLOSED-LOOP.md`
enrols only `stale-ruleset-paragraph`; the three classes below are Class B, so
the fix is authored by the worker the card was dispatched to and then gated by
the same checks every change gets. The claim this proof makes is **zero human
touches**, not zero agent. Every receipt records which actor took the hop.

## 2. The three fault classes

Each class is planted in the *served* artifact or its schedule, never in
`origin/main`, so the blast radius is the pinned LAN beta and nothing else.

| Class | Planted as | The rule that must see it | The fix | The proving read |
|---|---|---|---|---|
| `a-route-404` | the beta's served tree loses a route the capability manifest publishes (`/addon`), then the unit is restarted | `route-answers` — the manifest route answers 200 (or refuses by name) | restore the path from the pin (`git archive <pin> -- <path>`) and restart | `/addon` answers 200 |
| `b-absence-words` | a fact cell on a served page is made to print `0 bytes` where a value belongs | `absence-words` — no fact cell holds an unregistered literal | restore the renderer from the pin, restart | no cell on the page matches a literal |
| `c-stale-site` | a real promotion moves `.pinned-commit` while the deploy job is paused | `stale-site` — served commit ≠ pin (or, unpinned, served ≠ the edge tip) after the tick's grace | resume the job, run the tick | `.served-commit` == `.pinned-commit`, or == the edge tip when unpinned |

The three cover the three ways a site lies without going down: a page that
vanishes, a page that answers with the wrong words, and a site that is up and
serving something older than it says. The third is why the detector reads the
pin rather than `origin/main`: the pin is what the beta *should* serve while it
is frozen, and with no pin the edge is, so a stopped tick and a deliberate pin
are different facts.

## 3. The hop sequence

A cycle is six hops, in this order, and a cycle that skips one is not scored.

1. **detect** — `autonomy_runner.py detect` runs the deployed census's live half.
   The finding, the issue number and the card id are the receipt.
   *Id: card id (+ issue number).*
2. **card** — the census already created it through `hermes kanban create --json`
   with `--idempotency-key census:<fingerprint>`. It is a real board card, not a
   comment.
   *Id: `t_…`.*
3. **fix** — the worker authors the smallest change that removes the finding,
   lands it under the blast radius, and the runner records the restore/deploy
   command. For a code fix the hop is the commit that `merge_pr.py` merges.
   *Id: commit sha, or the cron run id / unit restart for an operational fix.*
4. **gate** — the fix's own checks: for a code change, the three required checks
   through `merge_pr.py`; for an operational fix, the detector plus `docs_gate`,
   `portability` and the rule's `--self-test`. The gate output is hashed into the
   receipt, so "it passed" is a document, not a memory.
   *Id: `merge_pr` receipt or the gate run's output digest.*
5. **verify** — `autonomy_runner.py verify` re-runs the detecting rule against the
   served site and requires the exact `(check, subject)` to be absent. A fix that
   makes the *route* answer but leaves the words wrong fails here.
   *Id: the verifying read's output digest.*
6. **close** — the census's next healthy run closes the issue (two consecutive
   clean runs); `autonomy_runner.py close` completes the card with the receipt
   path in its result.
   *Id: `t_…` and the closing issue comment.*

A hop the runner cannot name an id for is written with an output digest and the
cycle fails `score`: `a hop without an id is a hop that did not happen`.

## 4. Receipts

`receipts/<fault>.jsonl` is the machine record: one JSON object per hop, appended
by the runner and never edited afterwards.

```json
{"at": "2026-12-05T22:05:03+00:00", "ts": 1796510703.4, "hop": "detect",
 "argv": ["python3", ".../testing/census.py", "--live", "...", "--file-issues", "--json"],
 "exit": 1, "id": "t_9c1f0a2b", "output_sha256": "c0a1…",
 "output": "…", "note": "", "findings": [{"check": "live:route-answers", "subject": "/addon", "evidence": "…"}],
 "cards": ["t_9c1f0a2b"]}
```

`receipts/<fault>.md` is the readable half: a table of the same hops with the
wall-clock time, the id, and what it proves, followed by the score for that
cycle. The `.md` is written from the `.jsonl` by `autonomy_runner.py score`, so
the two cannot disagree about a timestamp or an id.

## 5. Zero human touches

The window is **detection → verified**. Inside it, a human touch is any of: a
comment on the card not authored by the worker, a message from the owner, a
manual `kanban` transition, or an edit to a file by anyone but the worker. The
window is measured from the receipt timestamps and checked against the card's
comment authors with `hermes kanban show <id>` at close time. The count is in
`receipts/<fault>.md`; anything above zero fails the cycle even if it was fixed.

Planting, scoring and writing this protocol are outside the window: the operator
plants the fault, and a fault that nobody planted proves nothing.

## 6. The safety net

The runner checks all four before every step, and each is in the receipts:

- **Kill switch.** `docs/qa/autonomy/KILL-SWITCH`. Present = stop, before
  anything else. The runner never writes it, and it refuses any write path inside
  `docs/qa/autonomy/`, so no fix the loop performs can reach the switch. The
  board's dispatcher cannot disable it either: it is a file in the repository,
  not a setting.
- **The money hard stop.** An allowlist, checked on every argv: `git`, this
  repository's `python3`, `hermes cron|kanban`, `systemctl --user`, `cp`,
  `sha256sum`, `touch`, `install`, the deploy tick, and `curl` to a loopback or
  RFC 1918 host. Anything else is refused as an unpriced action. A purchase, a
  paid API call or a billing change would have to name a verb outside the list,
  and the cycle would stop at `REFUSED`.
- **Undo before destroy.** `snapshot` copies every path a fix touches and records
  its sha256 *before* the fix hop; `fix` refuses a cycle with no snapshot entry.
  The owner's prose (`wow-site/content/about/`), the SUCCESSION reveal, the pin
  and the read model are snapshotted even when the fix does not touch them.
- **Blast radius.** Every write path must resolve under `~/notthott-live`; the
  repository, the permits, `.pinned-commit` and `docs/qa/autonomy/` are refused
  by name. A cycle cannot edit the thing that would re-run it.

One boundary is the merge gate's, not the runner's. **Golden moves:**
`testing/merge_pr.py`'s lane fence needs the root design permit
(`/etc/notthott/design-permit`, written by `testing/trust_root.py
--permit-design`) only when a diff touches a golden fixture path
(`GOLDEN_FENCE` in `testing/merge_pr.py`); routine served-surface edits are
not fenced and merge on green checks, with `site_gates.py` as the red gate
over render drift. A scoped sudoers grant was considered and not adopted
(2026-12-07).

## 7. Scoring

Per cycle: minutes per hop (the gap between consecutive receipt timestamps),
human touches in the window, and `pass_rate` read from
`docs/qa/torture/ledger.json` at close time. Improvement, if it is claimed, is
those minutes falling and that rate rising between cycles — never a single
cycle's speed, because one fast cycle is a schedule, not a trend.

## 8. Reproducing a cycle

```bash
# 0. arm: no kill switch, snapshots dir clean
python3 testing/autonomy_runner.py guard --cycle a-route-404

# 1. plant the fault (operator, outside the window), e.g. drop /addon from the
#    served tree and restart the unit; for c-stale-site, promote a pin and pause
#    the deploy job

# 2. the loop, untouched until verify
python3 testing/autonomy_runner.py detect --cycle a-route-404
python3 testing/autonomy_runner.py snapshot --cycle a-route-404 \
    /home/ian/notthott-live/wow-site/server.py
python3 testing/autonomy_runner.py fix --cycle a-route-404 --kind restore \
    --path wow-site/server.py --pin <served-or-main-sha>
python3 testing/autonomy_runner.py verify --cycle a-route-404 \
    --check live:route-answers --subject /addon
python3 testing/autonomy_runner.py close --cycle a-route-404 --card t_…
python3 testing/autonomy_runner.py score --cycle a-route-404
```
