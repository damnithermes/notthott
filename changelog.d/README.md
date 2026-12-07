# Changelog fragments

Every user-visible change writes **one file per change** here, not an entry in
`CHANGELOG.md`. This is the shipping rhythm WORKFLOW.md section 6 sets:
continuous shipping stays — one fragment plus a merge to `main`, and the
deploy tick serves it within 15 minutes. A release is a gated milestone, not a
unit of work, and this directory is how a card lands without waiting for one.

Two branches appending to the same `## [Unreleased]` region conflict by
construction — on 2026-12-05 seven of eight open PRs were `DIRTY` on
`CHANGELOG.md` alone — and two branches adding two different files never
conflict. The card claims the fragment in its `Owns:` line, the card template
in `CONTRIBUTING.md` is the contract for that, and `WORKFLOW.md` is the
authoritative source for how work runs; this file is derived context that
executes its shipping rules for changelog fragments.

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

A branch that predates the convention still appends to `CHANGELOG.md`. Move its
own entry out with one command, run on that branch and committed there:

```bash
python3 testing/changelog.py --extract --name <card>-<slug>.md
```

It reads the entries this branch added under `## [Unreleased]` relative to its
merge base with `origin/main`, writes them to `changelog.d/`, and restores
`CHANGELOG.md` to that base so the branch merges with no conflict. It works on
one branch at a time, refuses when the branch added nothing, and refuses a
heading outside the set rather than guessing where the entry belongs.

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
