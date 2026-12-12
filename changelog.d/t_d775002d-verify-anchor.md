### Added

- `testing/numbers_gate.py --verify-anchor`: proves the committed anchor pins
  were derived from this data instead of typed. It re-derives the pin document
  through the same function that backs `--record-anchor`, compares it
  byte-for-byte with the blob committed at HEAD (read with `git show`, never
  the working file), and recomputes every sha256-mode pin with a deliberately
  independent raw-hashlib pass over the file bytes. Missing data or an
  unresolvable committed blob exits 3 UNVERIFIED, never PASS.
  `--anchor-self-test` plants the six defects the verifier must catch by name:
  a clean recorded tree, one moved `r_zones` row, a hand-edited table digest,
  moved client-sqlite bytes under an unchanged CSV digest, a missing database,
  and a blob git cannot resolve. Card t_d775002d.