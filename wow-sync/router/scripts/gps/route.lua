-- Offline route query against Shortest Path Forever's shipped walking maps and transport data.
-- Usage: cd /home/ian/notthott/wow-leveling/router/spf/shortest-path-forever && luajit ../gps/route.lua <scenario>
-- Scenarios: first (known Alliance FPs from leveling, no Aerie Peak), none (no FPs),
--            all (every FP known), first-nohs (first, Hearthstone on cooldown).

local scenario = arg[1] or "first"
local root = "/home/ian/notthott/wow-leveling/router/spf/shortest-path-forever"

local driver = assert(loadfile(root .. "/tests/journey_driver.lua"))(root)
local ns = driver.ns

for _, file in ipairs({
	"Data/Routes.lua",
	"Data/Transports.lua",
	"Data/Taxi.lua",
	"Data/Portals.lua",
	"Data/Teleports.lua",
	"Data/Zones.lua",
	"Data/Walks.lua",
	"Data/WalkZones.lua",
	"Data/TownAreas.lua",
	"Routing/PathGrid.lua",
	"Routing/Path.lua",
	"Routing/PathJobs.lua",
}) do
	driver.load(file)
end
for _, map in ipairs({ 0, 1, 2991 }) do
	assert(loadfile(root .. "/tools/load_nav.lua"))(map, root)
end

-- Douglas Falcon: level 45 Human Mage, Alliance, US Normal.
ns.faction, ns.className, ns.class, ns.level = "Alliance", "Mage", "MAGE", 45
ns.speed = tonumber(os.getenv("GPS_SPEED")) or 7 -- yd/s walking; 11.2 for a 60% mount
ns.NowMs = function()
	return 1000000
end

-- Teleports a level 45 Mage can actually cast. Stormwind/Ironforge/Darnassus are
-- trainer spells; Moonglade (18960) is level 60, Horde city teleports are omitted.
local mageSpells = { [3561] = true, [3562] = true, [3565] = true }
if scenario ~= "first-nohs" then
	mageSpells[8690] = true -- Hearthstone, assumed off cooldown
end
ns.teleports, ns.teleportReady = {}, {}
local bindPoint = { map = 0, x = -9003.46, y = 870.031, z = 29.621 } -- bound in Stormwind
for _, teleport in ipairs(ns.Teleports) do
	if mageSpells[teleport.spell] then
		local to = teleport.to or (teleport.bind and bindPoint) or nil
		if to then
			ns.teleports[#ns.teleports + 1] = {
				map = to.map,
				x = to.x,
				y = to.y,
				z = to.z,
				label = teleport.bind and "Stormwind (bound)" or nil,
				bind = teleport.bind,
				spell = teleport.spell,
				item = teleport.item,
				cast = 10000,
			}
			-- 0 means ready now (Lua treats 0 as truthy); a future ms value is a cooldown wait.
			ns.teleportReady[#ns.teleports] = 0
		end
	end
end
ns.UsableTeleports = function()
	return ns.teleports, ns.teleportReady, {}
end

-- Flight points. Flight masters have no level requirement, so the likely-known set
-- is driven by where a level 45 Alliance character has actually been, not by zone level.
local function idOf(name)
	for id, node in pairs(ns.TaxiNodes) do
		if node.name == name then
			return id
		end
	end
end

local likelyNames = {
	"Stormwind, Elwynn",
	"Ironforge, Dun Morogh",
	"Thelsamar, Loch Modan",
	"Menethil Harbor, Wetlands",
	"Sentinel Hill, Westfall",
	"Lakeshire, Redridge",
	"Darkshire, Duskwood",
	"Booty Bay, Stranglethorn",
	"Southshore, Hillsbrad",
	"Refuge Pointe, Arathi", -- Alliance gateway into the Hinterlands
	"Morgan's Vigil, Burning Steppes",
	"Thorium Point, Searing Gorge",
	"Farholde Keep, Riverglades",
	"Nethergarde Keep, Blasted Lands",
	"Astranaar, Ashenvale",
	"Auberdine, Darkshore",
	"Rut'theran Village, Teldrassil",
	"Chillwind Camp, Western Plaguelands",
}
local tickedNames = {
	"Stormwind, Elwynn", "Ironforge, Dun Morogh", "Thelsamar, Loch Modan",
	"Menethil Harbor, Wetlands", "Refuge Pointe, Arathi", "Southshore, Hillsbrad",
	"Lakeshire, Redridge", "Darkshire, Duskwood", "Sentinel Hill, Westfall",
	"Booty Bay, Stranglethorn", "Nethergarde Keep, Blasted Lands",
	"Farholde Keep, Riverglades", "Thorium Point, Searing Gorge",
	"Morgan's Vigil, Burning Steppes", "Chillwind Camp, Western Plaguelands",
}
ns.known = {}
if scenario == "ticked" then
	for _, name in ipairs(tickedNames) do
		local id = idOf(name)
		if id then
			ns.known[id] = true
		end
	end
elseif scenario == "all" then
	for id in pairs(ns.TaxiNodes) do
		ns.known[id] = true
	end
elseif scenario == "first" or scenario == "first-nohs" then
	for _, name in ipairs(likelyNames) do
		local id = idOf(name)
		if id then
			ns.known[id] = true
		end
	end
end
ns.KnownTaxiNodes = function()
	return ns.known
end
ns.db.unknownFlightNotice = true

-- Stormwind (Teleport: Stormwind landing) -> Aerie Peak flight master.
local gx = tonumber(os.getenv("GPS_X")) or 283.74
local gy = tonumber(os.getenv("GPS_Y")) or -2002.76
local fx = tonumber(os.getenv("GPS_FROM_X")) or -9003.46
local fy = tonumber(os.getenv("GPS_FROM_Y")) or 870.031
local from = { map = 0, x = fx, y = fy }
local to = { map = 0, x = gx, y = gy }

local options = ns.PlanContext.Options(from, to)
options.unknownFlightNotice = true
options.hearthMinimumSavings = 0
options.teleportMinimumSavings = 0
options.walkSpeed = ns.speed

local plan = assert(ns.Planner.Plan(options), "no route found")
local total = (plan.arrive - options.now) / 1000
print(("SCENARIO %s | known FPs %d | teleports %d | total %.1f s"):format(
	scenario, (function()
		local n = 0
		for _ in pairs(ns.known) do
			n = n + 1
		end
		return n
	end)(), #ns.teleports, total
))
for i, leg in ipairs(plan.legs) do
	local function place(p)
		if not p then
			return "?"
		end
		local name = p.label or p.name or p.kind or "?"
		return ("%s(#%s m%s %.0f,%.0f)"):format(name, tostring(p.id or ""), tostring(p.map), p.x or 0, p.y or 0)
	end
	local secs = (leg.arrive - leg.depart) / 1000
	print(("%2d. %-9s %7.1fs %6.0fyd  %-42s -> %-42s"):format(
		i, leg.mode or "?", secs, leg.yards or 0, place(leg.from), place(leg.to)
	))
end
if plan.unknownFlight then
	print("NOTE: a faster route exists if additional flight points are discovered")
end
print(("KNOWN FP NAMES:"):format())
for id in pairs(ns.known) do
	local node = ns.TaxiNodes[id]
	if node then
		print("  " .. id .. " " .. tostring(node.name))
	end
end
