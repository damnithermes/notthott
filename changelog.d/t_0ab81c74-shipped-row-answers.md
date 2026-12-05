### Fixed

- **A shipped row's own example answers on the deploy, and its refusal is
  visitor text.** The front page advertises "what next at 43", but
  `/plan/leveling` on the beta refused by name: the deploy is a `git archive`
  of `origin/main` and symlinked only `wow-sync/databases` and `wow-character`,
  so the gitignored polestar checkout — the route model, the quest pack and the
  guides — was absent while the matrix called the row `shipped`. The deploy
  script now symlinks every data directory a shipped row reads
  (`wow-leveling/router/polestar`, `wow-leveling/out`) and re-asserts them on a
  tick that has no commit to deploy. The refusal no longer leaks either: a code
  that names this host's files prints the site's own sentence and drops the
  tool's detail, so the `polestar/polestar` path and the "set NOTTHOTT_HOME"
  instruction are gone. `no_state_folder`, `no_quest_state` and the
  drafted-guide page's refusals get the same treatment.

- **`shipped-row-answers`: the example a matrix row quotes is answered by the
  deploy.** `testing/capability_gate.py` reads every quoted example out of the
  capability column, runs it — and the row's own route — against the deploy
  checkout with that tree's code and data, and fails on a refusal that is not
  about the visitor's request. It skips with a named reason when the host has no
  deploy or the deploy serves a different commit, so a stale deploy is never a
  finding about a diff. `--self-test` grows an eighth canary that plants a
  deploy-shaped tree with no route model. `site_gates.py`'s
  `leveling-refusals` now fails on a repo path or an operator command inside a
  rendered refusal.
