import os, sys, time, tempfile
sys.path.insert(0, "/home/claude/kl/app"); os.environ["KL_DATA"] = tempfile.mkdtemp()
from kuroladder.dota import ladder as L, setup as S
d = L.DotaLadder(os.path.join(tempfile.mkdtemp(), "dota.db")); time.sleep(0.5)
now = time.time()
with d.lock:
    d.set_kv("ladder_start", now - 3 * 86400); d.set_kv("sim_time", now - 3 * 86400)
d.tick(now); d.onboard("Kuro", "new"); S.find_dota = lambda *_: tempfile.mkdtemp()
T = d.teams; v = T.view()
print("season", v["season"], "week", v["week"], {k: len(x) for k, x in v["leagues"].items()}, "open near me", [(t["name"], t["avg"]) for t in v["open"][:3]], "T1 top", v["leagues"]["T1"][0])
ids = set()
for r in d.db.execute("SELECT roster FROM teams").fetchall():
    import json; ro = json.loads(r["roster"]); assert len(ro) == 5 and not (ids & set(ro)); ids |= set(ro)
try: T.join(1); raise SystemExit("pro team without an offer")
except ValueError as e: print("ok:", e)
class M:
    reason = ""
    def __init__(s, won): s.won = won
    def result(s): return dict(status="done", won=s.won, players=[], duration_s=1800)
tid = v["open"][0]["id"]; v = T.join(tid); print("joined", v["mine"]["name"], [(p["name"], p["role"]) for p in v["mine"]["players"]], "fixtures", v["fixtures"])
T.play(); c = d.current; assert c["tmatch"] and len(c["team"]) == 4 and {b["id"] for b in c["team"]} == {i for i in T.team(tid)["roster"] if i}
mmr = d.player()["mmr"]; d._record(c, M(True)); d.current = None; assert d.player()["mmr"] == mmr
v = T.view(); print("after team queue win:", v["mine"]["rating"], v["mine"]["wins"], v["mine"]["my_games"], v["mine"]["recent"][:1])
# a ranked player high on the ladder gets scouted
p = d.player(); p["placements_left"] = 0; p["mmr"] = 9000; d.set_kv("player", p)
with d.lock:
    d.set_kv("ladder_start", now - 6 * 86400); 
T.tick(); v = T.view(); print("offers", [(o["tier"], o["text"]) for o in v["offers"]])
if v["offers"]:
    v = T.join(v["offers"][0]["id"]); print("now on", v["mine"]["name"], v["mine"]["tier_name"], "fixtures", v["fixtures"])
# weeks pass: league runs, my unplayed fixtures get a stand-in
s = d.kv("team_season"); s["start"] -= 3 * 7 * 86400; d.set_kv("team_season", s); T.tick(); v = T.view()
print("week", v["week"], "T2 leader", v["leagues"]["T2"][0], "mine", v["mine"]["pts"], v["mine"]["played"], "fixtures", v["fixtures"])
if v["fixtures"]:
    T.play(0); c = d.current; assert c["tmatch"]["league"]; d._record(c, M(True)); d.current = None; print("league win:", T.view()["mine"]["pts"], T.view()["fixtures"][0]["done"])
T.leave(); assert 0 not in T.team(tid)["roster"]; print(d.matches(3)[0]["tmatch"], "ok")
