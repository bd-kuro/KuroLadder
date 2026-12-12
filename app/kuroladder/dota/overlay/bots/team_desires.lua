-- KuroLadder: only adds a TeamThink hook for status reporting. All desire functions are left to the defaults.
local ok, Kuro = pcall(require, GetScriptDirectory() .. "/kuro/report")
function TeamThink()
	if ok and Kuro then pcall(Kuro.Think) end
end
