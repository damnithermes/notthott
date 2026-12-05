# The dump upload (`/upload`)

A visitor's `HermesAddon.lua` is the first input this site takes from a stranger.
This file is the contract for that route: what is read, what is refused, what is
never done.

The format itself is the addon's (`wow-character/router/hermes-addon/DUMP-FORMAT.md`).
This page is about the *reader*: limits, refusal codes, and the properties the
gate holds it to.

## What the route does

```
GET  /upload          → the form (schema `dump-plan`, state "empty")
POST /upload          → read the body, plan, discard (same schema)
```

The form posts `multipart/form-data` with one file field named `dump`. A plain
body works too (`Content-Type: text/plain`, or none), which is what a test or a
`curl --data-binary` sends.

The request is answered from the body alone: no database, no state folder, no
configured root is consulted, so the route answers on a host where the read
model is missing.

## What is read

`wow-site/lua.py` turns the Lua table literal into Python dicts and scalars. It
is a table-literal reader and nothing else: no `eval`, no `compile`, no Lua
interpreter, no `lupa`. **A dump cannot execute anything**, so the threat model
is a file that is expensive to read — not remote code execution.

`wow-site/dump.py` then reads the documented shape: `characters` must be a table
keyed `"<Name>-<realmId>"`, and each block's `character` section supplies the
name, level, race, class, faction and zone. The plan also counts the sections it
does not render — completed quests, the open quest log, professions, equipment,
reputations — because a count is checkable where an absent section is not.
An absent section reads as "not captured", never as zero.

The plan is a reading, not an import: no quest-id validation, no leveling plan,
and no state kept to build one from later.

## What is never done

- **No writes.** The request path opens no file for writing, imports no
  filesystem module, and creates no temp file. `wow-character/` is the
  operator's state, written only by `wow-sync`'s importer; a visitor's request
  never reaches it. The gate hashes `wow-character/`, the module tree and a
  state fixture before and after a batch of requests and fails on any change,
  and it statically refuses an `open()` or a write call in `dump.py`/`lua.py`.
- **Nothing is persisted on the server.** Parse → plan → render → discard.
  There is no cache, no logged body, and no second request that can see the
  first one's file. The one thing that outlives the request is the visitor's
  own cookie: when the dump names its installation (`NotthottInstall`, addon
  `0.25.0` and later), the response sets `notthott_claim` to the **sha256 of
  that id**, so this browser can recognise the character folders the same
  installation wrote. The id itself never enters the cookie, the page or any
  server state. The cookie is not a login and carries no identity; deleting it
  costs a re-upload and nothing else.
- **Nothing is executed.** The `upload-no-exec` case refuses `eval`, `exec`,
  `compile`, `__import__`, `os.system`, `os.popen`, `lupa` and `loadstring`
  anywhere under `wow-site/`, and the same eval/exec/interpreter rule on the
  importer's reader. It fails the build if a future change reaches for one. A
  planted `eval()` in `dump.py` is one of the gate's `--self-test` canaries.

## Limits, enforced while reading

| Cap | Value | Trips as |
|---|---|---|
| request body | 8 MiB (`dump.MAX_UPLOAD_BYTES`) | `dump_too_large`, 413 |
| characters in the file | 200 (`dump.MAX_CHARACTERS`) | `dump_too_many_characters`, 422 |
| table nesting | 64 levels (`lua.Limits.max_depth`) | `dump_too_deep`, 422 |
| values stored | 200,000 (`lua.Limits.max_nodes`) | `dump_too_large`, 413 |
| entries in one table | 100,000 (`lua.Limits.max_entries`) | `dump_too_large`, 413 |
| reading time | 2 s (`lua.Limits.wall_seconds`) | `dump_too_slow`, 408 |
| body arrival time | 5 s per request (`dump.READ_SECONDS`) | `dump_too_slow`, 408 |

The reader is iterative, not recursive: 10,000-deep nesting is refused at 64
levels instead of exhausting the Python stack. The body cap is checked against
`Content-Length` **before** the body is read, so an oversized upload is refused
from the header and the connection is closed.

For scale: the largest real capture on this host is 576 KB, 28,000 values, and
its largest table holds 633 entries — about 7x headroom on values and 150x on
table size.

## Named refusals

Every failure is a page carrying `data-refusal="<code>"`, never a traceback:

| Code | Status | Meaning |
|---|---|---|
| `dump_too_large` | 413 | body or file over a size cap, or too many values |
| `dump_too_many_characters` | 422 | `characters` holds more than 200 entries |
| `dump_too_deep` | 422 | tables nest deeper than 64 levels |
| `dump_too_slow` | 408 | the body or the read passed its time limit |
| `dump_unparseable` | 400 | not a Lua table literal, damaged, or not UTF-8 |
| `dump_not_a_table` | 400 | the top level, or `characters`, is not the documented table |
| `dump_no_characters` | 400 | no `characters` key, or an empty one |

The importer (`wow-sync/router/scripts/wow_character_sync.py`) refuses the same
inputs with the same codes on stderr (`ERROR dump_unparseable: ...`, exit 2), so
a file that a visitor sees refused here is refused identically by the tool that
would import it.

## The gate

`testing/site_gates.py` carries the upload cases:

- `upload-plan` — a real capture renders every character, deterministically, the
  same from a form body and a plain body, with no link into `wow-character/`.
- `upload-refusals` — each hostile fixture is its named page, inside 5 s, with
  no traceback; braces and tags in a name are escaped, never markup.
- `upload-bounds` — every cap in the table above trips on a fixture built to
  exceed it, including both wall-clock paths.
- `upload-no-writes` — no write call or filesystem import in the reader, and the
  state/module trees are byte-identical across requests.
- `upload-no-exec` — no eval/exec/interpreter in `wow-site` or the importer.
- `upload-claim` — a dump that names its installation sets `notthott_claim` to
  its sha256 (HttpOnly, path `/`, one year); a dump with no key and one with a
  malformed key set no cookie at all, and no page holds either value.
- `possession-no-leak` — every rendered page (form, plan, public profile,
  claimed profile, unrecorded folder, 404) and the importer's own manifest,
  stderr and folder files are grepped for the installation id and its digest;
  only `.install-id` may carry the id.

`--self-test` plants an `eval`, a file write, a removed nesting bound and a
removed character bound, and requires each to turn its case red.
