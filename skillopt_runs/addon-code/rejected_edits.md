# Rejected Edits

No addon code edit was accepted: train and validation reached 1.0 after the test harness was corrected, so no candidate could clear the +0.02 gate.

Rejected hypotheses, all traced to the harness rather than the addon:

- `dofile` with no addon varargs made `local _, ns = ...` nil. Fixed by `loadfile(...)` then calling the chunk with `("HermesAddon", ns)`.
- `callFirst` looked up `_G["C_AuctionHouse.GetOwnedAuctions"]`; fixed by walking dotted names into the global table.
- Upstream harness asserts upstream chat prefix `[WowMcp]` and TOC name, so the HermesAddon fork was tested via a normalized copy with those two identities restored. This is a test fixture concern, not an addon defect.

