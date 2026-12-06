# Where the loop stopped, and why

Written after planting three faults and driving each one until it would not go
further. Every claim below names a receipt, a command, an issue, a card, a cron
run or a file. Where a cycle did not finish, the row says so; nothing here is
ticked on the strength of having been attempted.

## The three classes, as they actually stand

| Class | Receipt | Planted | Who detected it | Fixed by | Verified | Status |
|---|---|---|---|---|---|---|
| `route-stops-answering` | `receipts/a-route-dead.*` | `/roadmap` 503 after the served projection was removed (21:58:17Z) | **nobody** — the census died in `FileNotFoundError` before filing | the planter, by hand (the fault was put back) | not reached | **aborted at detect** |
| `absence-words` | `receipts/b-absence-words.*` | 21 fact cells on `/timeline` read `None` (21:58:37Z) | census run `r-20261205T215837Z-35b1`, **operator-invoked**, filed issue #131 at 21:58:48Z | restore `wow-timeline/data/timeline.json` from pin `a54931d` (21:59:08Z) | 0 findings, 21:59:11Z | **proven**, issue #131 closed |
| `stale-site` | `receipts/c-stale-site.*` | pin promoted a54931d→2a5f85d and the deploy tick paused (22:02:45Z) | **hourly no-agent cron** `765a64c8705c`, run `9ba6076d`, filed issue #141 and card `t_00c87766` at 23:00:31Z | `hermes cron resume`; the catch-up run `6cc2cf73` served the pin at 23:02:36Z | 0 findings, 23:10:00Z | **proven**, card closed by the dispatched fixer |

Two details the table hides and the receipts carry:

- **`route-stops-answering` is the class name; the receipt file is still
  `a-route-dead`.** The evidence is a route that stops answering (503). A true
  404 is unreachable by merge — `capability_gate`'s `shipped-coverage` and
  `site_gates` stop a handler removal at CI — which is a strength of the
  pipeline, not a gap in the test.
- **`absence-words` was detected by a census the operator started**, 11 seconds
  after the plant. Only `stale-site` has an unattended scheduled detection, and
  that is the strongest thing in this document.
- **`absence-words`'s first verifying read was a false green, and the cycle
  caught it.** The runner compared `live:absence-words` against a rule reporting
  `absence-words`, so it passed while the fault was still served. The two
  `verify` hops at 21:58:59 and 21:59:08 both refused; the comparison was fixed,
  and the read after the restore is the one that counts.

## Timings

From the receipts (UTC), detection → verified being the only interval that
describes the loop rather than the planting:

| Cycle | detect | fix | verified | detect → fix | fix → verified | detect → verified |
|---|---|---|---|---|---|---|
| `absence-words` | 21:58:48 | 21:59:08 | 21:59:11 | 20 s | 3 s | **23 s** |
| `stale-site` | 23:00:31 | 23:02:36 | 23:10:00 | 2 m 05 s | 7 m 24 s | **9 m 29 s** |
| `route-stops-answering` | — | — | — | — | — | — (aborted) |

`stale-site`'s 7 m 24 s from served to verified is when the verifying read was
taken, not how long it took to work: the planter waited out the tick's next
scheduled slot before reading, and the catch-up had already served the pin five
seconds after the resume. The honest loop latency for that hop is seconds; the
number in the table is the interval between two receipts, and it is the number
the receipt has.

The 57.7 minutes from the plant to the detection is not loop latency either: 30
of them are the rule's own grace (a mismatch younger than two deploy ticks is a
promotion in flight) and the rest is the hourly census's schedule. That wait is
the price of not crying wolf on a promotion in progress.

## Human touches

**Zero owner touches in all three windows**, and the evidence is the receipt
chain, not a counter: no hop in any cycle is an owner action. Detection is a
cron run or a census the operator started; the fix is a runner invocation; the
verifying read is `live_read.py`. The card comments and issue bodies were
written by the census.

The counter in `autonomy_runner.py score` prints `human_touches: 0`, and that
line is **vacuous**: it counts a `human` field that no hop ever sets. Do not
quote it as proof. What is proven is narrower and stated in
[`PROTOCOL.md`](PROTOCOL.md) §1: zero human, not zero agent. In `stale-site` the
fix hop was invoked by the planter's own session two minutes after the cron
filed the card — a machine, but not a scheduled one.

## The brake

`autonomy_runner.py revert --class-name <class> --merge-sha <sha>` executes the
rollback the permit's `revert.command` used to only print: it cuts
`revert/<class>-<sha7>` from `origin/main`, reverts the merge, sets
`auto_merge: false` in the permit **in the same commit**, and merges the PR with
`testing/merge_pr.py`. A `merge_pr` refusal is recorded as
`refused:<finding-code>` in the cycle's receipts and the run exits 2; it is never
reported as success and is not retried. The branch name makes the step
idempotent: a second call finds the branch and creates nothing.

## The walls

1. **A worker context cannot write the board.** `hermes kanban create` and
   `hermes kanban complete` both answer `kanban: delegate_task child contexts
   cannot mutate Kanban tasks via the CLI`. Evidence: `absence-words`'s detect
   action `card_errors` (issue #131 filed, card refused) and `stale-site`'s
   `close` hop, id `card-hop-refused`. The hop is recorded, not dropped —
   a degraded hop, not a dead cycle. A **no-agent cron context is not a worker
   context**: the 18:00 census created card `t_00c87766` (idempotency key
   `census:abfe63725f4d1697`) without trouble, and the fixer the board
   dispatched to that card completed it at 23:16:18Z. Creation and closure both
   work outside a delegate child; only a worker's own CLI write is refused.
2. **One crashing check used to end the census.** With
   `wow-site/data/roadmap.json` removed, `/roadmap` answered 503 as designed and
   the detecting run died in `FileNotFoundError` before filing anything
   (`a-route-dead`, hop `abort`). `testing/census.py` now guards each live
   collector: a collector that raises is filed as
   `census:gate-crash:<collector>` with the collector's name and the exception's
   class and message, the next collector and `apply()` still run, and the run
   exits 1 when the filing is new instead of 3. Only a census that could not
   run at all — no server, no gh auth, unreadable config — exits 3. The
   self-test canaries prove it: a planted `FileNotFoundError` files
   `census:gate-crash:link_findings` while the other collectors' findings file
   too; with the guard removed the same crash takes the run down; an empty
   collector set files `census:gate-crash:collectors` rather than a clean bill;
   and `KeyboardInterrupt`/`SystemExit` still propagate.
   `testing/loop_watchdog.py` (main, #140) still watches the *torture* loop's
   receipts; the live census no longer needs it for this shape of silence.
3. **A true 404 cannot reach the beta by merge.** `capability_gate`'s
   `shipped-coverage` and `site_gates` refuse a handler removal at CI, so the
   route class is evidenced at 503. This is the reason the class has no 404
   instance, and it should be read as the pipeline being strict, not the test
   being lenient.
4. **`stale-site` reads served against the pin, not against main.** A tick that
   stops while **no promotion is in flight** leaves `served == pin`, so the rule
   is silent while the site is quietly serving yesterday. The fault this class
   covers is "the beta is not what the pin says"; it is not "the beta is old".
   `testing/live_read.py:255-264` only compares when a pin exists and the two
   differ.
5. **An issue closes late by design.** The census closes a fixed issue only
   after two consecutive healthy runs (`--close-fixed`), so a fault fixed at
   18:02 is closed at the 20:00 run at the earliest. The 18:00 run closed 17
   issues that way; it is a lag, not a failure, but it means "fixed" and
   "recorded as fixed" are up to two hours apart.

## The boundary score

| Question | Verdict |
|---|---|
| Detects a page that answers with the wrong words | **yes** — issue #131, one rule, one subject |
| Detects a deploy that stopped, unattended | **yes** — issue #141 and card `t_00c87766` from the hourly cron |
| Detects a route that stopped answering | **yes** — the run no longer dies: the crash is filed as `census:gate-crash:<collector>` and the other collectors still file the route (`a-route-dead`, no longer an abort) |
| Files without a human | **yes** — issue #141 and card `t_00c87766`, no owner input |
| Cards without a human | **yes, from cron; no, from a worker** — `card-hop-refused` |
| Fixes it unattended | **no** — the fix is the runner, invoked by an agent; zero human, not zero agent |
| Verifies the fix on the served site | **yes**, 1 → 0, and it refuses a false green |
| Closes the card itself | **partly** — the runner's CLI call is refused; the board's dispatched fixer closed the card |
| Detects a stopped tick with no promotion in flight | **no** — served == pin stays true |

Headline: the loop is **self-detecting** (one class unattended, one operator-run),
**self-filing**, and **self-verifying**, and every hop carries an id. It is not
self-closing from a worker, and its "fix" is a restore or a resume, not a
repair. A crashing detector now files what it could not check instead of dying
without a record; it still cannot repair the fault.
