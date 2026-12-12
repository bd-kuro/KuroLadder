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

-- chance to take a last hit that is there to be taken
function M.LastHitChance(s) return knob("lh_base", 0.40) + knob("lh_gain", 0.50) * s end
-- chance to deny an allied creep that could be denied (real players deny 3-8 by 10 minutes at every medal)
function M.DenyChance(s) return knob("deny_base", 0.35) + knob("deny_gain", 0.25) * s end
-- from this skill (0..1) up, a bot holds its attack until a creep can be killed, instead of hitting it early
function M.PatienceFrom() return knob("patience_from", 0.42) end

-- A knob that runs from one value at skill 0 to another at skill 1: name_lo .. name_hi
local function slope(name, lo, hi, s) local a = knob(name .. "_lo", lo) return a + (knob(name .. "_hi", hi) - a) * s end

-- How much a bot wants a mode (farm, push, roam, ward, fight). Urgent desires (0.9 and up) and "no" are left alone.
local DESIRE = { farm = { 1, 1 }, push = { 1, 1 }, roam = { 1, 1 }, ward = { 1, 1 }, fight = { 1, 1 } }
function M.Desire(kind, bot, d)
	if type(d) ~= "number" or d <= 0 or d >= 0.9 then return d end
	local s = M.Skill(bot)
	local def = DESIRE[kind]
	if s == nil or def == nil then return d end
	return math.min(0.89, d * slope(kind, def[1], def[2], s))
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
