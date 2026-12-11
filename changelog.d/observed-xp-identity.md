### Fixed

- XP rows retain the hostile target's NPC id, level, classification and elite flag when the target disappears before the XP message. Loot identity is never used for XP; world targets are buffered too. Solo records `partyMembers=0`, `groupSize=1`, with the raw reader answer retained separately.
- XP rows include `expected`, its baseline source and `multiplier=amount/expected`. Quest 8464's 6386 payout against 6200 now records 1.03 without explaining away the bonus. The baseline is bundled numeric quest data and the existing unbonused solo kill rule; no model, query or automation changes. Missing denominators remain explicit absence. Existing rows are not retroactively repaired.
- The capture gate now reproduces target disappearance, solo-zero APIs, both quest event orders, world kills and conflicting loot identity. Self-test rejects zero group/mob levels and XP identities borrowed from loot. Dump schema remains unchanged; importer round-trip preserves all additive fields.
