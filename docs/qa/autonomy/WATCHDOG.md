# The loop watchdog: a contract for four silences and the jobs beside them

This is the contract the implementation follows. It was adjudicated by `agy` before
the module existed, refused on five points, and revised; the ruling log is at the
end of this document, including what was rejected and why.

## 1. The problem, stated as a measurement

`~/.hermes/cron/output/torture/` before the first scheduled run was an empty
directory. A loop that had never run, a loop that had run all night and a loop
whose scheduler had died all looked the same, because nothing writes nothing.

Four distinct failures produce that one identical silence:

| Failure | What the owner saw |
|---|---|
| the scheduler stopped ticking | no output |
| the worker stopped running (the job fires, the script writes nothing) | no output |
| the detector went blind (the run completes, reads nothing, reports a clean run) | no output, or a green-looking number |
| the alert channel died (`hermes send` cannot deliver) | no output |

The same silence covers the jobs that are not the torture tick — the AH snapshot
sync, the deploy tick, the census and the merge path — and a receipt for the
torture run cannot see any of them. A census that stopped is the worst case,
because the census is what notices a stale site; a deploy tick that stopped is
caught only by the census's own freshness read, and by nothing at all if the
census is the thing that died. §4b extends the contract to them.

A fifth, subtler failure is the reason this is not only a liveness check: **a run
that is too healthy**. The baseline is 4 answered of 72 probes. A run reporting
72/72 is not good news; it is a corpus or classifier change nobody declared.

## 2. The receipt is the unit of evidence

Every scheduled run writes one receipt, whether it found anything or not, whether
the site answered or not:

```json
{
  "schema": "loop-receipt/1",
  "run_at": "2026-12-05T22:33:52+00:00",
  "finished_at": "2026-12-05T22:34:09+00:00",
  "probes_attempted": 63,
  "probes_expected": 63,
  "outcomes": {"refused": 58, "answered": 4, "searched": 1},
  "exit_code": 0,
  "corpus_sha256": "76177e514d509e96…",
  "base": "http://10.0.1.104:8080",
  "canary": {"state": "present", "present": true, "canaries": [
    {"id": "canary-slot-missing", "canary": true, "state": "present",
     "expected_defect": "ask:leveling#slot-missing:level",
     "observed_defect": "ask:leveling#slot-missing:level",
     "outcome": "refused", "status": 200}
  ]}
}
```

`probes_attempted` counts probes the door actually answered (status ≠ 0);
`probes_expected` is the corpus length. A run that attempts 0 of 63 is not a
quiet run, and this field is the only thing that tells it apart from a run that
attempted 63 and answered 4.

The receipt is written **before** the script exits, including the paths that mean
"the site did not answer". A crash leaves `finished_at` absent or earlier than
`run_at`; the watchdog treats that as an incomplete receipt — evidence that a run
started, not that one finished — and names it `dead-worker`.

### Freshness, as a formula rather than a ratio

`stale_after = max(1.5 × cadence, cadence + run_duration + grace)`, where
`run_duration` is measured from the newest receipt (`finished_at − run_at`) and
`grace` is 600 s. At the hourly cadence with tonight's 17-second run that is
`max(90 min, 70 min) = 90 min`, which is the acceptance bound; at a shorter
cadence or a larger corpus the second term grows and the first stops deciding.
Measuring from `run_at` with a bare `1.5 × cadence` is wrong for both reasons.

## 3. The canaries are real probes of named classifier branches

Each canary is a synthetic line sent to the **deployed `/ask` door**, the same door
the 63 real questions use, classified by the same `outcome_of()` and `defects_of()`
code the corpus uses. It is not a unit test of the classifier.

| id | line | expected defect | the branch it pins |
|---|---|---|---|
| `canary-slot-missing` | `what next` | `ask:leveling#slot-missing:level` | `SLOT_MISSING` — the door names the capability and the missing slot (in the ledger today, 4 sightings) |
| `canary-ambiguous` | `zzqx canary 0000` | `ask:multi#ambiguous` | `AMBIGUOUS` — the door says the line fits more than one answer |

The first draft used a line whose expected defect was
`ask:unrouted#unreadable`. `agy` refused it, correctly: that key is the *catch-all
fallback* in `refusal_key()`, so a broken slot or ambiguity parser would fall
through to it and the canary would still pass while the classifier was broken.
Both canaries above assert a key only one branch can produce. A canary asserts
the classifier's **branch identity**: the expected defect is what this line must
be classified as, not a claim that the door is wrong to say it.

The four outcomes, and the precedence between them, because conflating them is
the bug this exists to prevent:

- every canary unreachable (`status == 0`) → **`dead-worker`**: the detector is
  not blind, it had nothing to read.
- a response arrived and a canary's expected defect is absent → **`blind-detector`**.
  A missing defect outranks a canary that did not reach the door: the response
  that *did* arrive is the evidence, and it says the classifier is blind.
- some canaries unanswered and the rest present (no defect missing) → **`dead-worker`**:
  a transport flake, not blindness, and a person sent to chase a classifier bug
  would be chasing nothing.
- the canary lines are answered → **`canary-retired`**: the classifier legitimately
  moved, and the canary must be re-baselined. A watchdog that keeps calling this
  blindness is muted within a week.

The canary check runs only on a complete, fully-attempted run with nothing
bigger already named: a run that read nothing has no responses to judge a canary
against, and one cause gets one name.

## 4. Who watches the watcher

The watchdog is a separate systemd `--user` timer with `Persistent=true`, outside
`hermes cron` and outside the tick's own process, so a dead gateway cannot also
silence its alarm.

### The scheduler oracle

`~/.hermes/cron/ticker_heartbeat` (bytes `<epoch.microseconds> <pid>`) is the
primary read, with `~/.hermes/state/gateway.heartbeat` (JSON, `pid` +
`updated_at`) filling whatever the first one lacks, and a `kill(pid, 0)` liveness
check on whatever pid those two produce. `hermes cron status` may only *add* a
pid or an age the files do not carry; its prose never vetoes a live heartbeat,
because a fresh heartbeat with a live pid is stronger evidence than a line of
formatted text. A pid that is not an integer is not a pid.

### The findings, mutually exclusive by construction

| Name | Condition |
|---|---|
| `dead-scheduler` | no heartbeat readable, no pid, the pid is not running, or the heartbeat is older than 300 s |
| `dead-worker` | no receipt at all; a receipt without a usable `finished_at`; a stale receipt **while the scheduler is alive**; **fewer probes attempted than the corpus holds** (0 attempts or a cut-short run); or a canary that did not reach the door |
| `blind-detector` | the corpus holds 0 probes; a canary response arrived without its expected defect; or the baseline is unreadable and nothing bigger is wrong |
| `dead-alert-channel` | no channel-test record, the newest is older than 8 days, or the newest says delivery failed |
| `canary-retired` | the canary lines came back answered |
| `suspicious-health` | a **complete, fully-attempted** run **whose canary is present** and whose answered rate exceeds `3 × baseline + 10 points`, an outcome class other than `answered` moves past `max(3 × baseline, baseline + 5)`, the corpus byte hash differs from the baseline, or the corpus row count changed |
| `job-failed` | a job's `last_status` is not `ok` — regardless of how fresh its stamp is. A job that fails every tick looks exactly like a healthy one to an age-only check, so the status is read on its own; a job with no recorded status is not named by this finding — the silence rule names it `job-silent` when its stamp is missing or old, which is the case where "not seen" matters |
| `job-silent` | one of the jobs beside the loop is absent from `jobs.json`, is `enabled: false`, has no readable `last_run_at`, or its stamp is older than `max(1.5 × cadence, cadence + 600 s)` |

Zero or too-few probes is `dead-worker` **only**, and a run cut short is the
worker, not the detector: the tick never passes `--limit`, so fewer probes than
the corpus holds means the run was interrupted. A receipt that never finished
short-circuits the detector and health checks entirely: it is evidence that a run
started, and nothing more. `suspicious-health` needs a *sighted* canary, because a
run whose canary is missing or retired already has its name and the health rule
would only duplicate it under a second one. And a stale receipt is the worker's
fault only while the scheduler is alive to have fired it; with a dead scheduler
the cause is the scheduler, and one cause gets one name.

### 4b. The jobs that are not the torture tick

`~/.hermes/cron/jobs.json` is the scheduler's own bookkeeping, and it is the only
source this check reads. Every job row carries `id`, `script`, `enabled`,
`last_run_at` and `last_status`, written by the ticker; nothing here asks an agent
whether a job ran.

| job | script | cadence | silence at |
|---|---|---|---|
| AH snapshot sync | `wow_ah_sync.py` | 60 min | 90 min |
| notthott deploy | `notthott-deploy.sh` | 15 min | 25 min |
| notthott census | `notthott_census.py` | 60 min | 90 min |
| notthott land | `notthott-land.sh` (execs `testing/land.py`) | 15 min | 25 min |
| notthott queue watchdog | `notthott-queue-watchdog.sh` | 15 min | 25 min |

The table names scripts, not ids, because the script is the identity. A fleet
recreate hands every job a new id; an id copied into this document or into the
watchdog's `JOB_SPECS` goes stale at that moment and names a healthy host
absent. Read the live id from `hermes cron list` (or `~/.hermes/cron/jobs.json`)
when you need to grep one run or quote an alert; the matching itself uses the
`script` field, with the job's name prefix as the fallback for a wrapper that
renames its script. A job found by neither its script nor its name prefix is
named absent. A paused job (`enabled: false`) is named too: a census nobody runs
is a census that is not noticing a stale site, whatever the reason.

The lander is the fifth row. Its job is registered as the wrapper
`notthott-land.sh`, which execs `testing/land.py`; the spec carries the cadence
(15 min, one landing per tick) so the same rule applies. A wrapper whose script
name differs from the spec is still found by its `notthott land` name prefix —
that fallback exists so a wrapper rename cannot blind the check.

Two faults, two names. `job-failed` is for a job that ran and did not end `ok`:
its stamp is fresh, so an age-only check would call it healthy. It is read on its
own and does not wait for age — an hourly job that fails every tick must alert
within the hour, not after a missed tick. `job-silent` is for a job that did not
run: absent, paused, no readable stamp, or older than the bound. A job that is
both old and failed gets both, because both are true and each has its own fix.
Neither suppresses the other; both are suppressed by `dead-scheduler`, which has
already explained every stale stamp and every run that did not happen.

The census is the one job whose healthy vocabulary includes filing:
`testing/census.py` exits 1 when a run files findings, and filing is the census
doing its job. The scheduler records any non-zero exit as a failed job, so the
in-tree adapter `wow-sync/schedule/notthott_census.py` — the script this table
names, installed from the tree into `~/.hermes/scripts/` — translates that 1 to
0 before the scheduler sees it; only exit 2 (usage) and 3 (could not run) reach
`job-failed`. A rebuilt host that registers the census job without the adapter
pages the owner on every hour the census files: the adapter is part of the tree
precisely so the rebuild installs it, and `wow-sync/schedule/README.md` holds
the install line and the stubbed-exit test.

The bound is the same formula as §2 with no run duration to add —
`max(1.5 × cadence, cadence + 600 s)` — so the deploy's two missed ticks are 25
minutes and the hourly jobs' one missed tick plus its grace is 90 minutes. The
`job-silent` finding is one per job, with the job name, its live id when the
scheduler has one (the script otherwise), the age, its last status and the limit
in the detail. `job-failed` has no bound: it fires on the status, not the clock.
Both findings carry a `key` naming the spec (`job-silent|census`), not the id,
so a recreate does not read as a new condition and page the owner for the host
they just rebuilt.

`--dry-run` prints the per-job ages it read (`jobs: AH snapshot sync 43m, …`), so
the observation can be quoted rather than described. `--jobs-file` overrides the
path, which is how the planted cases are run through the real CLI.


### Precedence, stated once

Files first, CLI last, and each source only fills what the one before it lacks:
`ticker_heartbeat` → `gateway.heartbeat` → `hermes cron status`. A line of
`hermes cron status` prose can therefore never veto a live heartbeat file, while
a host whose heartbeat files are both missing still gets its pid and heartbeat
age from the CLI — and a host where all three are silent gets `dead-scheduler`.

### The channel test, and the honest limit

Weekly, the watchdog sends `watchdog: channel test, last receipt <ts>` through
`hermes send --to telegram` — the same path every cron job delivers on — and
appends the record to `channel-tests.jsonl`:

```json
{"at": "2026-12-05T22:50:00+00:00", "delivered": true, "exit_code": 0,
 "detail": "", "last_receipt_at": "2026-12-05T22:33:52+00:00",
 "message": "watchdog: channel test, last receipt 2026-12-05T22:33:52+00:00"}
```

What that proves is that the bot accepted the message from this host. It does not
prove a human read it, and it cannot: a same-host check cannot observe the far end
of a channel. The absence of the weekly message inside eight days is
`dead-alert-channel`, and since that finding's own channel is the dead one, the
alert is written to the journal (`stderr`, captured by systemd), to
`undelivered.jsonl`, and the unit exits non-zero so `systemctl --user status`
shows it failed. That is the last line of defence on one machine.

### The baseline is data, and it is committed

`docs/qa/autonomy/receipts/watchdog/baseline.json` holds the measured baseline
(`schema`, `captured_at`, `source`, `corpus_sha256`, `probes_expected`,
`outcomes`, `pass_rate`, `canaries`). It is written by hand from a real run, never
dumped from the watchdog's own output — a dump would bless whatever the tool does
today. A deliberate fix that moves the numbers re-writes the baseline in the same
change; an undeclared move is what `suspicious-health` is for. The threshold is
`3 × baseline + 10 points` (≈ 29% answered tonight), so a legitimate fix of one
class cannot trip it and 63/63 can.

Debounce: one alert per `(finding, detail)` signature per 6 hours, state kept
outside the repository. A watchdog that repeats itself hourly is one that gets
muted.

### Installing it

The units are committed at `docs/qa/autonomy/systemd/` and copied, not linked, so
a removed unit is visible instead of silently dangling.

The service runs from a **dedicated worktree pinned to origin/main**, not from the
primary checkout, because the primary checkout is often sitting on some branch
and an alarm that runs whatever branch is checked out can be switched off by
accident. The unit's own `ExecStartPre` fetches and resets that worktree to
origin/main on every tick (`git -C ~/notthott-main reset --hard origin/main`,
the same origin/main the tick itself extracts from), so the watchdog and the loop
it watches run the same commit. A fetch failure is tolerated on purpose: the
assess still runs against the tree it has.

```bash
git -C ~/notthott worktree add -q --detach ~/notthott-main origin/main
mkdir -p ~/.config/systemd/user
cp ~/notthott-main/docs/qa/autonomy/systemd/notthott-loop-watchdog.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now notthott-loop-watchdog.timer
systemctl --user list-timers notthott-loop-watchdog.timer   # NEXT/LAST, not a guess
systemctl --user status notthott-loop-watchdog.service      # last assess, failures
```

`Linger=yes` on the account is what keeps the timer alive with no login session;
without it the timer stops when the last session closes. Verify on the host, not
from memory: `loginctl show-user "$USER" --property=Linger`.

Before enabling, one manual pass makes the first alert honest rather than a
missing-receipt alarm: run the tick once (`bash
~/.hermes/scripts/notthott-torture-tick.sh`) so a receipt exists, then
`python3 testing/loop_watchdog.py --channel-test` so the channel record exists,
then `python3 testing/loop_watchdog.py --dry-run` must print `healthy`.

## 5. `/pulse` reads the receipt, and this card does not build it

`/pulse` is owned by `t_d719d13e` (*site: /pulse — the loop's own record*), which
is in triage and owns the export script, the generated `loop.json` artefact and
the page renderer. This card does not touch any of them. The exact integration
point, fixed here so the page and this watchdog cannot drift:

- the watchdog writes `~/.hermes/cron/output/torture/last-receipt.json` (and one
  `receipt-<utc>.json` per run) — the receipt schema in §2;
- that card's export reads the file and copies
  `{run_at, finished_at, probes_attempted, probes_expected, outcomes, canary.state}`
  into its generated artefact under the `last_receipt` key (the artefact sits in
  `wow-site/data/`, beside `world.json`, and is committed with a `generated_at`);
- the page renders one line: `last receipt <run_at> · <canary.state> · <answered>/<probes_expected> answered`.

The page needs nothing from this module at build time and the watchdog needs
nothing from the page: the receipt file is the seam. `probes_attempted` and
`canary.state` are the two fields the page must not omit — a run count without
them shows activity, not sight. When that card lands, this section is updated
from "the seam" to "the rendered line".

## 6. What this cannot see

Same host. A dead host, a dead network, a dead Telegram bot account, and a
`hermes send` that lies all defeat this watchdog, and no amount of cleverness on
one machine changes that. The job check adds one more same-host limit: it trusts
`jobs.json` to be the ticker's honest bookkeeping, so a scheduler that advances a
stamp without running the script is a scheduler this watchdog cannot catch — the
same class of lie as a `hermes send` that reports success.

The off-host dead-man ping is the external check, and it is in scope for the one
thing it can prove: on a clean run the assess half sends one GET to
`WATCHDOG_DEADMAN_URL`, with a two-second bound, and the machine off-host alarms
when the pings stop. An unset variable means no ping and is never a failure — the
watchdog is complete without it, and the owner chooses to run without the off-host
alarm. A run with findings does not ping, because it is already reporting; a
`--dry-run` does not ping, because a look is not an assessment. The ping is a
single GET with no redirect followed, it never raises, and a failed ping is a
journal line, not a finding — a wrong URL must not take down the watchdog that is
meant to report it.

What it still cannot see: whether the far end accepts and checks the ping (a
dead-man service that swallows the GET is a false all-clear), whether the
watchdog's own decisions are right (a silent code bug is still a silent code
bug), and any of the same-host lies above. The ping reports that this host ran a
clean assessment; it does not make the assessment true.

## 7. Decisions agy ruled on

The five decisions, and the verdict taken:

1. **Four failure modes, four names** — refused as written because the predicates
   overlapped on `status == 0` and on an answered canary. Fixed: the table in §4 is
   exclusive, and zero probes is one name.
2. **The canary's expected defect** — refused: `ask:unrouted#unreadable` is the
   catch-all fallback, so a broken parser passes. Fixed: two branch-precise
   canaries, §3.
3. **The freshness bound** — refused as a bare `1.5 × cadence`: it breaks at a
   shorter cadence or a larger corpus. Fixed: the formula in §2, which reduces to
   90 minutes at the hourly cadence the acceptance criterion names.
4. **Suspiciously good health** — partly refused: zero-probe runs belong to
   `blind-detector`, and a drift rule with no baseline schema fires on legitimate
   fixes. Fixed: zero probes is `dead-worker`, the baseline is a committed
   schema-carrying fixture, and the threshold is 3 × + 10 points.
5. **The scheduler oracle** — refused: `hermes cron status` prose is the wrong
   source. Fixed: the heartbeat files, §4.

### Ruling log

```
question:    Does this watchdog contract distinguish four silences, with every
             name firing on evidence a script reads rather than prose a person
             interprets?
evidence:    docs/qa/autonomy/WATCHDOG.md (draft, sha256 2a76839736a3a3d5…)
             + the baseline receipt (run a2b94f9a49e25ad3) + the live canary
             probes + both heartbeat files, inlined, 11,466 B
model:       agy 1.5.25, gemini-4-neon-high, --mode plan
verdict:     refuse — "Section 4 scrapes `hermes cron status` prose instead of the
             heartbeat state files, overlaps `dead-worker`/`blind-detector`/
             `suspicious-health`/`canary-retired` predicates on `status == 0` and
             `answered` canaries, relies on the catch-all `ask:unrouted#unreadable`
             fallback key, and leaves the channel-test and baseline schemas
             undefined."
accepted:    all five points above; also its note that the document numbered five
             decisions as six.
rejected:    nothing — every point was checkable against the files it cited.
outcome:     the contract above; `python3 testing/loop_watchdog.py --self-test`
             names each silence from a planted input, and the replay fixture at
             `docs/qa/autonomy/receipts/watchdog/replay.json` judges the same
             scenarios from checked-in bytes.
```
