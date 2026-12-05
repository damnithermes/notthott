## What changed

<!-- One paragraph. What behaviour differs after this PR. -->

Closes #<!-- or `Refs #N` for a step towards one, or `No issue: <why>` when there
is nothing to track. A blank line fails `python3 testing/issue_links.py`. -->

## Why

<!-- The reason, not the diff. What breaks or stays unchecked without it. -->

## Verification

<!-- Paste the commands you ran and their result. "Tests pass" alone is not verification. -->

```
```

- [ ] `python3 testing/import_stress.py`
- [ ] `smoke_check.py --self-test` on the golden draft
- [ ] `quest_endpoints.py --self-test`
- [ ] `python3 testing/portability.py`

## Checklist

- [ ] No secrets, no vendored trees, no generated guides, no dump corpus.
- [ ] If a contract changed (`STATE-CONTRACT.md`, importer, drafter, a gate), the
      contract document moved with it and the PR says which.
- [ ] New gate or check has a canary that fails when the gate is blinded.
- [ ] User-visible change has a `changelog.d/<card>-<slug>.md` fragment under
      Keep a Changelog (`python3 testing/changelog.py --check`).
- [ ] Claims about game data cite the record (quest/NPC id, file and line), not memory.
