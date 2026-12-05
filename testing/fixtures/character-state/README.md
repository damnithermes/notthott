# character-state fixture

`testing/site_gates.py` runs the character page against these three folders. The
live `wow-character/` tree is real operator state — imported, mutable and not a
test input — so the gate uses a committed stand-in shaped by
`wow-character/STATE-CONTRACT.md`, not by what one character happens to carry.

| folder | `.quests-source` | quest file | what it pins |
|---|---|---|---|
| `ada-lovelace/` | `hermesaddon` | yes | a dump-backed character: professions with tiers, 2 resolved quests + 1 unresolved id, and a `.install-id` the possession gate claims |
| `grace-hopper/` | `armory` | no | the armory has no quest log — the page must caveat, never print zero |
| `alan-turing/` | absent | no | absence means "unknown", not "armory"; the capture is also marked outdated |
| `hedy-lamarr/` | absent | yes | a quest file with no marker: render the quests, name the source as unrecorded |

Every folder carries the files the contract requires (`wow-armory-<slug>.json`,
`wow-armory-<slug>.log`, `.lastsynced`, `<SLUG>-STATE-REPORT.md`), and each
report carries deliberately wrong numbers (Tailoring 999/999, 9,999 quests). If
the page ever parses a report instead of the contracted JSON, the gate sees
those numbers and fails.

`.lastsynced` and `identity.lastUpdated` are deliberately different instants:
the import ran after the capture, as it always does. A page that reports the
import time as the capture age is wrong, and the gate can see it.

## Rebuild

They are hand-written source, not generated. Editing one is a gate change: the
diff should say which contract rule moved.
