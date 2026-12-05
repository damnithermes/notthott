# Turn-in trap fixture

Input for `wow-leveling/router/scripts/quest_endpoints.py --self-test`: a
self-contained slice of the polestar pack holding quests that are handed in
outside the zone they are granted in, plus every NPC, object and zone those
quests name.

CI has no vendored pack, so the gate ships its own data. `cases.json` is the
expectation file (`id` → expected turn-in zone, NPC, point); the other four
files are the pack slice `Pack()` reads.

Regenerate after a data refresh:

```
python3 wow-leveling/router/scripts/quest_endpoints.py --sweep \
  --data wow-leveling/router/polestar/polestar/data/forever --write-fixture
```

The `census` block in `cases.json` pins the full-pack counts and a digest of
every disagreement, so a resolver change or a data drift shows up as a diff
rather than a silently different sample. `--sweep` without `--write-fixture`
prints the current census for comparison.
