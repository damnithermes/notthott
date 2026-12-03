local root = "/home/ian/notthott/wow-leveling/router/spf/shortest-path-forever"
local driver = assert(loadfile(root .. "/tests/journey_driver.lua"))(root)
local ns = driver.ns
for _, f in ipairs({ "Data/Routes.lua", "Data/Transports.lua", "Data/Taxi.lua", "Data/Portals.lua", "Data/Teleports.lua", "Routing/PathGrid.lua", "Routing/Path.lua", "Routing/PathJobs.lua" }) do
	driver.load(f)
end
print("=== ALLIANCE TAXI NODES (id name x y) ===")
for id, node in pairs(ns.TaxiNodes) do
	if node.faction == "Alliance" or not node.faction then
		print(("%5d %-40s %9.1f %9.1f map=%s"):format(id, tostring(node.name), node.x or 0, node.y or 0, tostring(node.map)))
	end
end
print("=== TAXI PATHS touching Hinterlands/Arathi/nearby nodes ===")
local interesting = {}
for id, node in pairs(ns.TaxiNodes) do
	if node.name and (node.name:find("Arathi") or node.name:find("Hinterland") or node.name:find("Aerie") or node.name:find("Refuge") or node.name:find("Nethergarde") or node.name:find("Ironforge") or node.name:find("Stormwind") or node.name:find("Darnassus")) then
		interesting[id] = node.name
	end
end
for _, path in ipairs(ns.TaxiPaths or {}) do
	if interesting[path.from] or interesting[path.to] then
		print(("%5d -> %-5d  %s -> %s  %ss"):format(path.from, path.to, interesting[path.from] or "?", interesting[path.to] or "?", tostring(path.seconds)))
	end
end
print("=== PORTALS ===")
for id, p in ipairs(ns.Portals) do
	print(("%3d %-35s %s"):format(id, tostring(p.name), tostring(p.kind)))
end
