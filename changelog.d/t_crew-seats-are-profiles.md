### Changed

- **A crew seat is a Hermes profile, so its name belongs on a card.**
  `testing/card_contract.py` refused a card whose assignee was a crew nickname,
  because the seats lived in the teammate plugin and only `teammates` was
  dispatchable. Each seat is now a profile (`fry`, `bender`, `amy`, `dwight`,
  `bender-seek`), which is what the dispatcher actually spawns, so the audit's
  canaries plant a name no profile answers to (`not-a-profile`) instead of
  planting a seat, and a new canary proves a seat name passes. Without this the
  self-test's own plant became unfalsifiable the moment the profiles existed.
