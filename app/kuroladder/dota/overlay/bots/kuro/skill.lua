-- KuroLadder skill layer. Each bot gets an MMR from the lineup file (by hero, else its team's average).
-- No lineup skill table = layer off, and Open Hyper AI plays as it normally does.
local M = {}
local C = nil
local ok, c = pcall(require, "game/Customize/general")
if ok and type(c) == "table" then C = c end

function M.MMR(bot)
	local t = C and C.KuroSkill
	if type(t) ~= "table" then return nil end
	local v = t[bot:GetUnitName()]
	if v == nil then
		if bot:GetTeam() == TEAM_RADIANT then v = t.radiant else v = t.dire end
	end
	return tonumber(v)
end

-- 0 (bottom of Herald) .. 1 (top of Immortal)
function M.Skill(bot)
	local m = M.MMR(bot)
	if m == nil then return nil end
	return math.max(0, math.min(1, m / 6000))
end

local function knob(name, default)
	local k = C and C.KuroKnobs
	if type(k) == "table" and tonumber(k[name]) then return tonumber(k[name]) end
	return default
end

M.Knob = knob

-- chance to take a last hit that is there to be taken
function M.LastHitChance(s) return math.min(1, knob("lh_base", 0.76) + knob("lh_gain", 0.4) * s) end
-- One roll per creep: on a miss this bot does not get its timed hit on that creep (it may still die to a stray attack).
function M.TakeLastHit(bot, creep)
	local s = M.Skill(bot)
	if s == nil then return creep end
	if creep.kuroRolledLH == nil then
		creep.kuroRolledLH = true
		if RandomFloat(0, 1) > M.LastHitChance(s) then creep.kuroSkipLH = true end
	end
	if creep.kuroSkipLH then return nil end
	return creep
end
-- chance to deny an allied creep that could be denied (real players deny 3-8 by 10 minutes at every medal)
function M.DenyChance(s) return knob("deny_base", 0.35) + knob("deny_gain", 0.25) * s end
-- from this skill (0..1) up, a bot holds its attack until a creep can be killed, instead of hitting it early
function M.PatienceFrom() return knob("patience_from", 0.42) end

-- A knob that runs from one value at skill 0 to another at skill 1: name_lo .. name_hi
local function slope(name, lo, hi, s) local a = knob(name .. "_lo", lo) return a + (knob(name .. "_hi", hi) - a) * s end

-- How much a bot wants a mode (farm, push, roam, ward, fight). Urgent desires (0.9 and up) and "no" are left alone.
local DESIRE = { farm = { 1, 1 }, push = { 1, 1 }, roam = { 1, 1 }, ward = { 1, 1 }, fight = { 1, 1 } }
local PUSH_LANE = { push_top = LANE_TOP, push_mid = LANE_MID, push_bot = LANE_BOT }
local LANE_WORD = { push_top = "top", push_mid = "mid", push_bot = "bot" }

local function aliveCount(team)
	local n = 0
	for _, pid in pairs(GetTeamPlayers(team)) do
		if IsHeroAlive(pid) then n = n + 1 end
	end
	return n
end

-- Calls: what a player would say or ping to their team. One call per team every so often, never spam.
local lastCall = {}
function M.Call(bot, text, loc)
	local team, t = bot:GetTeam(), DotaTime()
	if lastCall[team] ~= nil and t - lastCall[team] < knob("call_gap", 45) then return end
	lastCall[team] = t
	if knob("calls", 1) ~= 1 then return end
	bot:ActionImmediate_Chat(text, false)
	if loc ~= nil then bot:ActionImmediate_Ping(loc.x, loc.y, true) end
end

-- Objectives: with a clear numbers lead after the laning stage, a better team goes for a tower instead of drifting.
local function objective(kind, bot, d, s)
	local lane = PUSH_LANE[kind]
	if lane == nil or DotaTime() < 60 * knob("objective_from", 10) or not bot:IsAlive() then return d end
	if bot:GetHealth() < 0.5 * bot:GetMaxHealth() then return d end
	local lead = aliveCount(bot:GetTeam()) - aliveCount(GetOpposingTeam())
	-- Late on, nobody waits for a pick-off any more: first any lead will do, then being level, so games end when
	-- real ones do (about 33 minutes at the top of the ladder, about 40 at the bottom).
	local t, need = DotaTime() / 60, knob("objective_lead", 2)
	local late = knob("late_lo", 31) + (knob("late_hi", 26) - knob("late_lo", 31)) * s
	if t > late then need = 1 end
	if t > late + knob("late_all", 7) then need = 0 end
	if lead < need then return d end
	if bot.laneToPush ~= nil and bot.laneToPush ~= lane then return d end
	if bot.laneToPush == nil and lead < 2 and lane ~= LANE_MID then return d end      -- no agreed lane: go mid together
	local want = slope("objective", 0.55, 0.86, s)
	if t > late then want = math.max(want, knob("late_want", 0.7)) end
	if want > d then
		M.Call(bot, "push " .. LANE_WORD[kind] .. ", " .. (5 - aliveCount(GetOpposingTeam())) .. " of them are dead", GetLaneFrontLocation(bot:GetTeam(), lane, 0))
		return want
	end
	return d
end

-- Split push: with the teams even, a better offlaner (and at the top, the carry) takes a stretch to push the side
-- lane nearest to them, so the other team has to send someone. Comes in minute-long stretches, never into heroes.
local function split(kind, bot, d, s)
	local lane = PUSH_LANE[kind]
	if lane == nil or lane == LANE_MID or not bot:IsAlive() then return d end
	local t = DotaTime()
	if t < 60 * knob("split_from", 15) then return d end
	local pos = bot.assignedRole or 1
	if not (pos == 3 or (pos == 1 and s >= knob("split_carry_from", 0.6))) then return d end
	local share = (s - knob("split_skill", 0.3)) * knob("split_share", 0.7)
	if share <= 0 then return d end
	local minute = math.floor(t / 60)
	if ((minute * 6007 + bot:GetPlayerID() * 7919 + 3) % 100) / 100 >= share then return d end
	if math.abs(aliveCount(bot:GetTeam()) - aliveCount(GetOpposingTeam())) > 1 then return d end
	if bot:GetHealth() < 0.6 * bot:GetMaxHealth() then return d end
	if GetLaneFrontAmount(bot:GetTeam(), lane, false) > knob("split_depth", 0.75) then return d end
	local foes = bot:GetNearbyHeroes(1600, true, BOT_MODE_NONE)
	if foes ~= nil and #foes > 0 then return d end
	local other = lane == LANE_TOP and LANE_BOT or LANE_TOP
	local here = GetUnitToLocationDistance(bot, GetLaneFrontLocation(bot:GetTeam(), lane, 0))
	if GetUnitToLocationDistance(bot, GetLaneFrontLocation(bot:GetTeam(), other, 0)) < here then return d end
	local want = slope("split", 0.5, 0.72, s)
	if want > d then
		M.Call(bot, "pushing " .. LANE_WORD[kind] .. ", keep them busy", GetLaneFrontLocation(bot:GetTeam(), lane, 0))
		return want
	end
	return d
end

-- Camps between waves (see the addition in mode_farm_generic.lua): from this skill up, a core with no lane creeps
-- nearby goes to the nearest jungle camp. Below it, Open Hyper AI's own early-game rule (walk to a safe lane).
function M.PreferCamps(bot)
	local s = M.Skill(bot)
	return s ~= nil and s >= knob("camps_from", 2)
end
-- Test games only (knob trace=1): once a second note which mode the bot is in, and at 10:00, 20:00 and 30:00 say the
-- shares in all chat, where the replay keeps them. Never on in a ladder game.
local MODE_NAMES = nil
local function modeName(m)
	if MODE_NAMES == nil then
		MODE_NAMES = {}
		for name, v in pairs({ laning = BOT_MODE_LANING, attack = BOT_MODE_ATTACK, roam = BOT_MODE_ROAM, retreat = BOT_MODE_RETREAT, shop = BOT_MODE_SECRET_SHOP,
			sideshop = BOT_MODE_SIDE_SHOP, pushT = BOT_MODE_PUSH_TOWER_TOP, pushM = BOT_MODE_PUSH_TOWER_MID, pushB = BOT_MODE_PUSH_TOWER_BOT,
			defT = BOT_MODE_DEFEND_TOWER_TOP, defM = BOT_MODE_DEFEND_TOWER_MID, defB = BOT_MODE_DEFEND_TOWER_BOT, assemble = BOT_MODE_ASSEMBLE,
			teamroam = BOT_MODE_TEAM_ROAM, farm = BOT_MODE_FARM, defally = BOT_MODE_DEFEND_ALLY, evasive = BOT_MODE_EVASIVE_MANEUVERS,
			roshan = BOT_MODE_ROSHAN, item = BOT_MODE_ITEM, ward = BOT_MODE_WARD, rune = BOT_MODE_RUNE, outpost = BOT_MODE_OUTPOST, none = BOT_MODE_NONE }) do
			if v ~= nil then MODE_NAMES[v] = name end
		end
	end
	return MODE_NAMES[m] or tostring(m)
end
local function track(bot)
	local t = DotaTime()
	if t < 0 or not bot:IsHero() or bot:IsIllusion() then return end
	if bot.kuroTrackAt ~= nil and t - bot.kuroTrackAt < 1 then return end
	bot.kuroTrackAt = t
	bot.kuroModes = bot.kuroModes or {}
	local name = bot:IsAlive() and modeName(bot:GetActiveMode()) or "dead"
	bot.kuroModes[name] = (bot.kuroModes[name] or 0) + 1
	local window = math.floor(t / 600)
	if bot.kuroWindow == nil then bot.kuroWindow = window end
	if window ~= bot.kuroWindow and window <= 3 then
		-- only the three richest on each team speak (the cores), with their five biggest shares, so it fits on screen
		local richer = 0
		for i = 1, 5 do
			local mate = GetTeamMember(i)
			if mate ~= nil and mate ~= bot and mate:GetNetWorth() > bot:GetNetWorth() then richer = richer + 1 end
		end
		if richer < 3 then
			local list, total = {}, 0
			for n, c in pairs(bot.kuroModes) do list[#list + 1] = { n, c } total = total + c end
			table.sort(list, function(x, y) return x[2] > y[2] end)
			local parts = {}
			for i = 1, math.min(6, #list) do parts[#parts + 1] = list[i][1] .. math.floor(100 * list[i][2] / math.max(1, total) + 0.5) end
			local hooks = 0
			for _, c in pairs(bot.kuroHooks or {}) do hooks = hooks + 1 end
			bot:ActionImmediate_Chat("KL" .. bot.kuroWindow .. " " .. string.sub(bot:GetUnitName(), 15, 20) .. " " .. table.concat(parts, " ") .. " h" .. hooks, true)
		end
		bot.kuroModes = {}
		bot.kuroWindow = window
	end
end

function M.Track(bot)
	if knob("trace", 0) == 1 then pcall(track, bot) end
end

function M.Desire(kind, bot, d)
	if knob("trace", 0) == 1 then
		bot.kuroHooks = bot.kuroHooks or {}
		bot.kuroHooks[kind] = (bot.kuroHooks[kind] or 0) + 1
	end
	if type(d) ~= "number" or d >= 0.9 then return d end
	local s = M.Skill(bot)
	if s == nil then return d end
	local base = PUSH_LANE[kind] and "push" or kind
	local def = DESIRE[base]
	if def == nil then return d end
	if d > 0 then d = math.min(0.89, d * slope(base, def[1], def[2], s)) end
	if PUSH_LANE[kind] and knob("objectives", 1) == 1 then
		local ok, v = pcall(objective, kind, bot, d, s)
		if ok and type(v) == "number" then d = v end
	end
	if PUSH_LANE[kind] and knob("split", 0) == 1 then
		local ok, v = pcall(split, kind, bot, d, s)
		if ok and type(v) == "number" then d = v end
	end
	return d
end

-- When laning ends (seconds on the game clock): lane_end_lo .. lane_end_hi, in minutes. Not set = Open Hyper AI's own rule
-- (10 minutes, or up to 14 while a bot is under 8000 net worth).
function M.LaneEnd(bot)
	local s = M.Skill(bot)
	if s == nil or knob("lane_end_lo", nil) == nil then return nil end
	return 60 * slope("lane_end", 14, 10, s)
end

-- Lapses: the share of the time a bot uses no spell or item at all, in short stretches.
function M.Lapse(bot)
	local s = M.Skill(bot)
	if s == nil then return false end
	local share = slope("lapse", 0, 0, s)
	if share <= 0 then return false end
	local t = DotaTime()
	if bot.kuroLapseUntil and t < bot.kuroLapseUntil then return true end
	if bot.kuroLapseRoll == nil or t >= bot.kuroLapseRoll then
		bot.kuroLapseRoll = t + 3.0
		if RandomFloat(0, 1) < 0.5 then
			bot.kuroLapseUntil = t + math.min(3.0, 6.0 * share)
			return true
		end
	end
	return false
end

return M
