-- A hand-written dump for the possession-claim gates: the shape an addon
-- 0.25.0 capture has, with a known installation id and two characters.
-- It is not a real capture; `HermesAddon-fixture.lua` stays the real one, and
-- deliberately carries no NotthottInstall so the "pre-change dump" path keeps a
-- fixture of its own.
HermesAddonDB = {
	["schema"] = 2,
	["NotthottInstall"] = "6b1d0f4a92ce73b58d10af6e2c4b9a07",
	["characters"] = {
		["Ada-6796"] = {
			["character"] = {
				["name"] = "Ada",
				["nameFull"] = "Ada Lovelace",
				["class"] = "Mage",
				["classToken"] = "MAGE",
				["race"] = "Human",
				["raceToken"] = "Human",
				["faction"] = "Alliance",
				["level"] = 12,
				["realmId"] = "6796",
				["zone"] = "Elwynn Forest",
			},
			["completedQuests"] = { 783, 7 },
			["reputation"] = {
				{ ["name"] = "Stormwind", ["standing"] = "Honored", ["value"] = 7505, ["ceiling"] = 12000 },
			},
			["dumpedAt"] = 1796334000,
			["addonVersion"] = "0.25.0",
		},
		["Grace-6796"] = {
			["character"] = {
				["name"] = "Grace",
				["nameFull"] = "Grace Hopper",
				["class"] = "Hunter",
				["classToken"] = "HUNTER",
				["race"] = "Dwarf",
				["raceToken"] = "Dwarf",
				["faction"] = "Alliance",
				["level"] = 30,
				["realmId"] = "6796",
				["zone"] = "Loch Modan",
			},
			["completedQuests"] = {},
			["dumpedAt"] = 1796334000,
			["addonVersion"] = "0.25.0",
		},
	},
	["last"] = "Ada-6796",
}
