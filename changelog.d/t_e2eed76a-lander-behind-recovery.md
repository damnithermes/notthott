### Changed

- **`testing/merge_pr.py` recovers a BEHIND pull request instead of refusing it.**
  A green head goes `BEHIND` every few minutes on this board, so the refusal was
  a human hand-rebase at the busiest moment for something the server can do. When
  `BEHIND` is the *sole* refusal, the branch is updated through
  `PUT pulls/<n>/update-branch` with `expected_head_sha` pinned to the head just
  read — a concurrent push is a 422, never a silent rebase, and there is no force
  path — and the head is re-polled every 10 s for up to 200 s until it is `CLEAN`
  with every check `SUCCESS`. One update per invocation; a red check, a draft, a
  dirty base, a landed duplicate, a failed update or an exhausted budget refuses
  as before, and the refusal says the update was attempted so the next reader does
  not re-diagnose. `--self-test` grows to 21 canaries, asserting the update count
  and its exact `(slug, pr, head)` argument (`t_e2eed76a`, #147).
