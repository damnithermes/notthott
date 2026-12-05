# Stress testing the importer

`python3 testing/import_stress.py` (from `/home/ian/notthott`) builds
mutated HermesAddon dumps and runs the real importer in a throwaway `--root`
sandbox. `--with-real` adds a dry-run of every `HermesAddon*.lua` in
`~/.hermes/attachments`. Exit 0 = all checks pass; failures print the case and
what it observed.

Contracted behavior it guards:

- one folder per character, roster count equals character count
- duplicate slug (same resolved name across realms, or accent-stripped names)
  fails the run and writes nothing, instead of overwriting a folder
- one bad character becomes a `mode: failed` manifest entry; the rest import
- malformed quest values are counted in `ignored_values` and skipped
- parse failures and invalid UTF-8 exit 2 with one named line
  (`ERROR <code>: ...`), no traceback
- a dump is a public input now, so the adversarial set is a contract: truncated
  mid-table, an unbalanced brace in an unterminated string, 50 MB of repeated
  keys, 10,000-deep nesting, non-UTF8 bytes, zero characters, a million
  characters, a table past the entry cap, and a `HermesAddonDB` that is not a
  table each exit 2 with its code, no traceback, no OOM and no folder
- a failed run leaves no hash, so the next run retries
- a hash-matching dump with a missing character folder re-imports that folder
- 40 characters x 2000 quests and one character x 50k quests stay under 2 min

Sandbox runs must pass `--no-render`: `render-recipe.py` hardcodes the live
root for input and output, so an import with the renderer on reads and writes
the real tree.

# Whole-stack torture (aspirational)

Test the entire WoW assistant stack by torturing it with randomize character data.
Pull real characters from the WoW Forever Armory and generate one's expected to succeed and one's expected to fail.
Run through everything this stack can provide to the user to make sure its feature complete and ready to assist regardless
of character level, faction, race, or class. This will be good way to make sure all of our rules and structure is properly
paramatized.
