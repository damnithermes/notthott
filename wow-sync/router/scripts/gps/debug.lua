local root = "/home/ian/notthott/wow-leveling/router/spf/shortest-path-forever"
local driver = assert(loadfile(root .. "/tests/journey_driver.lua"))(root)
local ns = driver.ns
for _, file in ipairs({
	"Data/Routes.lua", "Data/Transports.lua", "Data/Taxi.lua", "Data/Portals.lua",
	"Data/Teleports.lua", "Data/Zones.lua", "Data/Walks.lua", "Data/WalkZones.lua", "Data/TownAreas.lua",
	"Routing/PathGrid.lua", "Routing/Path.lua", "Routing/PathJobs.lua",
}) do
	driver.load(file)
end
ns.UsableTeleports = function()
	return {}, {}, {}
end
ns.KnownTaxiNodes = function()
	return {}
end
local places = ns.Planner.Places(ns.PlanContext.Options({ map = 0, x = 0, y = 0 }, { map = 0, x = 1, y = 1 }))
print("places", #places)
for i, p in ipairs(places) do
	if p.map == nil or p.x == nil or p.y == nil then
		print("BAD", i, p.kind, tostring(p.id), "map", tostring(p.map), "x", tostring(p.x), "y", tostring(p.y), "name", tostring(p.name))
	end
end
for id, node in pairs(ns.TaxiNodes) do
	if node.x == nil or node.y == nil or node.map == nil then
		print("BAD TAXI", id, tostring(node.name), tostring(node.map), tostring(node.x), tostring(node.y))
	end
end
for id, node in pairs(ns.Docks) do
	local p = node.walk or node
	if p.x == nil or p.y == nil or p.map == nil then
		print("BAD DOCK", id, tostring(p.map), tostring(p.x), tostring(p.y))
	end
end
