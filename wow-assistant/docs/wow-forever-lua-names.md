# WoW: Forever Lua names: what the client documents

Reference: `~/src/goldfinder/wow-addons/reference/api.json` — 396 systems, 6621
functions, 1816 events, harvested from the live client's own in-game API
documentation tables by the ForeverProbe addon (`scripts/extract-api.js` renders
it). Header says **WoW: Forever 1.60.1, build 70862, Interface 16001**; the game
client in the addon dumps (`HermesAddon-31.lua`) reports build 71139, so this index is two builds
behind the live client. Anything not in it might still exist — verify in game
before relying on it.

## The documented facts about names

```
UnitName(unit: UnitToken)      -> unitName: cstring, unitServer: cstring
UnitFullName(unit: UnitToken)  -> unitName: cstring, unitServer: cstring
C_PlayerInfo.ShouldDisplaySurname() -> display: bool
C_NameUtil.ReplaceSurnameSeparatorWithLinkSeparator(fullName: cstring) -> result: string
DeclineName(name, gender, declensionSet, namePartType: NamePartType) -> declinedNames
GetNumDeclensionSets(name, gender, namePartType: NamePartType) -> numDeclensionSets
```

- The reference shows both `UnitName` and `UnitFullName` returning two values,
  `unitName` and `unitServer`. On the live client the second value is the
  **surname**, not the server — that is the getter everything was looking for
  (evidence in "Is there a self getter?" below). A dump carrying `Elan` alone
  came from addon code that read only the first value.
- `ShouldDisplaySurname()` exists and returns true for Forever characters.
- `ReplaceSurnameSeparatorWithLinkSeparator(fullName)` only makes sense if a name
  string can contain a surname separator glyph. So somewhere the client holds
  "Given<SURNAME_SEP>Surname" as one string, and that helper converts the glyph
  for links.
- `NamePartType` is `Firstname = 0, Surname = 1, Combined = 2`, and
  `NamegenType` is `CharacterName = 0, Surname = 1`. Both are used only by the
  localization declension helpers above (Russian-style grammar), not by a getter.

## Where a full name *is* documented

The client documents "full name" fields on roster-like structures, not on unit
API:

| Structure | Full-name field | Reached through |
| --- | --- | --- |
| `WhoInfo` | `fullName`, `fullGuildName` | `C_FriendList.SendWho` + `WHO_LIST_UPDATE` + `C_FriendList.GetWhoInfo(i)` |
| `RecentAllyCharacterData` | `fullName` (plus `name`) | `C_RecentAllies` |
| `CharacterCurrencyData` | `fullCharacterName` | currency API (warband transfers) |
| `CurrencyTransferTransaction` | `fullSourceCharacterName`, `fullDestinationCharacterName` | currency transfer history |
| `PlayerInfoCharacterData` | `name` only — **no** surname | `C_PlayerInfo.GetPlayerCharacterData()` |

Guild roster member names are full names too (`GetGuildRosterInfo`), which is what
the importer already used for guilded characters.

## How to probe the surname

Use the who list: it is a client query, it works for an unguilded character, and
`WhoInfo.fullName` is documented.

```
C_FriendList.SetWhoToUi(false)      -- keep results out of the social window
C_FriendList.SendWho("Elan")        -- name filter: your given name
-- WHO_LIST_UPDATE fires; then:
C_FriendList.GetNumWhoResults()     -- numWhos, totalNumWhos
C_FriendList.GetWhoInfo(i).fullName -- "Elan Cooldown"
```

Match rule: the entry whose first word equals your given name and which has more
after it. Anything else is another player whose name merely contains yours
("Elanthy ZW"), so it is discarded.

Implemented in `wow-character/router/notthott/Notthott/Who.lua` (addon
0.21.1, diagnostics always written since 0.21.2, `nameProbe` since 0.21.3): one
query per session when the surname is unknown, result kept as the `who` section
and copied into `character.nameFull`; `/mcp probe` records the raw who candidates
plus `shouldDisplaySurname` for diagnosis. The importer takes
`character.nameFull`, then `who.full`, then the guild roster, then the given name.

The `who` section is written on `WHO_LIST_UPDATE`, `PLAYER_ENTERING_WORLD` and
`PLAYER_LOGOUT` even when nothing was found, so the dump itself says why a name
is missing: `queriesSent: 0` means the query never went out, `whoUpdates: 0`
means the client never answered the who list, and a non-empty `candidates` with
no match means the name was in the list but not first-word matching ours.

## Is there a self getter? (verified against a dump, not the reference)

Yes. The surname is the **second return value** of the name accessors. The
reference labels that value `unitServer`, which reads like a realm and is why
earlier builds went hunting for a separate surname getter.

Evidence: `HermesAddon-31.lua`, addon 0.21.3, WoW: Forever 1.60.1 build 71139,
character `Elan Sleazebagano`, GUID `Player-6796-002C849D`,
`C_PlayerInfo.ShouldDisplaySurname() = true`:

| Call | Result |
| --- | --- |
| `UnitName("player")` | `"Elan", "Sleazebagano"` |
| `UnitFullName("player")` | `"Elan", "Sleazebagano"` |
| `UnitNameUnmodified("player")` | `"Elan", "Sleazebagano"` |
| `UnitNameFromGUID(guid)` | `"Elan", "Sleazebagano"` |
| `GetPlayerInfoByGUID(guid)` | `…, "Elan Sleazebagano", "", 1` |

`GetPlayerInfoByGUID` returns an empty realm beside the full name, which rules
out the realm reading: the second return is the surname.

So the who list is not needed for the surname:

- `UnitName` alone is enough; `UnitFullName`, `UnitNameUnmodified` and
  `UnitNameFromGUID` answer the same pair. Presence of `UnitNameUnmodified` is
  confirmed on this build, contrary to the reference note.
- `GetPlayerInfoByGUID` is the fallback for a client whose pair carries no
  surname: its sixth field is the assembled full name.
- `C_PlayerInfo.ShouldDisplaySurname()` is a gate, not a getter.
- `C_NameUtil.ReplaceSurnameSeparatorWithLinkSeparator` operates on the stored
  full name; reading the name does not need it.

What went wrong, twice: each build took only the first return value, so the
surname was discarded before any check ran. 0.21.3 proved it with `nameProbe`
and still wrote `character.name = "Elan"`. 0.21.4 reads both returns
(`Who.selfFullName`) and writes `character.nameFull` plus
`character.nameSource` — one of `UnitName`, `UnitFullName`,
`UnitNameUnmodified`, `UnitNameFromGUID`, `GetPlayerInfoByGUID`, or `who`.

`who.nameProbe` stays in the dump as the standing check: `candidates` shows what
each accessor answered, and `selfFull` shows what the addon took from them. The
WHO_LIST_UPDATE path remains as a second opinion, not as the source.
