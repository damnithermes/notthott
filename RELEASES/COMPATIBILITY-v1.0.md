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

## Known limits and reds at this candidate

- **`site_gates` item-description — 83 of 4875.** 83 described live items do not draw their own text. Reproduced at the base `f735c2a`, RC1 `83f4196`, and RC2 `5469941` with the same item IDs. It is pre-existing data drift, not a candidate regression, but it is a release-blocking defect until the owner resolves or accepts it.
- **Roadmap snapshot:** the committed snapshot is a point-in-time projection of a live board. It passes at the gate time; it must be regenerated again at the tag because the board keeps moving.
- **Capability oracle scores:** the scored oracle reports low hit rates (realism 23/72, adversarial 2/7, truth 5/21 answered / 46 unscored). The question gate's pass criterion is provenance and a classified path; the scores are honest failures on the current corpus, not a gate regression. They are recorded, not smoothed.
- **PR #306** is open at RC2 `5469941` with all three required checks SUCCESS, but `mergeStateStatus` is BLOCKED on a required review and it is not merged. No production promotion has happened.
- **v1.0.0 is not tagged.** The release tag and the shipped production pin are the owner's decision, after signature.

## What would change this document

A new client build, a new data source, a changed freshness bound, a new page/route outside the matrix, or a change to the answer path or upload limits. Each is a compatibility change and gets a dated update here.