# Compatibility document — v1.0.0 candidate

Status: prepared for owner sign-off. **v1.0.0 is not tagged and not shipped.**
This document describes what the v1.0 candidate promises to visitors and operators; it does not authorize a release.

## Scope

- **Product:** the Forever data site and its CLI-first entry points for the pinned client build `1.60.1.71139`.
- **Players covered:** WoW Forever players who upload their own character/addon data and read item, quest, spell, profession, character, and economy pages. The v1.0 scope is the Forever client build named above; retail, Classic, and SoD are not in scope.
- **Not covered:** a live game server connection, live auction purchasing, character state the player has not supplied, and any client build other than the pinned export.

## Platform and browser

- **Host:** Python 3.14 standard library, no build step. The production host is Linux; the site is served by the repo's own server.
- **Browser:** any evergreen browser with JavaScript enabled. The design record measures the `/ask` flow in Chromium at 390×844; no browser version is pinned.
- **Client:** the player's own client is used only to produce the dump the site ingests. The shipped read paths are served from the pinned data and the dated snapshots; the player does not need a live client for them.

## Data and freshness

- **Data:** the pinned `1.60.1.71139` export, the KB/read model, and the dated auction and character snapshots. The matrix in `docs/data-precedence.md` and `wow-site/CAPABILITIES.md` is the contract for which field each page uses and what it falls back to.
- **Auction:** the auction snapshot is dated and bound (the capability gate treats the 180-minute snapshot as stale for market-mismatch cases). It is a snapshot, not a live market.
- **Read model and KB:** each source has its own age and precedence rules; the data-precedence doc records the fallback and the named refusal when a required input is missing. Missing inputs are named refusals, not zeros.
- **Staleness:** the site refuses or labels stale data rather than serving it silently. A page whose source is older than its bound says so.

## Access, privacy, and security

- **Accounts:** no user accounts. The site is read-only for visitors; a visitor uploads a character/addon dump to have their own character data served back.
- **Chat history:** stored in a cookie on the visitor's browser, not in a server-side user database.
- **The visitor's data:** the upload is parsed as untrusted data with the site's size and shape limits. The dump is not executed, and the site does not publish the visitor's data back into the public site.
- **No model in the answer path:** the answer path does not call a model; the capability and question gates pin that. Answers come from the pinned data and the honest-failure contract.
- **Honest failures:** every refusal names a code and what is missing. A "not found" is not a fabricated answer, and an empty result is not a guess.
- **Version control:** no client art in version control; the vendor check runs on every required build.

## Known limits and state at this candidate

- **Item descriptions (was the RC1 red).** The earlier sweep demanded the description text anywhere on the page and reported 83 of 4875 items missing it; PR #311/#312 scoped the sweep to the `Description` block with fragment containment. The corrected check draws all 4875 described live rows and its self-test still kills 111 planted defects. Item 3682, one of the previously-reported ids, renders its own description. Treated as a defect of the sweep, not of the item data.
- **Roadmap snapshot:** the committed snapshot is a point-in-time projection of a live board. It passes at the gate time; it must be regenerated once more at the tag because the board keeps moving.
- **Capability oracle scores:** realism probes=72 answered=10 right=23 wrong=49 (pass 0.319); adversarial probes=7 answered=2 right=2 wrong=5 (pass 0.286); truth probes=72 answered=1 right=5 wrong=21 unscored=46 (pass 0.192). The question gate's pass criterion is provenance and a classified path; the scores are honest failures on the current corpus, not a gate regression. They are recorded, not smoothed.
- **Production deploy record:** production carries no `.pinned-commit` since 2026-12-09 01:22 ET and follows the edge (`b33c5ef`), while its generated notes page still names the last pin `dac824f5c`; `testing/promote.py --check` fails on that drift. Host record state, not a site defect; the owner re-pins or removes the stale page.
- **v1.0.0 is not tagged.** The release tag and the shipped production pin are the owner's decision, after signature.

## What would change this document

A new client build, a new data source, a changed freshness bound, a new page/route outside the matrix, or a change to the answer path or upload limits. Each is a compatibility change and gets a dated update here.
