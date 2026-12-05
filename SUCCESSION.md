# Succession

The licence grants anyone the right to fork. This file is about the other half:
the keys, the data and the steps, so a fork can actually be run by someone who
is not the maintainer.

## Assets and who holds them

| Asset | Where | Notes |
|---|---|---|
| Source | `github.com/damnithermes/notthott` | Public. AGPL-3.0 (see `LICENSE`); the addon subdirectory stays GPL-3.0-or-later. |
| Domain | `notthott.bot` | Namecheap. Expires 2027-12-03. Transfer-locked until about 2027-02-01. Nameservers still Namecheap's, not Cloudflare. |
| DNS and TLS | Cloudflare DNS → DDNS name → NPM `:443` → app port | Plan recorded in `lab/chat/DESIGN.md`. Only the app port is public-facing. |
| Host | The maintainer's machine | `python3 wow-chat/server.py --port 8765`. No container, no cloud dependency. |
| Read model | `wow-sync/databases/recipes/wow-forever-db/wow_read.db` | Rebuilt, not hand-edited. Build recipe in `wow-sync/`. |
| Market cache | `wow-sync/databases/recipes/wow-forever-db/ah_cache.db` | Rebuilt from the AH sync; never the source of truth. |
| Addon | `wow-character/router/hermes-addon/dist` | GPL-3.0-or-later upstream; `NOTICE` carries the attribution. Built by `testing/addon_release.py`. |
| Character state | `wow-character/<slug>/` | Rebuilt from an armory pull or a `HermesAddon.lua` dump. |

## Getting the domain

The name is not covered by the licence, so it cannot be forked. Only the
registrar account can move it, and only the maintainer holds that account.
This is the one asset where an offer is not enough and a conversation is
required.

- Registrar: Namecheap. Registered 2026-12-03, expires **2027-12-03**.
- Status today: `clientTransferProhibited` plus the 60-day post-registration
  lock, so no registrar transfer before about **2027-02-01**. A same-registrar
  account push is not blocked by that lock.
- DNS: Namecheap's default nameservers. The Cloudflare move in
  `lab/chat/DESIGN.md` has not happened yet, so DNS and the domain still live
  in the same account.

**If you need the domain, write to `ian@notthott.bot`** and say who you are,
what you intend to run, and where the mirror lives. That mailbox is the contact
address for this project. Expect a Namecheap account push (free, instant, both
accounts only) or a transfer once the lock lifts.

If there is no reply within 30 days and the site is dark, do not wait: mirror
the repo, run it on another name, and keep the old address as a redirect if it
is ever recovered. A lapsed name gets picked up by squatters, and a parked page
is worse for players than a moved site.

Never pay a broker or answer a "your domain is for sale" email. Nobody except
the registrar account can transfer the name, and no payment to a third party
grants it.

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
   whoever is keeping it running. *Getting the domain* above is the procedure.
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
