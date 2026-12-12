-- KuroLadder report hook (test version 0.1). Prints status lines to the console only.
-- Lines start with "[KUROLADDER]" so the app can find them in console.log.
local R = {}
local VERSION = "0.6"
local loaded = false
local lastBeat = -1000
local ended = false

local function safe(f, ...)
	local ok, v = pcall(f, ...)
	if ok then return v end
	return nil
end

local function num(v)
	if v == nil then return "null" end
	return string.format("%.0f", v)
end

local function teamName(t)
	if t == TEAM_RADIANT then return "radiant" end
	if t == TEAM_DIRE then return "dire" end
	return tostring(t)
end

local function playersLine()
	local parts = {}
	local ids = safe(GetTeamPlayers, GetTeam()) or {}
	for i, pid in ipairs(ids) do
		local unit = safe(GetTeamMember, i)
		local hero = safe(GetSelectedHeroName, pid) or "?"
		local bot = safe(IsPlayerBot, pid)
		local lh, dn, nw, lvl = nil, nil, nil, nil
		if unit ~= nil then
			lh = safe(function() return unit:GetLastHits() end)
			dn = safe(function() return unit:GetDenies() end)
			nw = safe(function() return unit:GetNetWorth() end)
			lvl = safe(function() return unit:GetLevel() end)
		end
		parts[#parts + 1] = string.format('{"pid":%s,"bot":%s,"hero":"%s","k":%s,"d":%s,"a":%s,"lh":%s,"dn":%s,"nw":%s,"lvl":%s}',
			num(pid), tostring(bot == true), tostring(hero),
			num(safe(GetHeroKills, pid)), num(safe(GetHeroDeaths, pid)), num(safe(GetHeroAssists, pid)),
			num(lh), num(dn), num(nw), num(lvl))
	end
	return "[" .. table.concat(parts, ",") .. "]"
end

function R.Think()
	local team = teamName(GetTeam())
	if not loaded then
		loaded = true
		local lineup, lineupId = "none", "none"
		local ok, c = pcall(require, "game/Customize/general")
		if ok and type(c) == "table" then
			local names = (GetTeam() == TEAM_RADIANT) and c.Radiant_Names or c.Dire_Names
			if type(names) == "table" then lineup = table.concat(names, "|") end
			if type(c.KuroLineupId) == "string" then lineupId = c.KuroLineupId end
		end
		print(string.format('[KUROLADDER] LOADED {"v":"%s","team":"%s","mode":%s,"lineup_id":"%s","lineup":"%s","http":"%s","http_vm":"%s","http_remote":"%s"}',
			VERSION, team, num(safe(GetGameMode)), lineupId, lineup,
			type(CreateHTTPRequest), type(CreateHTTPRequestScriptVM), type(CreateRemoteHTTPRequest)))
	end
	if ended then return end
	local t = safe(DotaTime) or 0
	local state = safe(GetGameState)
	local anc = safe(GetAncient, GetTeam())
	local hp = nil
	if anc ~= nil then hp = safe(function() return anc:GetHealth() end) end
	local finished = (state == GAME_STATE_POST_GAME) or (hp ~= nil and hp <= 0 and t > 60)
	if finished then
		ended = true
		local lost = (hp ~= nil and hp <= 0)
		print(string.format('[KUROLADDER] END {"team":"%s","time":%s,"ancient_hp":%s,"state":%s,"lost":%s,"players":%s}',
			team, num(t), num(hp), num(state), tostring(lost), playersLine()))
		return
	end
	if t - lastBeat >= 60 then
		lastBeat = t
		print(string.format('[KUROLADDER] BEAT {"team":"%s","time":%s,"state":%s,"ancient_hp":%s,"players":%s}',
			team, num(t), num(state), num(hp), playersLine()))
	end
end

return R
