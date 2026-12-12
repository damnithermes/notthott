## What changed

Creating the crew profiles broke `testing/card_contract.py --self-test`: two canaries planted `bender` as an assignee and expected the audit to refuse it, which was right while the seats lived in the teammate plugin and wrong the moment `bender` became a profile the dispatcher spawns.

`testing/card_contract.py`:

- The canaries plant `not-a-profile` — a name nothing answers to — and keep the refusal they were written to prove.
- A new canary plants `bender` and proves a crew seat now **passes**, so the rule cannot silently invert in either direction.
- The failure detail no longer says "assign 'teammates' and choose the crew member with teammate_assign"; it says to assign a profile, which is what a seat now is.
- Both comments that described the seats as a teammate-layer concept are corrected, and `teammates` is named as the retired lane that historical rows still carry.

## Evidence

```
$ python3 testing/card_contract.py --self-test
ok   canary unknown assignee on the board
ok   canary teammates lane accepted
ok   canary triage unknown assignee on the board
ok   canary crew seat is a profile
PASS — 40 canaries

$ python3 testing/card_contract.py --board notthott
PASS — every live card on the live board follows the lane contract
```

Before the change, on the same board: `FAIL canary crew nickname on the board` with zero findings — the plant had gone unfalsifiable, which is why CI's data-accuracy job went red on main rather than on a PR.

Skill-use: not-applicable — no capability path: `testing/card_contract.py` is a process gate outside the capability zones, and the proof is its own planted-defect self-test, quoted above.
