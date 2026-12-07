# Ruling receipt — landed WORKFLOW implementation (2026-12-07)

Dated record, excluded from `claims.py`'s scan by its `ARCHIVE` rule. Adds no
finding and no debt row.

## Question

Does the landed implementation described in Section I conform to the four owner
decisions A1-A4 in WORKFLOW.md section 1 and to the written rules R1-R13?
Rule only on conformance; not on wisdom, product intent, authorising an
irreversible operation, the deploy pin as an authorisation, or a repo gate's own
behaviour.

## Scruffy (agy)

- `cli_delegate.py --cli agy --mode plan --model gemini-4-neon-high
  --output-format json --timeout 300 --prompt-file scruffy-impl-adjudication.md`
- cli_version 1.5.25, mode plan, allow_writes false, duration 54.26 s,
  21,340 input tokens / 7,044 output tokens.
- Evidence sha256 `11d7864c67cb1c92b8b2b26579ce8af4c30561191f49522ec8c28574f9d1eceb`
- **VERDICT: FALSE**
- REASON (verbatim): "Contradicts owner decision A3 (WORKFLOW.md section 1),
  which directs \"Rewrite the rule files wholesale around the new workflow\";
  Section I (A3, D1) explicitly states no rule file was rewritten wholesale and
  only pointers were added. It also violates R9 (~/.hermes/SOUL.md:92),
  requiring a rule change to update every derived context source in the same
  change, because Section I (A3, D2) left AGENTS.md unchanged (listed under
  SOUL.md:92 in WORKFLOW.md section 5)."

FALSE is final on this claim. No re-ask for TRUE, no hint, no reworded claim.
The two named defects are carded, not argued away.

## Cubert

First call: `rpc failed`, 429 "The requested model is temporarily at capacity
upstream". A failed call, not UNDECIDED and not agreement. Retried with the same
claim and the same pinned artefact.

- `adjudicate.py --artefact impl-bundle.md --commit 3498fa1 --sha256
  7ee814373976f2fe231bbe6faec56c1741471fd4da1cdd8ac95c67401f38999e
  --question impl-claim.txt --json --timeout 480`
- model `anthropic/claude-opus-4.6` (nous), temperature 0.0, transport
  `gateway-ws/llm.oneshot`.
- **VERDICT: FALSE**
- REASON (verbatim): "A3 requires \"Rewrite the rule files wholesale around the
  new workflow\" and R9/WORKFLOW §5 require every derived source, including
  AGENTS.md, updated in the same change. Section I/D1-D2 state no rule file was
  rewritten wholesale and AGENTS.md received no pointer, directly contradicting
  A3 and R9."

Both adjudicators independently named the same two defects.

## What landed anyway

Commit 3498fa1, branch feat/era-chrome, working tree clean. Pin set to
fd1aa084e via testing/promote.py --tip after import_stress.py green. 32 non-done
cards archived, 25 done kept, board checkpointed. Four dispatch cards created
with hand-written headers and card_contract --card PASS; three are ready and
`dispatch --dry-run` spawns two. The stale NPC-map matrix row was re-cut to a
live card; a proposed STATUS_STATE weakening was reverted after reading
roadmap_snapshot.py:72-75. Twelve gates PASS, git diff --check clean.

## The two defects, owned by cards

1. A3 was implemented as one authoritative new doc plus derived-source pointers
   in the same change, not a wholesale rewrite of the rule files.
2. AGENTS.md received no pointer: the write was blocked as a protected
   agent-instruction file and no owner consent was given. It was not retried by
   any other path.
