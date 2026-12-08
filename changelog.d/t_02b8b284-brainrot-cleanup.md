### Added

- **The brainrot cleanup procedure is written down in WORKFLOW.md section 5.** It defines brainrot as a rule or context line that unintentionally handcuffs the agent, puts the deletion with Ian (Hermes spots and cites the exact file:line, and neither deletes nor rewords it), and binds the same change to the R9 derived-source update, the docs_gate lint and the R3 immediate commit. A second occurrence of the same finding is a mechanism fix, not a second deletion. Proved by `python3 testing/docs_gate.py` and `python3 testing/card_contract.py --card t_02b8b284`.
