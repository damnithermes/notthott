### Changed

- **An absence now names what is missing, per surface, instead of printing one
  registry phrase.** `wow-site/absence.py` still carries the closed reason set
  and the `missing(reason, source, text=...)` wrapper, but the four phrases that
  every call site shared are replaced by judged sentences where the six surfaces
  need them. The patch log's source says the probe wrote no file instead of
  `0 bytes`, and says the dump's sha256 was never taken when the digest is
  absent. A client export cell says the build does not carry the name (quality,
  item level); the quest's Quick Facts row says the sharable bit was never read
  from the client's flags; an addon dump row says the dump recorded no display
  name for this character; the leveling exports name their own omissions (the
  open-quests export has no title or startable flag, the endpoint export carries
  no endpoints for this quest); and the comments roster says it recorded no
  class colour. Every sentence is a fact about the export that omitted it, not a
  claim about the game.

- **`testing/absence_gate.py` checks the sentences instead of uniqueness.** The
  `no two codes share a phrase` rule is gone: two reason codes can honestly
  describe one sentence's fact. The gate now requires each judged surface's
  sentence to be a fragment, not a bare reason code or fallback phrase, and to
  name the thing that is missing (the gate keeps its own subject words, so a
  rewording that drops "sha256" or "display name" goes red). Each sentence must
  reach a seeded page, and a planted placeholder on any surface turns the gate
  red naming that surface. The leveling probes run the builder with its
  subprocess stubbed, so the sentence is proved where the call site writes it.
  `t_233c5cd6`.
