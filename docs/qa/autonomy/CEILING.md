# Where the loop stopped, and why

Written after planting a fault and driving the loop until it would not go
further. Every claim names a command, an issue, a card, a commit or a file.

## What was proved

- `route-answers`, `absence-words` and `stale-site` are on `origin/main` (`a54931d`, PR #130)
  and in the beta's served tree (promoted `a54931d`; the tick printed
  `serving a54931d21 (pin)`). A clean read is `0 finding(s)`.
- `absence-words` was planted in the served tree: a served data row named its
  table `None`, and `/timeline` drew 21 `<td>None</td>` cells. The standing
  census detected it and filed **issue #131** (`live:absence-words:/timeline`,
  fingerprint `cef4dd360d418074`).
- The runner restored the path from the pin
  (`git archive a54931d -- wow-timeline/data/timeline.json`) and the verifying
  read went from one finding to zero. `verify` also **refused while the fault was
  present**: the first verifying run passed because the runner compared
  `live:absence-words` with a rule that reports `absence-words`. That false green
  was a real defect in the runner, it is fixed, and the refusal is in the
  receipt.

## The three walls

1. **The card hop cannot run from this worker.** The census shells out to
   `hermes kanban create`, and this context is a delegate child:
   `kanban: delegate_task child contexts cannot mutate Kanban tasks via the CLI`.
   Detection and filing work; the board write is refused. A cron-invoked census
   runs outside that context, so the loop can card on its own schedule but not
   from a worker it did not dispatch.
2. **A missing projection ends the census instead of carding it.** With
   `wow-site/data/roadmap.json` removed, `/roadmap` answered 503 as designed and
   the live census ended in `FileNotFoundError` for that file before it could
   file anything. Detection is not total: one crashing check takes the run down.
   The loop has no `gate-crash` finding.
3. **A true 404 needs a unit reload this worker may not perform.** The unit's
   restart verb is refused here, so the route fault was planted as a route that
   *stops answering* (503) rather than answering 404, and the class is named
   `a-route-dead` to say what was shown. A handler removal that would 404 is also
   caught by CI (`capability_gate` `shipped-coverage`, `site_gates`), so it
   cannot reach the beta through a merge.

## The boundary score

| Question | Verdict |
|---|---|
| Detects a planted wrong-word cell and files it | **yes** — issue #131, one rule, one subject |
| Cards it without a human | **no** — the board CLI refuses this context |
| Fixes it unattended | **partly** — the restore is mechanical; deciding the path is wrong is the worker's |
| Verifies the fix on the served site | **yes**, and it now refuses a false green |
| Detects a route that stops answering | **yes** when the census survives the missing file; **no** when it does not |
| Detects a stopped deploy tick | rule on main, cycle not run: a promotion plus a paused job is the remaining test |
| Closes the card itself | **no** — the same board-CLI refusal |

Headline: the loop sees more than it did (routes, cells, pin), it files, and it
verifies. It cannot open or close its own card from a worker context, and one
crashing check can silence a whole run. Calling that "self-healing end to end"
would be a lie; it is self-detecting and self-verifying, human-gated at the
board.
