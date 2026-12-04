# recipe: extract the client's item icons and serve them

The item page draws the game client's own icon for an item. The bytes live in
the client's CASC; `forge` writes one out as BLP, a small Node decoder re-encodes
it as PNG, and the site serves that PNG from a gitignored cache. Nothing Node
runs in `wow-chat`, and no art is ever committed.

## Prerequisites

```bash
cd wow-leveling/router/polestar/polestar/rust
cargo build --release -p forge                    # ~4 min cold, once per checkout

cd wow-sync/router/scripts/icons
npm install --omit=dev                            # @wowserhq/format 0.28.0 (MIT)
```

`forge` needs the WoWDBDefs checkout (the vendored one is under the polestar
checkout's `data/sources/wowdbdefs`) and the client at `wow-client/`. Both are
host state, not repository content.

## The three commands

```bash
cd ~/notthott
export FORGE=wow-leveling/router/polestar/polestar/rust/target/release/forge
export WOWDBDEFS=wow-leveling/router/polestar/polestar/data/sources/wowdbdefs

python3 wow-sync/router/scripts/client_icons.py --stats     # what is known, what is on disk
python3 wow-sync/router/scripts/client_icons.py --export    # fill the cache (resumable)
python3 wow-sync/router/scripts/client_icons.py --check     # exit 1 when a readable icon is missing
```

`--jobs 8` is the default; `--limit 50` is a smoke run; `--fdid 135349` extracts
one icon by hand. The item table itself (class, subclass, `IconFileDataID`) comes
from `client_items.py --export`, which writes `Item.csv` into the same build
directory.

## The cache

```
wow-sync/databases/polestar/data/sources/client-tables/<build>/icons/<fdid>.png
wow-sync/databases/polestar/data/sources/client-tables/<build>/icons/source.json
```

Gitignored (`.gitignore`, the `client-tables/*/icons/` rule) and never
committed. `source.json` names the product, the build, the decoder and the
counts; `encrypted` lists the file data ids whose chunks this install has no
TACT key for, so a later `--check` does not report them as missing forever.

The site reaches it through `wow-chat/icons.py`, which takes the newest build
directory that has an `icons/` folder. `NOTTHOTT_ICONS` overrides the directory
(the gates use it to exercise both a cached PNG and the placeholder).

## Measured cost (build 1.60.1.71139, 2026-12-04)

| what | number |
|---|---|
| named `ItemSparse` items | 19,377 |
| items the client gives an icon | 18,448 (95.2%) |
| items it records no icon for (column `0`) | 929 |
| distinct icon file data ids | 3,401 |
| `forge gamedata file`, one icon, alone | 0.36 s (319 ms of it opening the client) |
| full extraction, `--jobs 6` | 254 s for 3,398 icons (~4 min) |
| cache on disk | 21 MB, 3,377 PNGs |
| icons the client serves encrypted | 24, listed in `source.json`, placeholder on the page |

Almost all of a call is `forge` re-opening the client, so parallelism pays less
than the call count suggests — eight at a time was slower per icon than six on
the reference host. A list-file argument for `forge gamedata file` would cut the
run to seconds; that is the upstream ask, filed separately.

## Where the page uses it

- `Item.csv`'s `icon_file_data_id` reaches the page in `client_items.py
  --document` (the `icons` array), which `wow-chat/clientdata.py` reads.
- The item card links `/icon/<fdid>.png`. A hover tooltip is built from the
  knowledge base's document and carries no icon.
- `wow-chat/server.py` serves one id per request: cached bytes as `image/png`
  with `X-Icon-Status: served` and an immutable cache header; anything the host
  has not extracted as a named placeholder tile (`image/svg+xml`, `no-store`,
  `X-Icon-Status: missing`); everything else is a 404. No listing, no archive,
  no bulk form.
- An item the client records no icon for draws a named "No icon recorded" tile
  in the card, and the client section says the client records no icon file id.

## Licence posture

Blizzard's art is display-only. It is extracted per host, served from that host
and never committed — not to `vendor/`, not to a fixture, not to a golden.
`testing/vendor_gate.py` fails the build if a `.blp` (or another client-art
suffix) is tracked, if an extracted PNG under `client-tables/` is tracked, or if
the cache stops being gitignored.

## Gotchas

- `forge` refuses without `--defs`/`WOWDBDEFS` even for `gamedata file`; a run
  from another directory still needs it.
- An `IconFileDataID` of `0` is the client saying "no icon", not a missing
  export. It renders the placeholder.
- Item 868 has an icon (133488) and no `ItemSparse` row: its chunk is
  TACT-encrypted. The icon comes from `Item.csv`, so the page draws it while
  saying the text row is missing.
- The 24 encrypted icons are a client-side fact, not a bug here: no key, no PNG.
- Decoding with `@wowserhq/format` was measured against a hand-written decoder
  and won on 1-bit alpha in DXT1 three-colour mode and on 5:6:5 expansion.
