# wow-leveling

Polestar + SPF leveling pipeline — data and tools, in their own home.

- router/     module tooling (recipes, scripts, cookbooks)
  - polestar/ clone of the Polestar toolchain + quest DB + overlay map + base
              route (upstream: `wow-leveling/router/polestar/polestar`, a git
              checkout of fitzforge/polestar — vendor in place, pull to update)
  - spf/      SPF path tooling (forge binary) + the shortest-path-forever
              checkout (upstream cjber/shortest-path-forever, vendored in
              place); walk store is design-resolved — in-game Polestar_Nav
              arrowing replaces it
  - recipe/   pipeline recipes (character state → route)
