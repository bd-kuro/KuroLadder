import os, sys, sqlite3, json, time, tempfile, random
sys.path.insert(0, "/home/claude/kl/app"); os.environ["KL_DATA"] = tempfile.mkdtemp()
path = os.path.join(tempfile.mkdtemp(), "dota.db")
db = sqlite3.connect(path)
db.executescript("""CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE bots (id INTEGER PRIMARY KEY, name TEXT, mmr REAL, role INTEGER, pool TEXT, habit TEXT, wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0);
CREATE TABLE matches (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, status TEXT, outcome TEXT, mmr_before REAL, mmr_after REAL, delta REAL, placement INTEGER, duration REAL, hero TEXT, role INTEGER, lineup TEXT, result TEXT, reason TEXT);""")
from kuroladder.roster import make_name
rng = random.Random(570); used = set()
for i in range(400):
    mmr = min(6400, max(150, rng.gauss(2600, 1150)))
    db.execute("INSERT INTO bots (id,name,mmr,role,pool,habit,wins) VALUES (?,?,?,?,?,?,?)", (i+1, make_name(rng, used, "gold"), round(mmr), 1+i%5, json.dumps(["npc_dota_hero_axe"]), "x", 1 if i < 4 else 0))
t0 = time.time() - 4*3600
lu = dict(lineup_id="KL-1", team=[dict(id=1, name="a", mmr=900, role=1, hero="npc_dota_hero_axe", habit="x")], enemy=[dict(id=2, name="b", mmr=900, role=1, hero="npc_dota_hero_lion", habit="x")], my_role=2, avg_team=900, avg_enemy=900, difficulty="Easy")
db.execute("INSERT INTO matches (ts,status,outcome,mmr_before,mmr_after,delta,placement,duration,hero,role,lineup,result,reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
  (t0, "done", "win", 900, 996.6, 96.6, 1, 2400, "npc_dota_hero_drow_ranger", 1, json.dumps(lu), json.dumps(dict(players=[dict(team="radiant", hero="npc_dota_hero_drow_ranger", k=19, d=3, a=7, gpm=500, lh10=22, name="Loki")])), ""))
db.execute("INSERT INTO kv VALUES ('player', ?)", (json.dumps(dict(name="Kuro", mmr=996.6, games=1, wins=1, losses=0, placements_left=4, streak=1, peak=None, role=1)),))
db.commit(); db.close()
from kuroladder.dota.ladder import DotaLadder
D = DotaLadder(path); time.sleep(1.5)
v = D.ladder_view(); print("ranked", v["ranked"], "uncal", v["uncalibrated"], "opened h ago", round((time.time()-v["opened"])/3600, 1), len(D.sim.bots))
print(D.view()["profile"]); print(D.stats_view()["avg"], D.match(1)["players"][0]["player"], D.bot_view(1)["with_you"])
import kuroladder.dota.setup as S
S.find_dota = lambda *_: tempfile.mkdtemp()
c = D.find_match(); print([ (b["name"], b["medal"]) for b in c["enemy"]], c["difficulty"], [b["skill"] for b in D.current["enemy"]], [round(b["mmr"]) for b in D.current["enemy"]])
D2 = DotaLadder(path); print("reopen", len(D2.sim.bots), D2.ladder_view()["ranked"])
