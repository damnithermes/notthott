# Contributing

Repository policy for `wow-forever`. `AGENTS.md` covers how the toolchain is
used; this file covers how the repository is run.

## The issue tracker is the backlog of record

- Anything known-broken, known-slow or deferred gets an issue **the moment it is
  known**. A gate that is red by design, a debt item named in a commit message,
  a data gap noticed while questing — all of it becomes an issue. If it is not
  an issue, it is not tracked, and it will be forgotten by the next session.
- Work starts from an issue. The commit body references it (`closes #12`), so
  closing is done by the commit and the link survives a rebase.
- Titles are `<module>: <imperative phrase>` — `importer: persist the open quest
  log`, `ci: make the portability check blocking`. The module prefix is the
  directory name, so a filtered board maps one-to-one onto the tree.
- The label vocabulary is **closed**: `bug`, `debt`, `data`, `ci`, `contract`,
  `policy`, `blocked`. Adding a label is a policy change; the point of a closed
  set is that `label:debt` means the same thing in six months.

## Commits

- Conventional prefixes: `feat:`, `fix:`, `docs:`, `test:`, `build:`, `chore:`,
  `refactor:`. Imperative subject, under 72 characters.
- The body says **why**, and names the evidence. "Verified by X" only if X ran.
- Every commit leaves the tree runnable: `python3 testing/import_stress.py`, the
  guide checker, and the turn-in canaries pass before the commit exists.
- Never commit secrets, the game client, vendored upstream trees, generated
  guides, or the dump corpus. `.gitignore` is the enforcement; a commit that
  needs an exception is a bug in the ignore file.

## Branches and review

- `main` is the trunk and is always releasable. Tags are cut from it.
- Direct commit to `main` for docs, tests, and single-module fixes that pass CI.
- **Pull request required** when a change touches any of: a state contract
  (`wow-character/STATE-CONTRACT.md`), the importer, the guide drafter, or a
  gate (a CI check, a fixture, a canary). Those are the places where a silent
  change costs a whole guide rather than one file.
- Two maintainers means the second person reviews. A solo change waits for CI
  and the author merges with the PR checklist ticked; the checklist is what
  substitutes for a reviewer, so it is not optional.

## Gates

CI must pass all of these on Linux. Windows and macOS are unsupported — the
gates do not run there, so a change that breaks them is not caught.

| Gate | Command | What it refuses |
|---|---|---|
| Importer mutations | `python3 testing/import_stress.py` | a dump shape the importer mishandles |
| Checker self-test | `smoke_check.py --dir <golden> --self-test` | a checker that stops catching planted defects |
| Golden draft | `smoke_check.py --dir wow-leveling/tests/golden/douglas-falcon` | a draft that drifts from its evidence |
| Turn-in zones | `quest_endpoints.py --self-test` | trusting a quest's `zone` field as its turn-in |
| Auction scope | `ah_settings.py --self-test` and `--scope` on the canary settings | a resolver that reads a built-in identity or market |
| Auction planner | `auction_plan.py --self-test` | a plan that spends a reagent stack twice or sells past the book |
| Auction report + stress | `testing/auction_stress.py` | a report that contradicts its own prices, a refusal that tracebacks, or an identity literal back in module code |
| Chat read model | `testing/chat_gates.py` | a search that returns NULL names, a view schema with no blocks, or a drifting golden item page |
| No hardcoded scope | `no_hardcode.py --self-test` and `no_hardcode.py` | a literal market/player value baked into a script |
| Portability | `python3 testing/portability.py` | a literal home path, a CRLF artifact, a cross-module `router/` path |

A new gate arrives with a canary that fails when the gate is blinded. A gate
without a canary is decoration.

## Data rule

Every number carries a source and an age. Check the record, not the recollection:
quest turn-ins live in `end.npc` spawn zones, not in the quest's `zone` field;
market prices live in the snapshot with its timestamp, not in what the price was
yesterday. When two sources disagree, report the conflict and leave the value
unresolved — an invented number is worse than a missing one.

## Releases

`VERSION` holds the toolchain version, which is independent of the addon TOC.
A snapshot is tagged `v<version>` on `main` and documented in
`RELEASES/<version>.md`, which pins the verification runs and says what is
deliberately not in version control. `CHANGELOG.md` follows Keep a Changelog.
Bump and tag only from a clean tree where every gate above passes.
