# Whole-project reviews

A third pair of eyes over the tree, once in a while, answered from a digest this
repository generates rather than from whatever a model read last. The point is
not the review; it is the measurement around it — every finding must cite a line,
every finding gets a disposition, and each review records its own precision so
the owner can decide whether the practice is worth its cost.

The evidence is `docs/review/DIGEST-<date>.md`, built by
`testing/project_digest.py` and re-hashed by `--verify`. It carries the documents
of record verbatim, a table of the gate commands, the board exported read-only,
counts out of the torture ledger, and the changelog inside the window. It holds
no authored prose: where a section would need a sentence, it prints a count.

## The protocol

1. **Audit the previous review before anything else.** For every accepted
   finding: the card id, its status, and the commit that closed it — a card that
   says `done` without a `merge_pr:` line is not a fix. For every rejected
   finding: re-read the reason against the tree as it stands today; if what the
   rejection denied has since become true, the rejection was wrong, and that is
   recorded as a wrong rejection rather than quietly dropped. An undecidable
   finding needs the owner's answer on the card before the review counts as
   closed.
2. **Build the digest.** `python3 testing/project_digest.py --write --now
   "$(date -Iseconds)"`, then `--verify` on the file it wrote. A digest whose
   hash does not match its sources is not evidence and the review does not run.
3. **Ask four questions, and only four.** coherence (a claim the tree does not
   support, or two documents disagreeing); direction (work serving nothing in
   `docs/roadmap.md` or the v1 bar, or a stated goal with no work); risk coverage
   (a failure mode nothing addresses — no restore path, an unpinned dependency, a
   gate that cannot fail, a scheduled job with no watchdog); contradiction with
   measured state (a document says shipped and the ledger, the gates or the board
   say otherwise).
4. **Receipt every finding.** `python3 testing/project_digest.py
   --check-findings <findings.json>` — every `path:line` must resolve and every
   `command:` must be re-runnable. A finding that cannot cite a line is discarded
   on receipt and recorded as discarded, not argued with.
5. **Dispose of each one.** Accepted (a card id, in this repository's lane
   template) / rejected (the reason, checkable) / undecidable (the question the
   owner has to answer, on a card that carries it).
6. **Record the rate.** Accepted ÷ raised, per review. One review is a sample,
   not a habit; the rate only means something across several.

## Review 1 — 2026-12-05

### 0. The audit of the previous review

None: this is the first review. There is no earlier disposition to check. The
next review starts by checking the six cards in section 4 and by re-reading the
one rejection in section 3.

### 1. The evidence

- digest: `docs/review/DIGEST-2026-12-05.md`, sha256
  `0195d4bf68ccc8f25969d04fafbb15420edfb437070cc3b2a32186c5805d151c`, 189,589
  bytes, six sections, generated at `2026-12-05T19:15:09-05:00` from
  `origin/main @ 05897ed` and this board's export
  (`docs/review/BOARD-2026-12-05.json`, sha256 `4bcbf0aed61e…`, 199 cards, 182
  listed).
- what was regenerated, and why: one token on line 754 — the owner's real name,
  inside a card's block reason — now prints as `the owner`, because
  `testing/docs_gate.py` refuses that name in any `docs/` page and the digest is
  committed to a public
  repository. The rebuild reads the digest's own pinned export
  (`--board-export`), so it is byte-identical to the file the reviewer read
  except line 604 (the export's hash and size, which moved by the redaction) and
  that one token; no line moved, and every citation below was re-receipted
  against the rebuilt file. The export records `"redactions": 1` rather than
  hiding it.
- verification: `python3 testing/project_digest.py --verify
  docs/review/DIGEST-2026-12-05.md` — PASS, 0 findings; and the two negative
  controls were run: appending one byte to `README.md` gives `hash-moved`, and
  moving `docs/decisions/agy-as-adjudicator.md` aside gives `path-missing`.
- reviewer: `agy` 1.5.25, model `gemini-4-neon-high`, `--mode plan` (read-only),
  283.8 s, 212,279 input / 33,737 output / 28,124 thinking tokens.
- why a path and not a prompt: 189,583 bytes is past the 130,000-byte argv wall
  measured in `docs/decisions/agy-as-adjudicator.md`, so the digest was handed
  over as a path with its commit and sha256, which is the rule that document sets
  for evidence above the wall. The digest is a mechanical extract, not a model's
  summary; the verbatim sections are the documents' own bytes.
- the reviewer opened 19 files beyond the digest, including
  `wow-site/CAPABILITIES.md`, `wow-site/data/roadmap.json`, `.github/workflows/
  ci.yml`, `CONTRIBUTING.md`, `docs/qa/torture/ledger.json`, `testing/
  roadmap_gate.py` and `testing/loop_watchdog.py`. That list is part of the
  evidence: a review that never leaves the digest cannot see a contradiction
  between the digest and the tree.

### 2. The findings

Each finding is quoted as the reviewer wrote it, then disposed of by this
repository. Receipts ran before disposal: `python3 testing/project_digest.py
--check-findings docs/review/FINDINGS-2026-12-05.json` resolved every
`path:line` — 8 findings, 8 cited, 0 discarded.

#### r1-1 — coherence, high — README says four shipped routes are not pages

- Claim: `README.md` tells visitors that leveling plans, auction purse plans,
  per-craft margins and flip scans are not pages yet, contradicting
  `wow-site/CAPABILITIES.md`, which marks all four routes shipped.
- Evidence: `README.md:22-23` — "**Not yet.** Leveling plans, auction purse
  plans, per-craft margins and flip scans run as scripts but are not pages." and
  `README.md:94` — "The modules that are not pages yet still run as scripts." vs
  `wow-site/CAPABILITIES.md:44` (`/plan/leveling?level={level}` | shipped),
  `:48` (`/plan?character=…` | shipped), `:50` (`/flips?…` | shipped), `:52`
  (`/flip-scan` | shipped), and `README.md:152-153` — "a bare `/plan` or `/flips`
  must refuse `settings_incomplete`", which only a served route can do.
- Falsifier: README corrected to the matrix, or the four rows taken out of
  `shipped`.
- Disposition: **accepted** — card `t_d7684d07`. Checked by hand: the matrix rows
  and the refusal-census paragraph both describe live routes, and `README.md:22`
  denies it in the same file.

#### r1-2 — coherence, medium — AGENTS.md sends sessions to paths and a job that are gone

- Claim: `AGENTS.md` instructs maintainers to run tools in out-of-repo
  directories that no longer exist and warns not to disturb a six-hourly
  `wow-kb-refresh` job that is not installed.
- Evidence: `AGENTS.md:110-111` — "Skill scripts:
  `/home/ian/.hermes/skills/wow-forever/hud/scripts/`" / "Recipe & AH tools:
  `/home/ian/src/wow-tools/recipe-db/`", and `AGENTS.md:166` — "The
  `wow-kb-refresh` job rewrites vendor DB indices every six hours ET" vs
  `wow-sync/schedule/README.md:11` — "**not installed on this host**" and
  `wow-site/CAPABILITIES.md:53` — "the HUD skill scripts … are not installed".
- Falsifier: the directories and the job restored, or AGENTS.md rewritten to name
  only what exists.
- Disposition: **accepted** — card `t_54714825`. Checked on the host:
  `ls -d` answers "No such file or directory" for both paths, and
  `hermes cron list` reports three jobs (AH snapshot sync, notthott deploy,
  notthott census) and no `wow-kb-refresh`. The card notes that AGENTS.md is
  write-guarded, so the fix is a patch the owner applies.

#### r1-3 — direction, medium — avatar renders and a voice layer on no map

- Claim: cards build and expand simulated comments, 3D avatar renders and a
  vendored voice layer while none of those surfaces appears in
  `docs/roadmap.md` or `wow-site/CAPABILITIES.md`.
- Evidence: `docs/design-system.md:83` — "**A card that cannot be placed on this
  map is not work.**" vs `docs/review/DIGEST-2026-12-05.md:625` (`t_11a08f0e |
  done | avatars: the bake shipped 200 undressed renders`) and `:638`
  (`t_32824aa2 | done | avatars: 100 commenters render bare-chested`), and
  `t_c51aa34e` (blocked, "vendor mod-ollama-chat's voice layer").
- Falsifier: the surfaces added to the roadmap and the matrix as v1 work, or the
  cards closed as out of scope.
- Disposition: **accepted with the claim narrowed** — card `t_115efdc7`. Two
  corrections, both from the tree: the comment component *is* on the map
  (`docs/design-system.md:596` places `.comments` on `/item`, `/about`,
  `/thanks`, `/ask`), so comment-page work is placed and only the avatar and
  voice work is not; and the cited digest lines are avatar cards, not the
  comment card the claim named. `grep -i avatar` over `docs/design-system.md`,
  `docs/roadmap.md` and `wow-site/CAPABILITIES.md` returns nothing, so the
  narrowed claim holds. The card asks the owner for the scope ruling, because
  "is this v1" is a preference and this review does not rule on preferences.

#### r1-4 — direction, medium — NPC maps are in the 1.0 bar with no row anywhere

- Claim: NPC maps are named as one of the four 1.0 growth surfaces in
  `docs/design-system.md`, with the spawn data already held, yet they have no row
  in `docs/roadmap.md` or `wow-site/CAPABILITIES.md` and sit unscheduled in
  triage.
- Evidence: `docs/design-system.md:10-11` — "the 1.0 scope is the shipped routes
  plus item sets, spells, NPC maps and richer search." and `:774` — "route
  `/npc/{id}/map` — not built (`t_0396ed2d`, `t_1a2c6248`)" vs
  `docs/review/DIGEST-2026-12-05.md:764` — "`t_0396ed2d` | triage | site: our own
  map renderer".
- Falsifier: the row and bullet added and the card promoted, or NPC maps taken
  out of the 1.0 scope.
- Disposition: **accepted** — card `t_db092812` (folded with r1-8: both findings
  are edits to the matrix and the roadmap projection, and two cards on those
  files would be a lane collision).

#### r1-5 — risk, high — a public repository runs pull requests on the owner's host

- Claim: CI still runs `pull_request` jobs on the unsandboxed self-hosted runner
  belonging to the maintainer's development machine, while `CONTRIBUTING.md` says
  that is acceptable only because the repository is private, and the repository
  is now public.
- Evidence: `AGENTS.md:82` — "The repository is public now" and
  `CONTRIBUTING.md:194-197` — "That is acceptable only because the repository is
  private … It would not be acceptable on a public repository" vs
  `.github/workflows/ci.yml:15,41` — "`pull_request:`" / "`runs-on:
  [self-hosted, linux, x64, notthott]`".
- Falsifier: jobs moved to GitHub-hosted runners, the repository made private
  again, or the runner isolated with mandatory approval for external pull
  requests.
- Disposition: **accepted** — card `t_ecefe287`, blocked on the owner: this is a
  security and cost decision, and two of the three honest answers move money or
  hosting. The card carries the three, including "accept it and rewrite the
  sentence".

#### r1-6 — risk, medium — the watchdog stops at the torture tick

- Claim: `testing/loop_watchdog.py` covers only the hourly torture tick, so the
  AH snapshot sync and the census jobs have no watchdog that would report their
  silence.
- Evidence: `testing/loop_watchdog.py:4` — "The hourly torture tick is quiet by
  design" and `docs/data.md:61` — "**The schedule is job `36842666d39d`**: `0 * *
  * *`" vs `docs/qa/autonomy/WATCHDOG.md:1` — "The loop watchdog: a contract for
  four silences".
- Falsifier: a watchdog that alerts when any of those jobs stops writing, proven
  by a fired alarm on a stopped job.
- Disposition: **accepted with the claim narrowed** — card `t_5910953c`.
  `hermes cron list` shows three jobs and no fourth; the systemd watchdog's four
  silences are the torture loop's. The AH snapshot is watched *indirectly* — a
  dead sync leaves a stale snapshot, and the census reads staleness — so the
  finding is right about the census job itself and about the deploy tick's
  scheduling, and optimistic about nothing else. The card scopes the watchdog to
  job silence and requires a planted-defect case per job.

#### r1-7 — contradiction, high — `/ask` shipped while the ledger says 6.3%

- Claim: `wow-site/CAPABILITIES.md` advertises "ask a question in plain words" as
  shipped while the committed torture ledger records 58 refusals out of 63 real
  player questions and a `pass_rate` of 0.063.
- Evidence: `wow-site/CAPABILITIES.md:33` — "ask a question in plain words | … |
  `/ask?q={q}` | shipped" vs `docs/qa/torture/ledger.json:7-16` — `"probes": 63`,
  `"outcomes": {"refused": 58, "answered": 4 …}`, `"pass_rate": 0.063`.
- Falsifier: a complete live run meeting a scored `pass_rate` floor, or the matrix
  re-scoped to structured command phrasings.
- Disposition: **rejected**, with the reason checkable: the two numbers do not
  measure the same thing. `README.md:23-24` defines shipped as "a capability is
  shipped when a visitor's route returns it, not when a CLI can answer it
  locally", and the route does return the menu; `README.md:9-10` says an
  unmatched question "is a menu, never a paragraph", so a refusal *is* the
  documented behaviour. The ledger's `pass_rate` is answered ÷ probes, and all 63
  rows carry `"verdict": "unscored"` — the corpus has no oracle yet, so the
  number cannot be read as correctness, and a low match rate on free-text forum
  questions is the intent gap the ledger already tracks per defect key
  (`ask:unrouted#unreadable`, 54 sightings). If the owner wants "plain words" to
  mean "understands forum phrasing", that is a scope statement for
  `wow-site/CAPABILITIES.md`, not a contradiction this review can settle.

#### r1-8 — contradiction, high — repair cost is `not-yet` while its card is done

- Claim: `wow-site/CAPABILITIES.md` and `wow-site/data/roadmap.json` still list
  repair cost as not-yet / next under card `t_771213be`, while the board shows
  that card done — the exact state `testing/roadmap_gate.py --check-board`
  refuses, a half CI never runs.
- Evidence: `wow-site/CAPABILITIES.md:40` — "repair cost on an item … | not-yet
  t_771213be" and `wow-site/data/roadmap.json:172` — `"card": "t_771213be"`,
  `"state": "next"` vs `docs/review/DIGEST-2026-12-05.md:674` — "`t_771213be` |
  done | item page: repair cost" and `.github/workflows/ci.yml:202` —
  "python testing/roadmap_gate.py" (no `--check-board`).
- Falsifier: `--check-board` exiting 0 after the matrix names a live card or the
  capability ships, with the snapshot regenerated.
- Disposition: **accepted** — card `t_db092812` (with r1-4). Reproduced:
  `python3 testing/roadmap_gate.py --check-board` exits 1 with `FAIL
  board-cards: item 24 … card t_771213be is 'done', a status the mapping does not
  reach` and `FAIL board-fingerprint: the snapshot's board fingerprint is
  9620fb82bffa…, the board hashes to 03e73d3f5d44…`.

### 3. The rate

| raised | accepted | rejected | undecidable | precision |
|---|---|---|---|---|
| 8 | 7 | 1 | 0 | **0.875** |

Two of the seven accepted were accepted with the claim narrowed (r1-3, r1-6):
the part the citations did not support was cut, not argued with. The single
rejection is r1-7, on a definitional error rather than on taste. 7 ÷ 8 = 0.875.

What this rate does not prove: one review of one tree by one model is a sample.
It says this reviewer's findings were mostly checkable and mostly real, which is
the only claim a precision figure can carry at n = 8. It says nothing about
whether the findings are the *important* ones — a review that finds seven true
tidiness bugs and misses the one security hole has 100% precision and no value.
The severity column and the cards are the other half of that judgement.

### 4. What changed

Six cards, one per accepted finding (r1-4 and r1-8 share one, because they are
edits to the same two files):

| finding | card | title |
|---|---|---|
| r1-1 | `t_d7684d07` | README says four shipped routes are not pages, and contradicts its own Gates section |
| r1-2 | `t_54714825` | AGENTS.md sends sessions to two host paths that no longer exist, and to a cron job that is not installed |
| r1-3 | `t_115efdc7` | Ruling needed: avatar renders and the vendored voice layer are on no roadmap or matrix row (blocked on the owner) |
| r1-4, r1-8 | `t_db092812` | Roadmap and matrix disagree with the board: repair cost is done, NPC maps are in the 1.0 bar with no row |
| r1-5 | `t_ecefe287` | A public repository runs pull_request jobs on the maintainer's own host (blocked on the owner) |
| r1-6 | `t_5910953c` | Watchdog coverage stops at the torture tick: the census and deploy jobs can die silently |

Two are blocked on the owner because the answer is a preference or spends money;
the other four are queued behind this card. Nothing in this review edited a
document of record, the board, the ledger or `docs/decisions/`: the findings are
cards, and the cards are the work.
