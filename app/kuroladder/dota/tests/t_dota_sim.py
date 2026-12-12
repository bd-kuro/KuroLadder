import os, sys, time, tempfile, statistics, json
sys.path.insert(0, "/home/claude/kl/app")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
from kuroladder.dota import ladder as L, sim as S
days = float(sys.argv[1]) if len(sys.argv) > 1 else 0.5
d = L.DotaLadder(os.path.join(tempfile.mkdtemp(), "dota.db"))
d._ticker = None
now = time.time()
with d.lock:
    d.set_kv("ladder_start", now - days * 86400); d.set_kv("sim_time", now - days * 86400)
t0 = time.time(); g = d.tick(now); print("days", days, "games", g, "secs", round(time.time() - t0, 1))
bots = list(d.sim.bots.values())
ranked = d.sim.standings()
print("bots", len(bots), "ranked", len(ranked), "games/bot", round(statistics.mean(b["wins"] + b["losses"] for b in bots), 1))
mm = [b["mmr"] for b in ranked]
if mm:
    print("mmr min/med/max", round(min(mm)), round(statistics.median(mm)), round(max(mm)), "mean all", round(statistics.mean(b["mmr"] for b in bots)))
    xs = [(b["mmr"], S.strength(b, now)) for b in ranked]
    mx, my = statistics.mean(x for x, _ in xs), statistics.mean(y for _, y in xs)
    cov = sum((x - mx) * (y - my) for x, y in xs); vx = sum((x - mx) ** 2 for x, _ in xs); vy = sum((y - my) ** 2 for _, y in xs)
    print("corr mmr~skill", round(cov / (vx * vy) ** 0.5, 2), "skill med", round(statistics.median(y for _, y in xs)))
v = d.ladder_view()
print([(m["name"], m["count"]) for m in v["medals"]], "uncal", v["uncalibrated"], "playing", v["playing"], "online", v["online"])
print(v["rows"][:2]); print(json.dumps(d.bot_view(v["rows"][0]["id"]))[:600] if v["rows"] else "")
print(d.stats_view()["games"], d.view()["profile"])
