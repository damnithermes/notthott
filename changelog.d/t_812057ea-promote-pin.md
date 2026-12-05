### Added

- **`testing/promote.py`: the beta is a pinned commit, and the pin exists.**
  `docs/branching.md` decided the beta is a promoted commit rather than a
  branch, and nothing wrote that commit: the deploy tick compared `origin/main`
  with `.served-commit` and rebuilt whenever they differed, so the served sha
  followed main no matter what the record said. The pin is now its own file.
  `~/notthott-live/.pinned-commit` is what the tick must serve,
  `.served-commit` stays what it actually built, and a host with no pin keeps
  its old behaviour (follow main), which `docs/serving.md` states.
  `python3 testing/promote.py <sha|--tip|--tag v0.9.1>` refuses a commit that is
  not an ancestor of `origin/main` and a tag that peels to one, writes the pin
  and the promotion record, and prints the old sha, the new sha and the PRs
  between them. It never tags, merges or pushes.

- **The beta notes page is generated, not hand-written.**
  `<live>/docs/beta-notes.md` lists every merged PR between the previous pin and
  the new one with its number, title and card id where the PR body names one,
  and states the pin and the time it was promoted. A promotion that moves the
  pin backwards (the first one, to `v0.9.1`, does) reports the PRs that left the
  served build rather than an empty "added" list that reads as "nothing is
  fixed". `--check` re-derives the range from git and fails on a page that has
  drifted; `--self-test` builds a throwaway repository and plants each refusal,
  a range row dropped from the page, a card id erased from a row whose body
  names one, and a pin that moved under the page, and requires each to be
  caught. It also hashes every ref before and after, so "never tags, merges or
  pushes" is checked rather than asserted.

### Fixed

- **The deploy tick read its own record back as the instruction.**
  `notthott-deploy.sh` used `.served-commit` both as "what I built" and as "what
  to build", so a promotion written into it would have been overwritten by the
  next tick. It now reads `.pinned-commit`, rebuilds when the pin differs from
  the served sha and only then, and refuses a pin that names no commit or that
  `origin/main` does not carry — exiting 1 with the reason instead of falling
  back to main and hiding the mistake behind a moving site.

- **A card id is joined from two bodies, not read from one.** The PR body and the
  squash commit body are not the same document: the first can be edited after the
  merge and the second keeps the text it was merged with. Reading only the PR body
  lost the card on #82 and #100, which name theirs only in the commit, and reading
  only the commit lost it on #87, which names it only in the PR. The row takes the
  PR record first and the commit body second, and `--check` refuses a page whose
  row is an em dash where the commit body names a card.
