-- A dump-shaped fixture for testing/exploration_capture_gate.py.
-- Four characters, each a different answer the exploration document must give:
--   Probe-6796   partial: a clean rect, an ambiguous geometry, an unmatched rect,
--                a map with no fog rows, an unexplored fogged map, a failed read
--   Clean-6796   one zone, every rectangle named
--   Silent-6796  no exploration section (an older addon, or the section off)
--   NoApi-6796   the capture saw no C_MapExplorationInfo
-- Nothing here is client data: the overlay rows live beside this file and are
-- synthetic, so the fixture proves the arithmetic, not the live table.
NotthottDB = {
  ["schema"] = 2,
  ["characters"] = {
    ["Probe-6796"] = {
      ["character"] = { ["name"] = "Probe", ["level"] = 60, ["clientBuild"] = 70862 },
      ["exploration"] = {
        ["build"] = 70862,
        ["available"] = true,
        ["zones"] = {
          ["1411"] = {
            ["artID"] = 9001,
            ["exploredRects"] = {
              { 10, 10, 0, 0 },
              { 20, 10, 0, 0 },
              { 50, 10, 0, 0 },
              { 99, 10, 0, 0 },
            },
          },
          ["1412"] = {
            ["artID"] = 9002,
            ["exploredRects"] = {},
            ["reason"] = "the client returned no explored fog rectangles for this map",
          },
          ["1413"] = { ["artID"] = 9003, ["exploredRects"] = {} },
          ["1414"] = { ["artID"] = 9003, ["error"] = "GetExploredMapTextures failed: fixture" },
        },
      },
      ["dumpedAt"] = 1796271377,
      ["reason"] = "manual",
      ["addonVersion"] = "0.29.0",
      ["errors"] = {},
    },
    ["Clean-6796"] = {
      ["character"] = { ["name"] = "Clean", ["level"] = 60, ["clientBuild"] = 70862 },
      ["exploration"] = {
        ["build"] = 70862,
        ["available"] = true,
        ["zones"] = {
          ["1415"] = {
            ["artID"] = 9004,
            ["exploredRects"] = { { 80, 10, 0, 0 }, { 90, 10, 0, 0 } },
          },
        },
      },
    },
    ["Silent-6796"] = {
      ["character"] = { ["name"] = "Silent", ["level"] = 60, ["clientBuild"] = 70862 },
    },
    ["NoApi-6796"] = {
      ["character"] = { ["name"] = "NoApi", ["level"] = 60, ["clientBuild"] = 70862 },
      ["exploration"] = {
        ["build"] = 70862,
        ["available"] = false,
        ["reason"] = "C_MapExplorationInfo.GetExploredMapTextures missing",
        ["zones"] = {},
      },
    },
  },
  ["last"] = "Probe-6796",
}
