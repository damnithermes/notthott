# Running the site locally

Two commands, from the repository root:

```bash
python3 testing/serve.py        # serves http://127.0.0.1:8765
python3 testing/page_gallery.py # writes one page that links every surface
```

`serve.py` takes no arguments. It resolves the databases this checkout has,
refuses by name when one is missing, and prints the URL and the read model's
`built_at` before it starts answering. `page_gallery.py` reads
`wow-site/CAPABILITIES.md` through `testing/capability_gate.py`'s parser and
probe table, so the page and the CI gate cannot disagree about what exists.

## What has to be on disk

The site reads two SQLite databases. Both are gitignored (`*.db`): they are
built from captured game data, not source.

| path | what it answers | where it comes from |
|---|---|---|
| `wow-sync/databases/recipes/wow-forever-db/wow_read.db` | search, item, quest and NPC pages | `python3 wow-sync/router/scripts/wow_read_build.py` |
| `wow-sync/databases/recipes/wow-forever-db/wow_forever.db` | item detail and its recorded sources | the database sync; the `MANIFEST.json` beside it records the pinned copy |

`wow-character/<slug>/` holds one imported character per folder and is written
by `wow-sync/router/scripts/wow_character_sync.py`; `wow-character/STATE-CONTRACT.md`
defines the files. A folder the importer has not written yet is not a page.

Display material is optional, and a cold cache is a warning, not a refusal:
icons (`wow-sync/databases/polestar/data/sources/client-tables/<build>/icons/`),
the about-page render (`wow-sync/databases/character-renders/`) and comment
avatars (`wow-sync/databases/comment-avatars/`). The site already draws the
named placeholder for each, so an item page or a comment thread still answers.

A worktree has no databases of its own, because the paths are gitignored. Run
it against the canonical checkout with `NOTTHOTT_HOME=<canonical checkout>`,
which selects the data root while the code still comes from the worktree. Or
point the server at the committed fixture:

```bash
python3 testing/serve.py --fixture testing/fixtures/chat-read-model --port 8766
```

`--host`, `--port` and `--fixture` are the only flags. `--fixture DIR` serves
`DIR/read.db` and reads character folders from `DIR/../character-state`.

## What serve.py prints, and when it refuses

```text
Notthott demo
  read model : .../wow-sync/databases/recipes/wow-forever-db/wow_read.db (32,011 items · 6,142 quests · 10,118 NPCs)
  built_at   : 2026-12-05T01:31:09Z
  forever db : .../wow-sync/databases/recipes/wow-forever-db/wow_forever.db
  characters : .../wow-character (7 state folder(s))
Serving http://127.0.0.1:8765
```

A missing database does not start half a site. The process exits 2 and names
the path and the fix:

```text
REFUSED read_model_missing: .../wow-sync/databases/recipes/wow-forever-db/wow_read.db
  build it with python3 wow-sync/router/scripts/wow_read_build.py
```

The refusal codes are `read_model_missing`, `forever_db_missing`,
`read_model_unreadable`, `forever_db_unreadable`, `character_state_missing`
and `port_in_use`. The `warning` lines (`icons_missing`, `renders_missing`,
`avatars_missing`, `no_state_folders`) are cold-cache notices; the page draws
its named fallback.

## What page_gallery.py prints

```text
Page  : file:///.../lab/chat/gallery/out/index.html
Rows  : 25 manifest rows, 23 with a route
Site  : http://127.0.0.1:8765
Probes: testing/capability_gate.py PROBES and ROUTE_PROBES
  slug: host state folder '...'; the gate fixture '...' has none here
```

Open the `file://` URL while `serve.py` runs and every manifest row is one
click away. The page is generated output under `lab/**/out/`, which is
gitignored; regenerate it rather than committing it.

`python3 testing/page_gallery.py --json` prints the same document and writes
nothing. `counts.rows` is every matrix row; `counts.routes` is the rows that
carry a route. A manifest row whose route names a placeholder the gate's
`PROBES` cannot fill refuses `probe_missing` and exits 2 — a dead link is a
red run, not a row nobody notices. `python3 testing/page_gallery.py --self-test`
plants exactly that row in a throwaway manifest and requires the refusal.

## A clean SKIP is not a pass

`python3 testing/capability_gate.py` is green when every row and route agree.
On a checkout with no live databases one check cannot be measured, and says so:

```text
SKIP objective-coverage — no live databases at .../wow-forever-db — the resolvable-objective ratio was not measured
```

That is a clean skip: the gate has no database to read, and it did not pretend
otherwise. On the host with the databases it is a real pass, with the ratio it
measured:

```text
PASS objective-coverage — 896 of 2829 objective items resolve to a source (31.7%); baseline 896 of 2829
```

Any `FAIL` line is red. A checkout that prints `PASS` for `objective-coverage`
without those two numbers is not possible: the check either measures or skips.

`python3 testing/docs_gate.py` reads this file for repo-relative paths it
names, and `python3 testing/portability.py` refuses a literal home path, so the
commands above stay valid on any checkout of this tree.

## Behind the proxy

The site is one Python process; Nginx Proxy Manager terminates TLS and owns the
vhost. Point an upstream at `127.0.0.1:8765` with `keepalive 16`, and proxy
with `proxy_http_version 1.1` plus an empty `Connection` header, forwarding
`Host`, `X-Real-IP`, `X-Forwarded-For` and `X-Forwarded-Proto`; keep
`client_max_body_size` at or above the `/upload` body cap (20 MB) so the app's
own named refusal is not replaced by nginx's 413. Turn on gzip in nginx's HTTP
block (`text/html`, `text/css`, `application/javascript`, `application/json`,
`text/plain`, `image/svg+xml`), and do not cache HTML: every page carries
`Cache-Control: no-store` because it is derived from a database rebuilt on this
host, so a page cache would serve yesterday's item. Do not rewrite `Host`
either — `/ask` and `/search` build relative links from it. The measurements,
the four defects behind them and the exact directive block are in
`docs/serving.md`.
