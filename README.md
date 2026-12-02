# HermesAddon

Local fork of `Piekario/wow-mcp` addon 0.20.0, renamed for the Hermes WoW Forever assistant. Upstream author attribution is retained in every source file.

## What is different

- Addon/TOC name: `HermesAddon`, SavedVariables root `HermesAddonDB` (file `HermesAddon.lua`).
- Full character name (`0.21.4`): the surname is the **second return value** of
  `UnitName`, `UnitFullName`, `UnitNameUnmodified` and `UnitNameFromGUID` — all
  answer `("Elan", "Sleazebagano")` — with `GetPlayerInfoByGUID` as a fallback.
  Written to `character.nameFull`, with `character.nameSource` naming the accessor
  that answered. Verified from `who.nameProbe` in dump 31 (client build 71139);
  the API reference labels that value `unitServer`, which is where earlier builds
  went wrong. Builds before 0.21.4 read only the first value, so dumps carried
  `Elan` alone and the importer flagged the name as incomplete.
- Slash commands: `/mcp`, `/wmcp`, and new `/hermes` alias; same behaviour.
- Frame-free capture added upstream of this fork:
  - flight paths from all continent taxi maps on every dump (`Sections/FlightPaths.lua`);
  - owned auctions and active bids from client memory on every dump (`Sections/AuctionAmbient.lua`).
  The window captures still run and enrich the same sections.
- The upstream wow-mcp local patch that used to live in `wow-tools/wow-mcp`
  was retired in the `wow-forever` restructure; this folder is the addon-only
  fork.

## Install

Copy `HermesAddon/` into:

`World of Warcraft/_forever_/Interface/AddOns/HermesAddon`

Enable it at character select. A full client restart is needed after install; `/reload` alone does not re-read the TOC.

## Packaging

The client rejects an addon archive whose files sit loose at the zip root: the
archive must hold one top-level `HermesAddon/` directory. Zip from this folder,
never from inside `HermesAddon/`:

```bash
cd wow-character/router/hermes-addon
zip -qr /path/HermesAddon-<version>.zip HermesAddon -x '*.git*' -x '*.DS_Store'
```

Check before shipping — first line must be `HermesAddon/`, then
`HermesAddon/Waypoints.lua`, and the file list must match the previous release:

```bash
unzip -Z1 HermesAddon-<version>.zip | head -2
diff <(unzip -Z1 old.zip | sort) <(unzip -Z1 new.zip | sort)
```

## Use

1. In game, `/mcp reload` (or `/hermes reload`). Opening windows still enriches bank, mail, vendor, trainer, recipes and AH prices.
2. Copy `WTF/Account/<ACCOUNT>/SavedVariables/HermesAddon.lua` to Hermes.
3. Load skill `wow-forever:addon` and run `scripts/parse_dump.py <file> --summary`.

The addon is read-only: it clicks nothing, sends nothing and touches no credentials.
