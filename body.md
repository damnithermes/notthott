## What changed

The teammate plugin is uninstalled, so `teammates` is no longer a lane anything can spawn — and two gates still treated it as one.

`testing/board_health.py` — `profiles_on_disk()` drops the `teammates` special case. A card assigned to it is now the same finding as any invented name: nobody picks it up. `hermes kanban assignees` keeps listing it only because closed rows carry it.

`testing/card_contract.py` — the fixture board's default assignee was `teammates`, so every canary board was built on a lane that no longer exists; it now defaults to `default`. The canary that asserted `teammates` is accepted now asserts it is refused, and the seat canary from #468 stays.

## Why now

The plugin removal is the moment this becomes true. Before it, `teammates` was a real lane with a live-session verb behind it; after it, a card on that lane is stuck with no mechanism and no error — the exact silent failure the audit exists to name.

## Evidence

```
$ python3 testing/card_contract.py --self-test
ok   canary clean board passes
ok   canary retired teammates lane is refused
ok   canary crew seat is a profile
PASS — 40 canaries

$ python3 testing/card_contract.py --board notthott
PASS — every live card on the live board follows the lane contract

$ python3 testing/board_health.py --self-test
PASS - 33/33 checks

$ python3 testing/board_health.py
PASS - no card names a phantom assignee, strands in a queue, claims unlanded work, or closes without a word
```

The live board is clean because the last open card on the retired lane (`t_097b1a58`) was reassigned to `bender` before this landed; 28 closed rows still carry the name and are exempt as history.

Skill-use: deterministic-answers
Script: testing/board_health.py
Self-test: python3 testing/board_health.py --self-test
Replay: python3 testing/board_health.py --replay testing/fixtures/board-health/cases.json
Fixture source: testing/fixtures/board-health/cases.json, hand-written cases derived from the four rules in the module docstring
Bindings: python3 testing/board_health.py --check-bindings
Header: python3 testing/board_health.py --header

Skill-use: adversarial
Attack: put teammates back into the assignable set and watch the retired-lane canary stop biting, which is the state this gate shipped in
Attack command: sed -i 's/    found = {"default"}/    found = {"default", "teammates"}/' testing/board_health.py && python3 testing/card_contract.py --self-test
Attack output: prints FAIL canary retired lane is refused with zero findings, proving the canary depends on the set and not on the name alone
Forced change: profiles_on_disk drops the teammates special case, and the fixture board defaults to default rather than to a lane that no longer exists
