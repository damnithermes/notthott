### Changed

- **The determinism claim is narrowed to what determinism proves.**
  `docs/decisions/determinism-enforcement.md` gains a section stating the
  claim shape — byte-reproducible, fixture-backed, binding-proven, with the
  oracle named per capability and a stamp and scope carried with every
  number for judgement at the point of use — and stating plainly that
  determinism is the precondition that makes correctness checkable, never
  a proof of it. Correctness is a named judgement (which median, which
  cut, which house rule) mechanically executed; the oracle ranking follows
  the cost of the live check per domain, and formula-mutation probes are
  named as the sensitivity leg of a retirement, prioritised by player gold
  cost. A grep for soundness rhetoric in the doc (`sound|always|never
  wrong|guarantee`) found no hits, so no existing sentence needed
  narrowing, and the Kinds and ratchet semantics text is untouched.
