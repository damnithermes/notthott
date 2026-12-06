# The worker environment: client data, `Needs:`, and what a give-up keeps

A dispatched worker starts in a fresh workspace holding a checkout and nothing
else. Everything derived from the game client — the item table, the avatar
renders, the icon index — is build output, deliberately outside version control.
A card that needs it found out the hard way: `t_3141a5c8` spent its whole
iteration budget reading `no ItemSparse.csv and no usable client_items.sqlite3`
and gave up with nothing. This page is the mechanism that replaced the hard way.

Measured 2026-12-05 22:48 ET against `origin/main` at `ef0549b`.

## The mechanism: `NOTTHOTT_CLIENT_TABLES`

The chosen mechanism is an environment variable, not a symlink. The dispatcher
reads the board's `needs` map and exports it into every worker whose card
declares the need:

```
NOTTHOTT_CLIENT_TABLES=/…/wow-sync/databases/polestar/data/sources/client-tables
```

The value is the client-tables **root** — the directory holding one subdirectory
per build (`1.60.1.71139/`), the same shape the committed CI fixture has. The
readers that honour it resolve it where they already resolve `NOTTHOTT_HOME`:

| reader | what it resolves |
|---|---|
| `wow-sync/router/scripts/client_items.py` | the item table and its `--document` mode |
| `wow-site/icons.py` | the icon index |

A symlink was the other option in the card, and it was rejected on measurement,
not taste: the ignore rules under that data tree are per content
(`client-tables/*/*.sqlite3`, `*/icons/`, `*/source.json`), so a linked build
directory is an *untracked path* — it would appear in `git status`, ride into a
give-up's `wip/<card>` commit, and reach `portability.py` as a literal host path.
An environment variable leaves the checkout byte-identical to a fresh clone.

The other readers that touch this tree (`client_build_report.py`,
`hotfix_sweep.py` and the avatar look tables) still resolve from the checkout.
They are not on the item path this card's replay exercises, and each one is an
answer surface the skill-use gate charges a full proof block for; wiring them is
a follow-up, not a silent half-measure, and this list is the honest one.

### Where the board declares the provider

The board's `board.json` carries the map, so a second host points at its own
copy without a code change:

```json
"needs": {
  "client-tables": {
    "source": "/abs/path/to/wow-sync/databases/polestar/data/sources/client-tables",
    "env": "NOTTHOTT_CLIENT_TABLES"
  }
}
```

`source` must be absolute and must exist. `env` is optional: a need met another
way (a board-level default, a service) contributes no variable. A board without
a `needs` map, and a card without a `Needs:` line, behave exactly as before the
gate existed.

## The card contract: `Needs:`

`Needs:` is one line in the card body, additive to the six-line lane header:

```
Needs: client-tables
```

Comma or whitespace separated, `-` meaning none. A name is lower-case
`[a-z0-9][a-z0-9-]*`; anything else is refused as malformed rather than dropped,
because a card that asked for something unspellable did not ask for nothing.

Two checks read it, each answering its own question:

- **The dispatcher, before the claim.** The dispatcher's needs module resolves
  every declared need against the board's providers. An unmet need blocks the
  card with kind `capability` and a `needs_unavailable` event naming the need and
  what the board offered. No worker is spawned, so the card spends **zero**
  iteration budget. That refusal is the point of the whole mechanism: a missing
  directory used to surface as a traceback forty turns in.
- **`testing/card_contract.py --board`, on the host.** It asks the host's
  question — can this machine supply the build, from `NOTTHOTT_HOME` or the
  checkout the audit is reading? — and reports `needs-unavailable` by name.

### Resolving it in a workspace

`testing/worker_env_gate.py` is the pre-flight a human or a script runs:

```
python3 testing/worker_env_gate.py --card t_3141a5c8
python3 testing/worker_env_gate.py --body-file card.md --workspace /path/to/ws --json
python3 testing/worker_env_gate.py --host
python3 testing/worker_env_gate.py --self-test
```

The search order is the mechanism's promise, in this order:

1. `NOTTHOTT_CLIENT_TABLES` (what the dispatcher exports)
2. the workspace's own checkout, and the same path under `<workspace>/repo/`
3. `NOTTHOTT_HOME`'s checkout
4. the checkout holding this script

`--host` asks the narrower question the board audit needs: the exported variable
when it is set, then `NOTTHOTT_HOME`, else the checkout. It never reads a
workspace.

A build directory counts only when it carries all four artefacts a reader
expects: `client_items.sqlite3`, `avatars/`, `icons/`, `source.json`. A
directory with the right name and no content is a named gap
(`client_table_unavailable`) with what each candidate lacked — never an empty
answer. Exit 0 means every declared need resolved; exit 1 is the named gap;
exit 2 is usage, an unknown need or a failed replay.

## CI is unchanged

CI never receives the host's tables. The committed fixture
`testing/fixtures/client-build/read/` stays the source of truth for every gate
that renders a page, and the host's client-tables build directory is not in the
fixture path and is not committed. The new CI step runs
`python3 testing/worker_env_gate.py --self-test`: planted cases only, no live
data, in the same style as `testing/card_contract.py --self-test` beside it. Its
`--replay` fixture is derived by hand from the committed read fixture, so a
change in what counts as a usable build turns the replay red.

## What a give-up keeps

When a card exhausts its iteration or runtime budget, the dispatcher does not
leave it as an ambiguous dirty workspace, and nothing reverts the workspace to
clean. Before the card is parked, the salvage commits everything the worker left
— tracked edits and untracked files, ignored build output excluded — to
`refs/heads/wip/<card>` and writes the branch and commit into the card's
result:

```
gave up after N attempt(s); partial work preserved on wip/t_e34409b7 (abc123def456)
```

The salvage never reverts, never checks out and never touches a file: it stages,
creates a commit object, and points the ref at it, so the worktree stays exactly
as the worker left it. `git show wip/<card>` is then the answer to "what did that
card get done?", instead of an archaeology dig through a scratch directory.

## Verifying the whole thing on this host

```
python3 testing/worker_env_gate.py --self-test
python3 testing/worker_env_gate.py --replay testing/fixtures/worker-env/expected.json
python3 testing/card_contract.py --self-test
python3 wow-sync/router/scripts/client_items.py --self-test
python3 wow-sync/router/scripts/client_items.py --check-bindings
python3 wow-sync/router/scripts/client_items.py --replay testing/fixtures/client-items/expected.json
```

The honest end-to-end check is the replay that started this. In a fresh worktree
with nothing exported, `client_items.py --id 271669 --document` refuses with the
old message; with `NOTTHOTT_CLIENT_TABLES` naming the host's root, the same call
answers the item (`"name": "Thendal Warrior's Shirt"`, build `1.60.1.71139`). The
variable is the entire difference between the two runs.
