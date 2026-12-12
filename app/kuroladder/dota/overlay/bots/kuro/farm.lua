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

-- What to hit next: { kind = "lane", creeps = {...} } or { kind = "camp", idx, loc } or nil
local function pick(bot)
	local towers = bot:GetNearbyTowers(1300, true)
	if towers == nil or #towers == 0 then
		local lane = bot:GetNearbyLaneCreeps(1500, true)
		if lane ~= nil and #lane > 0 then return { kind = "lane", creeps = lane } end
	end
	local minute, best, bestD = math.floor(DotaTime() / 60), nil, knob("kfarm_range", 5200)
	for i, c in ipairs(ownCamps(bot)) do
		if campOk(bot, c) and cleared[i] ~= minute then
			local d = GetUnitToLocationDistance(bot, c.location)
			if d < bestD then best, bestD = i, d end
		end
	end
	if best ~= nil then return { kind = "camp", idx = best, loc = camps[best].location } end
	return nil
end

-- The desire to farm this way right now, or nil to leave it to Open Hyper AI.
function F.Desire(bot, base)
	bot.kuroFarm = nil
	if not (okS and S) then return nil end
	local s = S.Skill(bot)
	if s == nil or s < knob("kfarm_from", 2) then return nil end
	if type(base) == "number" and base >= 0.9 then return nil end          -- running from something: their call
	local t = DotaTime()
	if t < 60 * knob("kfarm_start", 7) or t > 60 * knob("kfarm_end", 32) then return nil end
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
	local d = GetUnitToLocationDistance(bot, target.loc)
	if d > 450 then
		bot:Action_MoveToLocation(target.loc)
		return
	end
	local neutrals = bot:GetNearbyNeutralCreeps(800)
	local u = neutrals and weakest(neutrals) or nil
	if u == nil then
		cleared[target.idx] = math.floor(DotaTime() / 60)                    -- empty: look elsewhere until the next minute
		return
	end
	bot:SetTarget(u)
	bot:Action_AttackUnit(u, true)
end

return F
