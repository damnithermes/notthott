-- SPDX-License-Identifier: GPL-3.0-or-later
-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.

-- Diagnostic denominators, not a model update. The kill rule is pinned to
-- dungeon-plan's shipped Forever rule (mob base below player, js_round, elite x2).
-- No rested/group/bonus correction: multiplier exposes their combined effect.
local _, ns = ...
local floor, min = math.floor, math.min
local function zeroDiff(l)
    if l <= 7 then return 5 elseif l <= 9 then return 6 elseif l <= 11 then return 7
    elseif l <= 15 then return 8 elseif l <= 19 then return 9 elseif l <= 29 then return 11
    elseif l <= 39 then return 12 elseif l <= 44 then return 13 elseif l <= 49 then return 14
    elseif l <= 54 then return 15 elseif l <= 59 then return 16 end
    return 17
end
local function greyLevel(l)
    if l <= 5 then return 0 end
    if l <= 39 then return l - floor(l / 10) - 5 end
    if l <= 59 then return l - floor(l / 5) - 1 end
    return l - 9
end
ns.ObservedXp = {}
function ns.ObservedXp.expected(kind, level, mob, questId)
    if type(level) ~= "number" or level <= 0 then return end
    if kind == "quest" then
        local q = ns.ObservedQuestXp and ns.ObservedQuestXp[questId]
        if not q then return end
        local diff = level - q[1]
        local share = 1
        if diff >= 8 then share = 0.5 elseif diff == 7 then share = 0.6 elseif diff == 6 then share = 0.8 end
        return floor(q[2] * share + 0.5), ns.ObservedQuestXpSource
    end
    if kind ~= "kill" or not mob or type(mob.level) ~= "number"
        or mob.level <= 0 or type(mob.elite) ~= "boolean" then return end
    local m, xp = mob.level, 0
    if m >= level then xp = (level * 5 + 45) * (1 + 0.05 * min(m - level, 4))
    elseif m > greyLevel(level) then xp = (m * 5 + 45) * (1 - (level - m) / zeroDiff(level)) end
    return floor(xp + 0.5) * (mob.elite and 2 or 1), "Forever kill baseline v1 (unbonused solo)"
end
