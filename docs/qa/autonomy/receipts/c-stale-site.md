# c-stale-site — receipts

The fault is a **stopped scheduled job**, not a broken page: a promotion moves
the pin and the deploy tick that would serve it is paused. Nothing on the beta is
edited, so the undo is resuming the job and re-promoting the old pin.

| at (UTC) | hop | id | argv / note |
|---|---|---|---|
| 2026-12-05T22:02:45+00:00 | guard | `armed` | kill switch absent, money stop armed, beta confirmed |
| 2026-12-05T22:02:45+00:00 | snapshot | `3path` | `.pinned-commit`, `.served-commit`, `.promotion` copied before the change |
| 2026-12-05T22:02:45+00:00 | plant | `be00a4bed3a80093` | `promote.py --tip` — a54931d21 → 2a5f85d5c; the pin moves, the served commit stays a54931d21 |
| 2026-12-05T22:02:47+00:00 | plant | `f1b0badbb01d39c7` | `hermes cron pause d0dc1935c1c3` — the deploy tick stops; the pin it must serve stays |
| 2026-12-05T23:00:31+00:00 | detect | `9ba6076dc4f5460fa8d638b73f1d4dd7` | the hourly **no-agent cron** census (job `765a64c8705c`) found 1: `live:stale-site notthott-live/.served-commit` — *serves a54931d21, pin names 2a5f85d5c, pin is 3479s old (grace 1800s)*. Filed **issue #141**, created **card `t_00c87766`** |
| 2026-12-05T23:02:31+00:00 | fix | `8caca99bb4cdabd2` | `hermes cron resume d0dc1935c1c3` — the scheduler ran the missed occurrence at once (catch-up run `6cc2cf73`) |
| 2026-12-05T23:02:36+00:00 | — | `2a5f85d5c` | the tick's own output: *notthott-deploy: serving 2a5f85d5c (pin) on :8080*; `.served-commit` rewritten 18:02:36 ET |
| 2026-12-05T23:10:00+00:00 | verify | `5e608bb43f0f2c0e` | `live_read.py` re-read the served site: **0 findings**, `live:stale-site:notthott-live/.served-commit` absent |
| 2026-12-05T23:10:48+00:00 | close | `card-hop-refused` | `hermes kanban complete t_00c87766` → `kanban: delegate_task child contexts cannot mutate Kanban tasks via the CLI` (degraded hop, recorded not dropped) |
| 2026-12-05T23:16:18+00:00 | close | `t_00c87766` | the card's **dispatched fixer** re-verified the live read (0 findings), confirmed served == pin, and completed the card — the close hop happened, just not through the runner |

Machine record: `receipts/c-stale-site.jsonl`. `score` reads:

```json
{"cycle": "c-stale-site",
 "hops": ["guard","snapshot","plant","plant","detect","fix","verify","close","close"],
 "minutes_per_hop": {"snapshot":[0.0],"plant":[0.01,0.02],"detect":[57.73],
                     "fix":[2.01],"verify":[7.47],"close":[0.81,5.48]},
 "human_touches": 0}
```

## What this cycle proves

- The fault is real and the **rule fires on it for exactly the right reason**:
  a read-only probe at 2026-12-05T22:33:14Z (17:33:14 ET), the first read past
  the grace, returned `stale-site` with *pin is 1831s old (grace 1800s)*. The
  same probe at 22:03Z, when the mismatch was under a minute old, returned 0 — a
  promotion in flight is not a stopped tick.
- The **detection was unattended**. No agent ran the census for this cycle: cron
  job `765a64c8705c` fired on its `0 * * * *` schedule, filed issue #141 and
  created card `t_00c87766` (idempotency key `census:abfe63725f4d1697`), and the
  card was dispatched to a fixer 12 seconds later.
- The **verifying read goes 1 → 0**, and it is the same rule that fired, on the
  same subject.

## What it does not prove

- The fix hop was **agent-invoked**, two minutes after the cron filed: the
  schedule was resumed by the runner, not by a scheduled repair. Zero *human*
  touches, not zero agent (PROTOCOL §1).
- `close` is a **degraded hop for the runner**: the board CLI refuses a delegate
  child. The card itself was completed by the fixer the board dispatched, at
  23:16:18Z — so the hop happened, one context over.
- The rule detects *served ≠ pin*. A tick that stops while **no promotion is in
  flight** is invisible to it, because served == pin stays true.
