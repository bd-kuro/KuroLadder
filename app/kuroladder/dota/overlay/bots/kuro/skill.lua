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

return M
