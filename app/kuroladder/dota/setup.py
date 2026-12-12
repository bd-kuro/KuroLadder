"""Finding Dota 2, installing the pinned bot script, the live-stats config, the console log line, and the lineup file."""

import os
import re
import secrets
import shutil
import time

from . import SCRIPT_VERSION

HERE = os.path.dirname(os.path.abspath(__file__))
UPSTREAM_BOTS = os.path.join(HERE, "upstream", "bots")      # Open Hyper AI bots/ at the pinned commit (MIT)
OVERLAY = os.path.join(HERE, "overlay")
TEMPLATE = os.path.join(HERE, "customize_template.lua")
MARKER = os.path.join("kuro", "KUROLADDER_PIN.txt")
GSI_NAME = "gamestate_integration_kuroladder.cfg"
LOG_NAME = "kuroladder_console.log"
AUTOEXEC_LINE = "con_logfile " + LOG_NAME
# Heroes Open Hyper AI lists as bugged. Bots never pick them.
BLOCKED_HEROES = ["npc_dota_hero_dark_willow", "npc_dota_hero_wisp", "npc_dota_hero_lone_druid", "npc_dota_hero_muerta"]


# --------------------------------------------------------------------------- finding Dota
def steam_dirs():
    out = []
    try:
        import winreg
        for root, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(root, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            out.append(os.path.normpath(winreg.QueryValueEx(k, name)[0]))
                        except OSError:
                            pass
            except OSError:
                pass
    except ImportError:
        pass
    out.append(r"C:\Program Files (x86)\Steam")
    seen, res = set(), []
    for d in out:
        if d.lower() not in seen and os.path.isdir(d):
            seen.add(d.lower()); res.append(d)
    return res


def library_dirs(steam_dir):
    libs = [steam_dir]
    vdf = os.path.join(steam_dir, "steamapps", "libraryfolders.vdf")
    try:
        text = open(vdf, encoding="utf-8", errors="replace").read()
        for m in re.finditer(r'"path"\s*"([^"]+)"', text):
            libs.append(m.group(1).replace("\\\\", "\\"))
    except OSError:
        pass
    return libs


def find_dota(override=""):
    """The 'dota 2 beta' folder, or "" if Dota 2 is not installed."""
    cands = [override] if override else []
    for s in steam_dirs():
        for lib in library_dirs(s):
            cands.append(os.path.join(lib, "steamapps", "common", "dota 2 beta"))
    for c in cands:
        if c and (os.path.isfile(os.path.join(c, "game", "bin", "win64", "dota2.exe")) or os.path.isdir(os.path.join(c, "game", "dota", "cfg"))):
            return os.path.normpath(c)
    return ""


def paths(dota_root):
    g = os.path.join(dota_root, "game", "dota")
    return dict(root=dota_root, game=g, vscripts=os.path.join(g, "scripts", "vscripts"),
                bots=os.path.join(g, "scripts", "vscripts", "bots"),
                customize=os.path.join(g, "scripts", "vscripts", "game", "Customize", "general.lua"),
                cfg=os.path.join(g, "cfg"), gsi_dir=os.path.join(g, "cfg", "gamestate_integration"),
                autoexec=os.path.join(g, "cfg", "autoexec.cfg"),
                logs=[os.path.join(g, LOG_NAME), os.path.join(g, "logs", LOG_NAME), os.path.join(dota_root, "game", LOG_NAME)])


# --------------------------------------------------------------------------- the pinned bot script
# Small additions to Open Hyper AI's own files, put in when the script is installed (so their files stay theirs and a
# new pinned version only needs these anchors checked). Each one hands a decision to kuro/skill.lua, which does
# nothing unless the lineup file gives the bot a skill.
_DESIRE_HOOK = """
-- KuroLadder: how much this bot wants this, by its skill (kuro/skill.lua)
do
	local okKuro, KuroS = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKuro and KuroS and GetDesire then
		local kuroBase = GetDesire
		function GetDesire() return KuroS.Desire('%s', GetBot(), kuroBase()) end
	end
end
"""
_ABILITY_HOOK = """
-- KuroLadder: a weaker player has moments where no spell or item gets used (kuro/skill.lua)
do
	local okKuro, KuroS = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKuro and KuroS then
		local kuroAbility, kuroItem = AbilityUsageThink, ItemUsageThink
		function AbilityUsageThink() if KuroS.Lapse(GetBot()) then return end return kuroAbility() end
		function ItemUsageThink() if KuroS.Lapse(GetBot()) then return end return kuroItem() end
	end
end

"""
_LANING_HOOK = """
-- KuroLadder: when a bot stops laning and starts farming the map, by its skill (kuro/skill.lua)
do
	local okKuro, KuroS = pcall(require, GetScriptDirectory()..'/kuro/skill')
	if okKuro and KuroS then
		local kuroLaning = J.IsInLaningPhase
		function J.IsInLaningPhase()
			local t = KuroS.LaneEnd(GetBot())
			if t == nil then return kuroLaning() end
			return DotaTime() < t
		end
	end
end

"""
_KFARM_HOOK = """
-- KuroLadder: a better core's own farming loop (kuro/farm.lua), while it applies
do
	local okKF, KF = pcall(require, GetScriptDirectory()..'/kuro/farm')
	if okKF and KF and GetDesire and Think then
		local kfDesire, kfThink = GetDesire, Think
		function GetDesire()
			local d = kfDesire()
			local ok, k = pcall(KF.Desire, GetBot(), d)
			if ok and k ~= nil then return k end
			return d
		end
		function Think()
			if KF.Active(GetBot()) then
				local ok = pcall(KF.Think, GetBot())
				if ok then return end
			end
			return kfThink()
		end
	end
end
"""
HOOKS = [  # (file, text to put the addition in front of, or None for the end of the file, addition)
    ("mode_farm_generic.lua", None, _DESIRE_HOOK % "farm"),
    ("mode_push_tower_top_generic.lua", None, _DESIRE_HOOK % "push_top"),
    ("mode_push_tower_mid_generic.lua", None, _DESIRE_HOOK % "push_mid"),
    ("mode_push_tower_bot_generic.lua", None, _DESIRE_HOOK % "push_bot"),
    # between waves a better player takes the nearest camp instead of walking to the next lane
    ("mode_farm_generic.lua", "if bEarlyGame and nDeaths < 5 then", "if bEarlyGame and nDeaths < 5 and not KuroCamps(bot) then", "replace"),
    ("mode_farm_generic.lua", None, _KFARM_HOOK),
    ("mode_farm_generic.lua", "", "local okKuroC, KuroCS = pcall(require, GetScriptDirectory()..'/kuro/skill')\nlocal function KuroCamps(b) return okKuroC and KuroCS ~= nil and KuroCS.PreferCamps(b) end -- KuroLadder: camps between waves\n", "prepend"),
    ("mode_roam_generic.lua", None, _DESIRE_HOOK % "roam"),
    ("mode_ward_generic.lua", None, _DESIRE_HOOK % "ward"),
    ("mode_team_roam_generic.lua", "X.GetDesire = GetDesire", _DESIRE_HOOK % "fight"),
    # a weaker player misses last hits: the timed last hit is skipped for a creep that fails its roll
    ("mode_team_roam_generic.lua", "hTargetCreep = X.GetLastHitCreep()", "hTargetCreep = KuroLastHit(X.GetLastHitCreep())", "replace"),
    ("mode_team_roam_generic.lua", "", "local okKuroL, KuroLS = pcall(require, GetScriptDirectory()..'/kuro/skill')\nlocal function KuroLastHit(c) if okKuroL and KuroLS ~= nil and c ~= nil then return KuroLS.TakeLastHit(GetBot(), c) end return c end -- KuroLadder: missed last hits\n", "prepend"),
    ("ability_item_usage_generic.lua", "X.AbilityLevelUpThink = AbilityLevelUpThink", _ABILITY_HOOK),
    (os.path.join("FunLib", "jmz_func.lua"), "return J", _LANING_HOOK),
]


def apply_hooks(bots_dir):
    for name, anchor, text, *how in HOOKS:
        path = os.path.join(bots_dir, name)
        src = open(path, encoding="utf-8").read()
        if how and how[0] == "replace":
            if src.count(anchor) != 1:
                raise RuntimeError("bot script changed: %s has %d of '%s'" % (name, src.count(anchor), anchor))
            src = src.replace(anchor, text)
        elif how and how[0] == "prepend":
            src = text + src
        elif anchor is None:
            src = src.rstrip("\n") + "\n" + text
        else:
            i = src.rfind(anchor)
            if i < 0:
                raise RuntimeError("bot script changed: %s has no '%s'" % (name, anchor))
            src = src[:i] + text.lstrip("\n") + src[i:]
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(src)


def _copy_script(dest):
    """Open Hyper AI's bots/ folder with our overlay on top, plus a marker with the script version."""
    shutil.copytree(UPSTREAM_BOTS, dest)
    src = os.path.join(OVERLAY, "bots")
    for base, _, files in os.walk(src):
        rel = os.path.relpath(base, src)
        os.makedirs(os.path.join(dest, rel), exist_ok=True)
        for f in files:
            shutil.copy2(os.path.join(base, f), os.path.join(dest, rel, f))
    apply_hooks(dest)
    pin = open(os.path.join(os.path.dirname(UPSTREAM_BOTS), "PINNED.txt"), encoding="utf-8").read().strip()
    with open(os.path.join(dest, MARKER), "w", encoding="utf-8") as f:
        f.write("KuroLadder bot script %s\n%s\n" % (SCRIPT_VERSION, pin))
    return dest


def build_pinned(dest):
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    return _copy_script(dest)


def installed_version(p):
    try:
        first = open(os.path.join(p["bots"], MARKER), encoding="utf-8").readline()
        m = re.search(r"script (\S+)", first)
        return m.group(1) if m else "unknown"
    except OSError:
        return None


def install_script(p):
    """Put our pinned script in vscripts/bots. A bots folder that isn't ours is moved aside, never deleted."""
    have = installed_version(p)
    if have == SCRIPT_VERSION:
        return dict(changed=False, version=have)
    backup = None
    if os.path.isdir(p["bots"]):
        if have is None:
            backup = p["bots"] + "_backup_" + time.strftime("%Y%m%d_%H%M%S")
            os.rename(p["bots"], backup)
        else:
            shutil.rmtree(p["bots"])                # an older copy of our own script
    _copy_script(p["bots"])
    return dict(changed=True, version=SCRIPT_VERSION, backup=backup)


# --------------------------------------------------------------------------- live stats (Game State Integration)
def write_gsi_config(p, port, token):
    os.makedirs(p["gsi_dir"], exist_ok=True)
    text = ('"KuroLadder"\r\n{\r\n\t"uri"\t"http://127.0.0.1:%d/"\r\n\t"timeout"\t"5.0"\r\n\t"buffer"\t"0.5"\r\n'
            '\t"throttle"\t"1.0"\r\n\t"heartbeat"\t"10.0"\r\n\t"auth"\r\n\t{\r\n\t\t"token"\t"%s"\r\n\t}\r\n'
            '\t"data"\r\n\t{\r\n\t\t"provider"\t"1"\r\n\t\t"map"\t"1"\r\n\t\t"player"\t"1"\r\n\t\t"hero"\t"1"\r\n\t}\r\n}\r\n') % (port, token)
    path = os.path.join(p["gsi_dir"], GSI_NAME)
    old = open(path, encoding="utf-8").read() if os.path.isfile(path) else None
    if old != text:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    return path


def new_token():
    return secrets.token_hex(16)


# --------------------------------------------------------------------------- console log
def ensure_autoexec(p):
    """Add one line to autoexec.cfg (kept if the user has their own) so Dota copies its console to a file."""
    path = p["autoexec"]
    text = open(path, encoding="utf-8", errors="replace").read() if os.path.isfile(path) else ""
    if AUTOEXEC_LINE in text:
        return False
    add = ("" if text.endswith("\n") or not text else "\r\n") + "// KuroLadder: copy the console to a file so the app can read bot status lines\r\n" + AUTOEXEC_LINE + "\r\n"
    with open(path, "a", encoding="utf-8", newline="") as f:
        f.write(add)
    return True


def find_log(p):
    best = None
    for c in p["logs"]:
        if os.path.isfile(c) and (best is None or os.path.getmtime(c) > os.path.getmtime(best)):
            best = c
    return best or p["logs"][0]


# --------------------------------------------------------------------------- lineup
def _lua_str(s):
    s = re.sub(r"[\r\n\t]", " ", str(s))[:32]
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _lua_list(items):
    return "{\n" + "".join("    %s,\n" % _lua_str(i) for i in items) + "}"


def render_lineup(lineup_id, radiant_names, dire_names, radiant_heroes=None, dire_heroes=None, template=TEMPLATE,
                  skill=None, knobs=None):
    """Open Hyper AI's Customize file with our names, picks and id. Heroes: internal names or 'Random'."""
    s = open(template, encoding="utf-8").read()

    def sub(pattern, repl):
        nonlocal s
        new, n = re.subn(pattern, lambda m: repl, s, flags=re.S)
        if n != 1:
            raise ValueError("lineup template changed: %s matched %d times" % (pattern, n))
        s = new
    sub(r"Customize\.Allow_AI_GPT_Response = \w+", "Customize.Allow_AI_GPT_Response = false")
    sub(r"Customize\.Ban = \{.*?\n\}", "Customize.Ban = " + _lua_list(BLOCKED_HEROES))
    sub(r"Customize\.Radiant_Heros = \{.*?\n\}", "Customize.Radiant_Heros = " + _lua_list(radiant_heroes or ["Random"]))
    sub(r"Customize\.Dire_Heros = \{.*?\n\}", "Customize.Dire_Heros = " + _lua_list(dire_heroes or ["Random"]))
    sub(r"Customize\.Radiant_Names = \{.*?\n\}", "Customize.Radiant_Names = " + _lua_list(radiant_names or ["Random"]))
    sub(r"Customize\.Dire_Names = \{.*?\n\}", "Customize.Dire_Names = " + _lua_list(dire_names or ["Random"]))
    extra = "Customize.KuroLineupId = %s\n" % _lua_str(lineup_id)
    if skill:           # {"npc_dota_hero_x": mmr, ..., "radiant": team average, "dire": team average}
        extra += "Customize.KuroSkill = {\n" + "".join("    [%s] = %d,\n" % (_lua_str(k), int(v)) for k, v in skill.items()) + "}\n"
    if knobs:
        extra += "Customize.KuroKnobs = {\n" + "".join("    [%s] = %s,\n" % (_lua_str(k), float(v)) for k, v in knobs.items()) + "}\n"
    sub(r"\nreturn Customize", "\n" + extra + "\nreturn Customize")
    return "-- Written by KuroLadder for one game. It is replaced before every game.\n" + s


def write_lineup(p, *a, **kw):
    text = render_lineup(*a, **kw)
    os.makedirs(os.path.dirname(p["customize"]), exist_ok=True)
    if os.path.isfile(p["customize"]):
        head = open(p["customize"], encoding="utf-8", errors="replace").read(200)
        if "KuroLadder" not in head:                     # the user's own Customize file: keep a copy once
            bak = p["customize"] + ".user_backup"
            if not os.path.exists(bak):
                shutil.copy2(p["customize"], bak)
    with open(p["customize"], "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return p["customize"]


def prepare(dota_root, port, token):
    """Everything Dota needs before a game. Returns the paths."""
    p = paths(dota_root)
    install_script(p)
    write_gsi_config(p, port, token)
    # (no console-log line: Dota has no con_logfile command; the replay is the result source)
    return p


def launch_url():
    return "steam://run/570//-gamestateintegration/"
