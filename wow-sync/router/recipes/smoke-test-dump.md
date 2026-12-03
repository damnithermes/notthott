# recipe: smoke-test a new HermesAddon.lua dump

Use before importing any new dump, especially one with a character never seen
before. The smoke test runs the importer in `--dry-run` mode and checks the
plan; it writes nothing.

## Why a pinned cheap subagent

The test is mechanical (run one command, parse JSON, assert), so it runs on the
cheap tier while the parent keeps its context. Pin the child model explicitly —
never rely on inheritance.

```bash
hermes config set delegation.provider nous
hermes config set delegation.model "upstage/solar-mini4:free"
# ... spawn the child ...
hermes config unset delegation.provider
hermes config unset delegation.model
```

Verify the child actually used the model: the child's `agent.turn_context` line
in `~/.hermes/logs/agent.log` must say `model=upstage/solar-mini4:free
provider=nous platform=subagent`. A dispatch success is not model proof.

## Parent pre-flight

```bash
wow-sync/router/scripts/wow_character_sync.py --dump <dump> --force --dry-run
```

Expected: `ok: true`, one entry per character, every `checks[].ok` true,
`mode` is `new`/`updated`/`unchanged`. Dry-run must not create folders (a stray
folder means the dry-run guard regressed).

## Child task (exact wording)

Goal: run only the dry-run command above, parse its JSON, assert (a) `ok` is
true, (b) the character count matches expectations, (c) every `checks[].ok` is
true, (d) report each slug with mode and resolved/completed. Context: no edits,
no other commands, no writes under `wow-character/`; report failures verbatim.

## Real import (parent only)

After the child reports PASS and the parent re-checks the manifest:

```bash
wow-sync/router/scripts/wow_character_sync.py --dump <dump>
```

Then confirm the new folder, `.lastsynced`, `.unresolved-quests`, and the
rendered `router/char-state-into-polestar-spf.md`. Nothing is done until the
parent has seen the real files.

## Pitfall: hash gate hides missing characters

`state/hermesaddon-last-hash` short-circuits on the dump hash alone. If a
character folder was deleted after a previous import of the same dump, a real
import without `--force` prints `unchanged` and exits 0, leaving the folder
gone. Delete or re-import a folder, always pass `--force`; treat a bare
`unchanged` on a dump known to be new as a failure.
