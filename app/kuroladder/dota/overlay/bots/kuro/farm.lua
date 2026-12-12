-- KuroLadder farming routine. What a good core does after the lanes break up: take the creep wave that is near,
-- and between waves clear the nearest jungle camp on its own side, without stopping to think in between.
-- Open Hyper AI's own farm mode keeps running for everything else; this only takes over while it applies
-- (see the addition at the end of mode_farm_generic.lua). Off unless the lineup's knobs turn it on for a skill.
local F = {}
local okS, S = pcall(require, GetScriptDirectory() .. '/kuro/skill')
local cleared = {}          -- camp index -> the game minute it was found empty (camps come back on the minute)
local camps = nil

local function knob(name, default)
	if okS and S and S.Knob then return S.Knob(name, default) end
	return default
end

local function ownCamps(bot)
	if camps == nil then
		camps = {}
		local okC, list = pcall(GetNeutralSpawners)
		if okC and type(list) == "table" then
			for _, c in pairs(list) do
				if type(c) == "table" and c.location ~= nil then camps[#camps + 1] = c end
			end
		end
	end
	return camps
end

local function campOk(bot, c)
	if c.team ~= bot:GetTeam() then return false end
	local lvl = bot:GetLevel()
	if c.type == "ancient" and lvl < 12 then return false end
	if c.type == "large" and lvl < 7 then return false end
	return true
end

local function safe(bot)
	if not bot:IsAlive() or bot:IsChanneling() then return false end
	if bot:GetHealth() < knob("kfarm_hp", 0.45) * bot:GetMaxHealth() then return false end
	local foes = bot:GetNearbyHeroes(1500, true, BOT_MODE_NONE)
	if foes ~= nil and #foes > 0 then return false end
	return true
end

-- The nearest lane whose creeps are fighting somewhere safe for this bot: on its own side of the map, no enemy tower
-- on top of them, no enemy hero in sight there.
local LANES = { LANE_TOP, LANE_MID, LANE_BOT }
local function safeLane(bot)
	local best, bestD, bestLoc = nil, knob("kfarm_lane_range", 4500), nil
	for _, lane in ipairs(LANES) do
		if GetLaneFrontAmount(bot:GetTeam(), lane, false) <= knob("kfarm_lane_depth", 0.62) then
			local loc = GetLaneFrontLocation(bot:GetTeam(), lane, 0)
			local d = GetUnitToLocationDistance(bot, loc)
			if d < bestD then best, bestD, bestLoc = lane, d, loc end
		end
	end
	return best, bestLoc, bestD
end

local function nearestCamp(bot, range)
	local minute, best, bestD = math.floor(DotaTime() / 60), nil, range
	for i, c in ipairs(ownCamps(bot)) do
		if campOk(bot, c) and cleared[i] ~= minute then
			local d = GetUnitToLocationDistance(bot, c.location)
			if d < bestD then best, bestD = i, d end
		end
	end
	return best
end

-- What to hit next: { kind = "lane", creeps } / { kind = "walk", loc } / { kind = "camp", idx, loc } / nil.
-- The pattern good cores play: hit the wave, and every so often step out to the camp beside the lane and come back.
-- How often depends on the seat: a carry about every 30 seconds, a mid every 50, an offlaner every 75.
local function startCamp(bot, idx, t)
	bot.kuroCamp = { idx = idx, at = t }
	return { kind = "camp", idx = idx, loc = camps[idx].location }
end

local function pick(bot)
	local t = DotaTime()
	if bot.kuroCamp ~= nil then                                           -- a camp already started is finished (within reason)
		if t - bot.kuroCamp.at < knob("kfarm_camp_time", 35) and cleared[bot.kuroCamp.idx] ~= math.floor(t / 60) then
			return { kind = "camp", idx = bot.kuroCamp.idx, loc = camps[bot.kuroCamp.idx].location }
		end
		bot.kuroCamp, bot.kuroCampDone = nil, t
	end
	local pos = bot.assignedRole or 1
	local cycle = pos == 1 and knob("kfarm_cycle1", 30) or pos == 2 and knob("kfarm_cycle2", 50) or knob("kfarm_cycle3", 75)
	local due = t - (bot.kuroCampDone or 0) > cycle
	local towers = bot:GetNearbyTowers(1300, true)
	local nearTower = towers ~= nil and #towers > 0
	local creeps = (not nearTower) and bot:GetNearbyLaneCreeps(1500, true) or nil
	if creeps ~= nil and #creeps > 0 then
		if due then
			local near = nearestCamp(bot, knob("kfarm_hop", 2600))
			if near ~= nil then return startCamp(bot, near, t) end
		end
		return { kind = "lane", creeps = creeps }
	end
	if due then
		local near = nearestCamp(bot, knob("kfarm_near", 3000))
		if near ~= nil then return startCamp(bot, near, t) end
	end
	local lane, loc, d = safeLane(bot)
	if lane ~= nil and d < knob("kfarm_back", 3200) then return { kind = "walk", loc = loc } end
	local far = nearestCamp(bot, knob("kfarm_range", 5200))
	if far ~= nil then return startCamp(bot, far, t) end
	if lane ~= nil then return { kind = "walk", loc = loc } end
	return nil
end

-- How much of the time a bot of this skill farms this way: none at the bottom, all of it at the top. Decided a
-- minute at a time so it comes in stretches, like a player who sometimes remembers and sometimes drifts.
local function onNow(bot, s)
	local share = (s - knob("kfarm_from", 0.12)) / math.max(0.01, knob("kfarm_full", 0.95) - knob("kfarm_from", 0.12))
	-- the carry lives in the jungle between waves; mid and offlane do it less (real games: about half and a third as many camps)
	local pos = bot.assignedRole or 1
	share = share * (pos == 1 and 1 or pos == 2 and knob("kfarm_pos2", 0.6) or knob("kfarm_pos3", 0.4))
	if share >= 1 then return true end
	if share <= 0 then return false end
	local minute = math.floor(DotaTime() / 60)
	local roll = ((minute * 7919 + bot:GetPlayerID() * 104729 + 13) % 100) / 100
	return roll < share
end

-- The desire to farm this way right now, or nil to leave it to Open Hyper AI.
function F.Desire(bot, base)
	bot.kuroFarm = nil
	if not (okS and S) then return nil end
	local s = S.Skill(bot)
	if s == nil then return nil end
	if type(base) == "number" and base >= 0.9 then return nil end          -- running from something: their call
	local t = DotaTime()
	-- Drifting: after the lanes break up a weak player spends stretches doing nothing useful (stands, wanders a
	-- little). Most of it at the bottom of the ladder, none from about Crusader up. Never with an enemy in sight.
	local drift = knob("drift_lo", 0.2) * (1 - s / math.max(0.01, knob("drift_until", 0.3)))
	if drift > 0 and t > 600 and t < 60 * knob("kfarm_end", 32) then
		local chunk = math.floor(t / 6)
		if ((chunk * 7919 + bot:GetPlayerID() * 104729 + 7) % 100) / 100 < drift and safe(bot) then
			bot.kuroFarm = { kind = "idle" }
			return knob("drift_desire", 0.6)
		end
	end
	if not onNow(bot, s) then return nil end
	local start = knob("kfarm_start_lo", 12) + (knob("kfarm_start_hi", 7) - knob("kfarm_start_lo", 12)) * s
	if t < 60 * start or t > 60 * knob("kfarm_end", 32) then return nil end
	if (bot.assignedRole or 1) > 3 then return nil end
	if not safe(bot) then return nil end
	local target = pick(bot)
	if target == nil then return nil end
	bot.kuroFarm = target
	return knob("kfarm_desire", 0.7)
end

function F.Active(bot)
	return bot.kuroFarm ~= nil
end

local function weakest(list)
	local best, hp = nil, 1e9
	for _, u in pairs(list) do
		if u ~= nil and not u:IsNull() and u:IsAlive() and u:GetHealth() < hp then best, hp = u, u:GetHealth() end
	end
	return best
end

function F.Think(bot)
	local target = bot.kuroFarm
	if target == nil then return end
	if target.kind == "lane" then
		local u = weakest(target.creeps)
		if u ~= nil then
			bot:SetTarget(u)
			bot:Action_AttackUnit(u, true)
		end
		return
	end
	if target.kind == "idle" then
		if bot.kuroIdleAt == nil or DotaTime() - bot.kuroIdleAt > 3 then
			bot.kuroIdleAt = DotaTime()
			bot:Action_MoveToLocation(bot:GetLocation() + RandomVector(180))
		end
		return
	end
	if target.kind == "walk" then
		bot:Action_MoveToLocation(target.loc)
		return
	end
	local d = GetUnitToLocationDistance(bot, target.loc)
	if d > 450 then
		bot:Action_MoveToLocation(target.loc)
		return
	end
	local neutrals = bot:GetNearbyNeutralCreeps(800)
	local u = neutrals and weakest(neutrals) or nil
	if u == nil then
		cleared[target.idx] = math.floor(DotaTime() / 60)                    -- empty: look elsewhere until the next minute
		bot.kuroCamp, bot.kuroCampDone = nil, DotaTime()
		return
	end
	bot:SetTarget(u)
	bot:Action_AttackUnit(u, true)
end

return F
