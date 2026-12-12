"""Tests for the Dota foundation. Run from kuroladder_dota:  python -m pytest dota/tests -q   (or python dota/tests/test_dota.py)"""
import json, os, socket, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from dota import setup, watch, SCRIPT_VERSION


def fake_dota(tmp):
    root = os.path.join(tmp, "dota 2 beta")
    os.makedirs(os.path.join(root, "game", "dota", "cfg"))
    os.makedirs(os.path.join(root, "game", "dota", "scripts", "vscripts", "game"))
    return root


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def test_install_and_lineup():
    with tempfile.TemporaryDirectory() as tmp:
        root = fake_dota(tmp)
        assert setup.find_dota(root) == os.path.normpath(root)
        p = setup.paths(root)
        os.makedirs(p["bots"]); open(os.path.join(p["bots"], "someone_elses.lua"), "w").write("x")
        r = setup.install_script(p)
        assert r["changed"] and r["backup"] and os.path.isfile(os.path.join(r["backup"], "someone_elses.lua"))
        assert setup.installed_version(p) == SCRIPT_VERSION
        assert os.path.isfile(os.path.join(p["bots"], "kuro", "report.lua"))
        assert os.path.isfile(os.path.join(p["bots"], "team_desires.lua"))
        assert not setup.install_script(p)["changed"]
        gp = setup.write_gsi_config(p, 47816, "abc")
        assert '"uri"\t"http://127.0.0.1:47816/"' in open(gp).read()
        open(p["autoexec"], "w").write("bind f1 foo")
        assert setup.ensure_autoexec(p) and not setup.ensure_autoexec(p)
        t = open(p["autoexec"]).read()
        assert t.startswith("bind f1 foo") and t.count(setup.AUTOEXEC_LINE) == 1
        os.makedirs(os.path.dirname(p["customize"]))
        open(p["customize"], "w").write("-- user file")
        setup.write_lineup(p, "L-42", ["Vex'ra", "Halcyon"], ["Grim\\wald"], ["npc_dota_hero_sven"], None)
        assert os.path.isfile(p["customize"] + ".user_backup")
        src = open(p["customize"], encoding="utf-8").read()
        from lupa import lua51
        lua = lua51.LuaRuntime()
        c = lua.execute(src)
        assert c.KuroLineupId == "L-42" and c.Radiant_Names[1] == "Vex'ra" and c.Dire_Names[1] == "Grim\\wald"
        assert c.Allow_AI_GPT_Response is False and c.Radiant_Heros[1] == "npc_dota_hero_sven" and c.Dire_Heros[1] == "Random"
        assert c.Ban[1] == "npc_dota_hero_dark_willow"


def test_report_lua_prints_lineup():
    from lupa import lua51
    lua = lua51.LuaRuntime()
    out = []
    lua.globals().print = lambda s: out.append(s)
    lua.execute('''
    TEAM_RADIANT=2 TEAM_DIRE=3 GAME_STATE_POST_GAME=6
    package.preload["game/Customize/general"] = function() return {Dire_Names={"A","B"}, KuroLineupId="L-7"} end
    function GetTeam() return 3 end
    function GetTeamPlayers() return {5} end
    function GetTeamMember(i) return nil end
    function GetSelectedHeroName() return "npc_dota_hero_lich" end
    function IsPlayerBot() return true end
    function GetHeroKills() return 2 end GetHeroDeaths=GetHeroKills GetHeroAssists=GetHeroKills
    function GetGameMode() return 1 end
    gt=-30 function DotaTime() return gt end
    function GetGameState() return 5 end
    hp=100 function GetAncient() return {GetHealth=function() return hp end} end
    ''')
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    R = lua.execute(open(os.path.join(here, "overlay", "bots", "kuro", "report.lua")).read())
    R.Think(); lua.execute("gt=900 hp=0"); R.Think(); R.Think()
    kinds = [s.split(" ")[1] for s in out]
    assert kinds == ["LOADED", "BEAT", "END"], kinds
    loaded = json.loads(out[0].split(" ", 2)[2])
    assert loaded["lineup_id"] == "L-7" and loaded["team"] == "dire" and loaded["v"] == SCRIPT_VERSION
    end = json.loads(out[2].split(" ", 2)[2])
    assert end["lost"] is True and end["players"][0]["hero"] == "npc_dota_hero_lich"


def gsi_post(port, d):
    req = urllib.request.Request("http://127.0.0.1:%d/" % port, data=json.dumps(d).encode(), method="POST")
    urllib.request.urlopen(req, timeout=5).read()


def fake_reader(radiant_win, heroes_r, heroes_d):
    def read(path):
        pl = [dict(hero=h, team="radiant", k=1, lh=10) for h in heroes_r] + [dict(hero=h, team="dire", k=2, lh=20) for h in heroes_d]
        return dict(finished=radiant_win is not None, radiant_win=radiant_win, duration_s=1800, players=pl)
    return read


R5 = ["npc_dota_hero_ursa", "npc_dota_hero_dragon_knight", "npc_dota_hero_beastmaster", "npc_dota_hero_warlock", "npc_dota_hero_bane"]
D5 = ["npc_dota_hero_skeleton_king", "npc_dota_hero_venomancer", "npc_dota_hero_viper", "npc_dota_hero_mirana", "npc_dota_hero_crystal_maiden"]


def run_match(radiant_win, gsi_win=None, expected=None, heroes=(R5, D5), log_lines=(), token="tok"):
    tmp = tempfile.mkdtemp()
    rdir = os.path.join(tmp, "replays"); os.makedirs(rdir)
    old = os.path.join(rdir, "auto-old.dem"); open(old, "wb").write(b"x" * 10); os.utime(old, (1, 1))
    logp = os.path.join(tmp, "console.log"); open(logp, "w").write('[KUROLADDER] END {"team":"radiant","lost":true}\n')
    port = free_port()
    g = watch.GsiServer(port, token).start()
    try:
        m = watch.Match("L-1", "radiant", rdir, started_after=100.0, expected_heroes=expected or {"dire": D5[:4]},
                        gsi=g, log=watch.LogTail(logp), reader=fake_reader(radiant_win, *heroes))
        assert m.step(1000.0) == "waiting"
        dem = os.path.join(rdir, "auto-new.dem"); open(dem, "wb").write(b"y" * 100)
        assert m.step(1001.0) == "running"
        with open(logp, "a") as f:
            for l in log_lines:
                f.write("[VScript] " + l + "\n")
        if gsi_win:
            gsi_post(port, {"auth": {"token": token}, "map": {"game_state": "DOTA_GAMERULES_STATE_POST_GAME", "win_team": gsi_win}})
            gsi_post(port, {"auth": {"token": "wrong"}, "map": {"win_team": "nonsense"}})
        for k in range(1, 12):
            if m.step(1001.0 + k * 30) in ("done", "void", "abandoned"):
                break
        return m
    finally:
        g.stop()


def test_match_replay_only():
    m = run_match(True)
    assert m.status == "done" and m.winner == "radiant" and m.result()["won"] is True, (m.status, m.reason)


def test_match_agree_with_live_stats():
    m = run_match(False, gsi_win="dire")
    assert m.status == "done" and m.winner == "dire" and m.result()["won"] is False


def test_match_disagree_voids():
    m = run_match(True, gsi_win="dire")
    assert m.status == "void" and "disagree" in m.reason


def test_console_disagree_voids():
    m = run_match(True, log_lines=['[KUROLADDER] END {"team":"radiant","lost":true}'])
    assert m.status == "void" and "console" in m.reason


def test_wrong_bots_void():
    m = run_match(True, heroes=(R5, ["npc_dota_hero_axe"] * 5))
    assert m.status == "void" and "Wrong bots" in m.reason


def test_one_swapped_hero_is_fine():
    m = run_match(True, heroes=(R5, ["npc_dota_hero_axe"] + D5[1:]))
    assert m.status == "done", (m.status, m.reason)


def test_abandoned():
    m = run_match(None)
    assert m.status == "abandoned", (m.status, m.reason)


if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); n += 1; print("ok", k)
    print(n, "tests passed")
