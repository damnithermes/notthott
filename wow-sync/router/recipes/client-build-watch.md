# recipe: detect a new client build, report it, promote only on green

Build detection costs one unauthenticated GET. This host never re-downloads the
49 GB client to answer "is there a new build":

```bash
cd ~/notthott
python3 wow-sync/router/scripts/client_build_probe.py --verbose
```

`https://us.version.battle.net/v2/products/wowf/versions` returns a typed,
pipe-delimited body with a `## seqn = <n>` line that moves on every manifest
revision, one row per region, and the BuildConfig / CDNConfig hashes. On
2026-12-04 that row is `71139`, `1.60.1.71139`, seqn 4173199, `KeyRing` empty.

## The three commands

| command | job | exit |
|---|---|---|
| `client_build_probe.py` | fetch, compare the build id to the stamp, archive | 0 unchanged, 10 changed, 20 unreachable |
| `client_build_report.py` | diff two export directories into a change report | 0 promotable, 10 gap, 20 unreadable |
| `client_build_promote.py` | probe → report → staged read model → gates → promote | 0 unchanged/promoted, 10 gap, 20 unreachable |

```bash
# the watcher, as the tick runs it (silent when the served build is current)
python3 wow-sync/router/scripts/client_build_promote.py

# what it would do, without rebuilding or promoting
python3 wow-sync/router/scripts/client_build_promote.py --dry-run

# replay a recorded body (CI, and the acceptance cases: no network)
python3 wow-sync/router/scripts/client_build_probe.py \
  --response testing/fixtures/client-build/versions-71139.txt --stamped 71139
```

Cadence: the `wow-kb-refresh` job calls the watcher after its KB swap, so the
tick that moves the knowledge base to the new build can promote in the same
pass. There is no second scheduler. Each script has `--self-test`.

## What is archived, per build

`wow-sync/databases/client-builds/<build>/`:

- `versions.txt` — the raw response body, byte for byte;
- `build-config.txt`, `cdn-config.txt` — the two configs the response named,
  fetched from `https://us.cdn.blizzard.com/tpr/wow/config/<aa>/<bb>/<hash>`;
- `probe.json` — build id, versions name, seqn, config hashes, file sha256s;
- `change-report.md` / `.json` — written by the pipeline, before anything
  rebuilds.

**No clock in any file.** Two probes of one manifest write identical bytes, so a
re-probe is a no-op; the seqn is the observation.

## The trigger is what the read model serves

Not the KB stamp. The KB and the client can move in the same tick, and a
probe-versus-KB comparison would then read "unchanged" and never promote the
build that made the KB move. `client_build_promote.py` compares the CDN's build
with `read_model_meta.build` instead: once promoted, the tick goes quiet until
the next build.

## What the report says, and what blocks a promotion

Per table: rows added, removed and renamed; `ItemSparse` `SellPrice`/`BuyPrice`
movements; `QuestXP` `Difficulty_*` movements; the TACT-encrypted section count
and zero-filled row count each `source.json` records; and every KB id that was
readable in the old export and absent from the new one.

Gaps (each one refuses promotion):

- `encrypted_rows_grew:<table>` — the canary. 71139 has 15 encrypted ItemSparse
  sections and 89 zero-filled rows; the install holds no TACT key and the
  manifest's `KeyRing` is empty. A build that grows the count has rotated its
  keys, so the hidden rows are silence, not absence. File a gap.
- `table_missing:<table>` — an export that vanished, not a smaller report.
- `client_rows_removed:<table>` / `db_rows_removed:<table>` — a vanished row is
  a dead link unless the KB dropped it too. Without a readable KB every removal
  is unproven and therefore a gap.
- `kb_not_rebuilt:<build>` — the KB still stamps another build; promoting would
  serve old stats under the new label.

A gap is written once per build to `wow-sync/state/client-build-gap-<build>.json`
(gitignored state), so the next tick that sees it is silent.

## Promotion gates

The read model is built to `<live>.staged` with `WOW_READ_DB` pointing there, then
moved with `os.replace` only when all of these hold: sqlite `integrity_check` is
ok, `read_model_meta.build` is the new build, `source_sha256` matches the KB,
`r_items` and `r_quests` are non-empty, and none of the report's removed ids is
still a row. That last gate is the promise: a build that removes rows shows up as
a diff, never as dead links a week later.

`wow_read_build.py` decides "changed" by content hash, never by mtime, so a
re-copied KB does not trigger a spurious rebuild (and the gate above compares the
same hash).

## Constraints this respects

- The local client copy stays the extractor. No re-download; a cascette partial
  root that `forge` can read is its own spike, not this recipe.
- No new scheduler: the existing tick and `ci.yml` only.
- The encrypted-chunk count is the canary, never data.

## Measured, 2026-12-04

The recorded 71139 body re-probes as unchanged (exit 0, no output). A doctored
71140 response with a removed row writes a report and refuses (exit 10,
`client_rows_removed`). A 71141 export whose encrypted count grew to 16 chunks /
152 rows refuses with `encrypted_rows_grew:ItemSparse` and no promotion.
