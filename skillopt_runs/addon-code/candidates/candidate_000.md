# HermesAddon

Local fork of `Piekario/wow-mcp` addon 0.20.0, renamed for the Hermes WoW Forever assistant. Upstream author attribution is retained in every source file.

## What is different

- Addon/TOC name: `HermesAddon`, SavedVariables root `HermesAddonDB` (file `HermesAddon.lua`).
- Slash commands: `/mcp`, `/wmcp`, and new `/hermes` alias; same behaviour.
- Frame-free capture added upstream of this fork:
  - flight paths from all continent taxi maps on every dump (`Sections/FlightPaths.lua`);
  - owned auctions and active bids from client memory on every dump (`Sections/AuctionAmbient.lua`).
  The window captures still run and enrich the same sections.
- Upstream local patch is also applied in `/home/ian/src/wow-tools/wow-mcp` and passes `make test-go` plus the addon fixture harness.

## Install

Copy `HermesAddon/` into:

`World of Warcraft/_forever_/Interface/AddOns/HermesAddon`

Enable it at character select. A full client restart is needed after install; `/reload` alone does not re-read the TOC.

## Use

1. In game, `/mcp reload` (or `/hermes reload`). Opening windows still enriches bank, mail, vendor, trainer, recipes and AH prices.
2. Copy `WTF/Account/<ACCOUNT>/SavedVariables/HermesAddon.lua` to Hermes.
3. Load skill `wow-forever:addon` and run `scripts/parse_dump.py <file> --summary`.

The addon is read-only: it clicks nothing, sends nothing and touches no credentials.
