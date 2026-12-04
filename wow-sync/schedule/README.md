# schedule/ — what owns a cadence here, and what does not

`wow-sync/AGENTS.md` lists this directory as "refresh jobs and their cadence
notes". This file is that note. Nothing in this tree writes a crontab, installs
a systemd timer or starts a daemon: the schedule is installed by hand, and this
directory is where each recurring entry point is named.

## The one recurring entry point

| what | how it is scheduled | where |
|---|---|---|
| `router/scripts/wow_kb_refresh.py` | a Hermes cron job named `wow-kb-refresh`, created by the operator with `hermes cron create` | not installed by anything in this repo |

One job, two riders. When the KB swaps, the same run executes
`router/scripts/client_build_promote.py` (probe, staged read model, promote on
green) and `router/scripts/hotfix_sweep.py --if-due 3600` (the server's hotfix
cache, at most once an hour). Both own no schedule of their own; if the cron job
is not installed, neither runs.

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
was "refreshed hourly" while no such job existed anywhere.
