# Changelog fragments

Every user-visible change writes **one file per change** here, not an entry in
`CHANGELOG.md`. Two branches appending to the same `## [Unreleased]` region
conflict by construction — on 2026-12-05 seven of eight open PRs were `DIRTY` on
`CHANGELOG.md` alone — and two branches adding two different files never
conflict.

Name the file `<card>-<slug>.md`, where `<card>` is the kanban card that made the
change and `<slug>` says what it did:

```
changelog.d/t_30a4b206-landing-fragments.md
```

The body holds one or more Keep a Changelog sections, each with at least one
bullet:

```markdown
### Fixed

- **A lead sentence in bold.** What was wrong, what it does now, and the gate or
  command that proves it. Write in the past tense, like the assembled file.
```

The headings are Keep a Changelog's and nothing else: `Added`, `Changed`,
`Deprecated`, `Removed`, `Fixed`, `Security`. A heading outside that set is
refused rather than guessed at, because an entry in the wrong section is a claim
the release notes get wrong.

Check the fragment before pushing:

```bash
python3 testing/changelog.py --self-test
python3 testing/changelog.py --check
```

At release, one command folds every fragment into `CHANGELOG.md` under
`## [Unreleased]` (Keep a Changelog order, filename order within a section) and
deletes the files it consumed:

```bash
python3 testing/changelog.py --assemble    # print the folded file
python3 testing/changelog.py --write       # fold it, then delete the fragments
```

`--write` is a release act. It is not a build step, and it is not how a card
lands: a card lands its own fragment, and the file stays until the next release
names it.
