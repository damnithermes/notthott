# Succession

The licence grants anyone the right to fork. This file is about the other half:
the keys, the data and the steps, so a fork can actually be run by someone who
is not the maintainer.

## Assets and who holds them

| Asset | Where | Notes |
|---|---|---|
| Source | `github.com/damnithermes/notthott` | Public. AGPL-3.0 (see `LICENSE`); the addon subdirectory stays GPL-3.0-or-later. |
| Domain | `notthott.bot` | Registered at Namecheap. Nameservers not yet moved to Cloudflare. |
| DNS and TLS | Cloudflare DNS → DDNS name → NPM `:443` → app port | Plan recorded in `lab/chat/DESIGN.md`. Only the app port is public-facing. |
| Host | The maintainer's machine | `python3 wow-chat/server.py --port 8765`. No container, no cloud dependency. |
| Read model | `wow-sync/databases/recipes/wow-forever-db/wow_read.db` | Rebuilt, not hand-edited. Build recipe in `wow-sync/`. |
| Market cache | `wow-sync/databases/recipes/wow-forever-db/ah_cache.db` | Rebuilt from the AH sync; never the source of truth. |
| Addon | `wow-character/router/hermes-addon/dist` | GPL-3.0-or-later upstream; `NOTICE` carries the attribution. Built by `testing/addon_release.py`. |
| Character state | `wow-character/<slug>/` | Rebuilt from an armory pull or a `HermesAddon.lua` dump. |

## What a successor needs that the repo does not contain

- A **polestar checkout** at `wow-leveling/router/polestar` (vendored upstream,
  deliberately not redistributed) and Node, for guide drafting.
- The **game client** (49 GB), for anything that reads client tables.
- The **dump corpus** used by the lab, pinned by
  `lab/storage-0.2/fixtures/dumps.sha256`.
- **Alexandria access** (`data_env 16`, wowhead-com) for the enrichment refresh,
  and the **TSM account** behind the auction data. Both are credentials, and
  credentials are the one asset a licence cannot transfer.

## Cold start, for someone who has only the repo

```bash
git clone https://github.com/damnithermes/notthott && cd notthott
python3 wow-chat/server.py --port 8765          # search, item pages, characters
python3 testing/docs_gate.py                     # the written rules still hold
python3 testing/portability.py                   # no home paths, no router reaches
python3 testing/chat_gates.py                    # the site's own contract
```

The read model is rebuilt from `wow-sync/`; nothing under `wow-chat/` writes.

## If the maintainer stops

1. **Within 30 days** — publish a mirror of the repository and the read-model
   build recipe somewhere durable, and confirm the site still serves from a
   clean clone. A fork that cannot be built is not a fork.
2. **Within 60 days** — transfer the registrar, DNS and host, or point them at
   whoever is keeping it running. Name that person here.
3. **Within 90 days** — the community fork either takes the domain or gets a
   permanent redirect from it, so the old address does not become a squat.

## Successor

My name is Ian. I'm a mage main, Human/US. I started this project as a way to help
answer WoW questions I had without having to run a million Wowhead searches.

I want this to be a tool for the community, so I welcome feedback and if I am no longer
able to maintain the project, I hope that the mantle is taken up by someone else.

## Rule for this file

No secrets, ever. Name the credential, never the value. If a step needs a
password, the step says who holds it, not what it is.
