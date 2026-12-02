# RECIPE: {{char}} -> route (parameterized)

State in (game-derived, any character):
  1. armory spec: race/class/faction/realm ruleset/level/proficiencies
  2. quest log: completed quest ids (FTP / HermesAddon pull)
  3. base route: polestar client-map overlay data ({{base_route_level_range}})
  4. SPF path store: walk maps (NAV layers) - pending build

Steps:
 1. Fetch spec + quest log from the game as a HermesAddon.lua dump.
 2. Gate: every completed id must resolve in polestar canonical quest DB
    (`polestar/data/forever/quests.json`, {{quest_db_total}}/{{quest_db_total}} verified).
 3. Load the base route for the character's faction/race (overlay map from
    `data/sources/wago/1.60.1.70338/UiMap.csv`).
 4. XOR completed quests off the route overlays (per-zone cross-off).
 5. Drive SPF (forge binary) for each leg; emit route with overlay zone +
    SPF waypoint per leg.

Open items for this character: {{unresolved}} quest ids flagged for resolution
before shipping (see `./router/agent.md` for sourcing).

Tools needed (all in this folder): polestar CLI (tools/polestar.js + lib/),
SPF forge binary (spf/forge), quest DB (polestar/data/forever/quests.json).
