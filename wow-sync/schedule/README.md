# schedule/ — what owns a cadence here, and what does not

`wow-sync/AGENTS.md` lists this directory as "refresh jobs and their cadence
notes". This file is that note, plus the unit files and the cron adapter that
keep the host-local half of it alive.

## The recurring entry points

| what | how it is scheduled | where to look |
|---|---|---|
| `router/scripts/wow_kb_refresh.py`, with `client_build_promote.py` riding the same run | a Hermes cron job named `wow-kb-refresh`, created by the operator with `hermes cron create` | `hermes cron list` — **not installed on this host** (2026-12-04: *No scheduled jobs*) |
| `router/scripts/hotfix_sweep.py --if-due 3600` | `hotfix-sweep.timer` → `hotfix-sweep.service`, in this directory | `systemctl --user list-timers hotfix-sweep.timer` |
| `testing/census.py --live --file-issues --close-fixed` | the Hermes cron job `notthott census (hourly, live)`, created by the operator with `hermes cron create`; the script is `notthott_census.py` in this directory, installed into `~/.hermes/scripts/` | `hermes cron list` |

This file used to describe the first two rows as one job with two riders. Both
halves were wrong: the cron job was never installed here, and
`wow_kb_refresh.py` never called `hotfix_sweep.py`. The sweep is not wired into
that job now either — it has its own unit, because the read is host-local (the
client install and its `DBCache.bin`, no network) and a unit file in the repo
is reviewable in a diff, where a `hermes cron` entry lives in `~/.hermes` and
is not.

## Installing the timer

```sh
mkdir -p ~/.config/systemd/user
install -m 0644 wow-sync/schedule/hotfix-sweep.service \
                   wow-sync/schedule/hotfix-sweep.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now hotfix-sweep.timer
systemctl --user list-timers hotfix-sweep.timer
```

A user timer only runs while the user has a session unless lingering is on.
`loginctl enable-linger ian` makes it run without one; this host already has
`Linger=yes`.

## Installing the census adapter

```sh
install -m 0755 wow-sync/schedule/notthott_census.py ~/.hermes/scripts/notthott_census.py
```

`hermes cron create --script` takes a bare filename relative to
`~/.hermes/scripts/` and rejects an absolute path, so the cron job runs the
installed copy; this directory holds the source, and a rebuilt host installs
from here instead of rediscovering why the wrapper exists. The adapter's whole
job is the exit vocabulary: the census exits 1 when a run files findings, and
filing is the census doing its job, but the scheduler records any non-zero
exit as a failed job and `testing/loop_watchdog.py` reads a non-ok status as
`job-failed` — a host that registers the job without the adapter pages the
owner on every hour the census files (#418). The translation is one line
(`0 if done.returncode == 1 else done.returncode`); everything else passes
through, so a usage error (2) or a census that could not run (3) still fails
the job. `test_notthott_census.py` stubs the census's exits to prove it:

```sh
python3 wow-sync/schedule/test_notthott_census.py
```

## The cadence is the script's, not the timer's

The timer wakes the sweep once an hour. `--if-due 3600` and
`wow-sync/state/hotfix-sweep-due.json` decide whether that wake does any work,
so a manual `systemctl --user start hotfix-sweep.service` inside the window
declines out loud and exits 0:

```
hotfix sweep: skipped not-due: last run 3s ago, window 3600s (/…/hotfix-sweep-due.json)
```

One stamped read an hour, never a busy loop.

## What the first run found on this host

**Cache absent.** The sweep looks for
`wow-client/_forever_/Cache/ADB/enUS/DBCache.bin`; the client has no `ADB`
directory at all:

- `wow-client/_forever_/Cache/` holds `WDB/enUS/*.wdb` (quest, creature, npc,
  gameobject, pagetext, petition) and nothing else. That is the client's own
  world cache, not the server's hotfix layer.
- There is no `forge` binary on `PATH` either, so a cache that appeared
  tomorrow would still not be readable until that is installed.

The run says so by name and exits 20:

```
hotfix sweep: skipped cache-absent: no DBCache.bin at …/wow-client/_forever_/Cache/ADB/enUS/DBCache.bin
```

Only a run that actually read something stamps `hotfix-sweep-due.json`, so the
absent-cache run stamps nothing and the next tick retries rather than waiting
out an hour over a cache that is still missing. `wow-sync/databases/hotfix/`
does not exist until a real sweep writes into it.

The unit is therefore *failed*, not green, while the cache is absent — it exits
20, and `SuccessExitStatus=10` covers only a run that wrote findings. That red
is the signal, not a bug to be silenced: it is also the answer to "does Forever
ship a hotfix layer on this install" — not yet, and the journal line names the
path it looked for.

## What has no cadence

- **The about portrait.** `router/scripts/character_render.py` refreshes
  `wow-sync/databases/character-renders/<slug>.png` and its sidecar, and its
  only caller is `router/scripts/wow_character_sync.py` (the `--armory` import).
  It runs when a character is imported, not on a timer. `/about` therefore
  states the sidecar's own `fetched_at` stamp rather than an interval.
- **Character state.** Same command, same trigger: an importer run, a dump
  upload, or an armory import.
- **The read model.** `wow_read_build.py` runs from the promote path and from a
  recipe, never from a clock of its own.

## The rule this file exists for

A sentence that states a cadence has to name the job that keeps it, in this
directory. A cadence claim with no job behind it is a promise to a visitor that
nothing on this host will keep — that is how `/about` came to say the portrait
was "refreshed hourly" while no such job existed anywhere. The same claim about
the hotfix sweep survived in this file for the same reason: it named a rider
that nobody had written.
