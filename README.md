# Working in notthott

notthott is a World of Warcraft: Forever reference site and data pipeline. This
file is how an agent works here. `AGENTS.md` is the product contract and wins on
any conflict; `WORKFLOW.md` owns how work moves; `CONTRIBUTING.md` owns commits
and pull requests. Read those three once. Do not restate them here, and do not
grow this file with a rule every time something goes wrong.

## The loop

1. **Find out what exists first.** Grep the repo and the relevant docs before
   writing anything. If a script, gate or page already answers the question, use
   it. A second implementation is the defect, not the fix.
2. **Change the smallest thing that makes the answer true.** One card, one
   concern. If the change needs a plan longer than the change, the card was cut
   wrong.
3. **Run the gates the card names, and paste the output.** Done is a command you
   ran and a line you can quote, not a summary of what you believe. A gate that
   skips on a clean checkout says why it skipped.
4. **Commit immediately.** This checkout is shared; an uncommitted rule or fix is
   already lost to the next `git checkout`.
5. **Report what changed, what proved it, what is still open.** Nothing else.

## Where code goes

Code lives in a project, a scratch workspace, or a known best practice — never
as a shared helper written to get past one question.

- **Projects.** `~/notthott` for this repo's work. New behaviour belongs in the
  module that owns it (`wow-site/`, `wow-sync/router/scripts/`, `testing/`).
- **Scratch.** `~/hermes-stage/` for staged artefacts and throwaway probes.
  One-off experiments go there, not into the repo.
- **Best practices.** A branch per card, an isolated worktree when two lanes
  touch the same files, a fixture rather than a live-data read in a test.
- **Never** a new `~/.hermes/scripts/*.py` to answer one question, and never a
  wrapper around a command that already exists. Before you write a tool, run
  `hermes <noun> --help` and read the docs for the noun you are about to
  reimplement.

## Tools and skills

- Use the documented surface: `hermes <noun> --help`, the CLI, the installed
  tool, the gate. If you are hand-rolling a loop over `git`, `sqlite3`,
  `systemctl` or `~/.hermes/`, stop and look for the subcommand.
- Three skills carry this repo: `notthott-discipline-map` (which skill owns a
  job), `wow-forever-repo-workflow` (commit, PR, gates, board), and
  `notthott-trust-root` (the pin, the gatekeeper, a red `trust-root`). Load
  them; do not duplicate what they say into this file.
- For a WoW question, follow
  `wow-forever-repo-workflow/references/capability-bindings.md`. A missing field
  starts a source hunt, not an answer.
- A skill that is wrong gets fixed. A skill that keeps being overridden is
  deleted. Both are the owner's call to keep or cut, not a reason to add a
  fourth document.

## The board

- The `notthott` board holds work on this repository: a capability, a gate, a
  page, a data lane, a fix.
- Agent-side chores — crew mechanics, plugin behaviour, cron wiring, skill
  upkeep, session mining — belong on the `default` board. Test fixtures belong
  on no board at all.
- An idea becomes a card, not an inline build. Write the card header yourself;
  never hand the body to `kanban specify`/`decompose`, which cannot see this
  repository and invents greenfield work.

## What reaches the owner

Product intent, priority and anything irreversible belong to the owner.
Everything else — conformance, code behaviour, scope of a card, routine
engineering — is decided here or by Cubert, and reported after.

- A question goes up bundled, with the evidence that makes it a decision,
  never one interrupt per uncertainty.
- A sudo/root step or a signature is an exception and carries, in the same
  message: the file, expected vs found digest, the commit, and why nothing
  unprivileged can do it. A repeat of that ask is a mechanism to fix.
- Never arm switches on the owner's behalf: model, YOLO, `skills.auto_load`,
  `config.yaml` are his.
- Never print, paste or commit a secret. `blizzard_forever.py creds` answers
  yes/no only.
