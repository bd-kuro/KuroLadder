import os, sys, time, tempfile, json
sys.path.insert(0, "/home/claude/kl/app"); os.environ["KL_DATA"] = tempfile.mkdtemp()
from kuroladder.dota import ladder as L, setup as S
d = L.DotaLadder(os.path.join(tempfile.mkdtemp(), "dota.db")); time.sleep(0.5)
now = time.time()
with d.lock:
    d.set_kv("ladder_start", now - 0.5 * 86400); d.set_kv("sim_time", now - 0.5 * 86400)
d.tick(now); d.onboard("Kuro", "new")
for i in range(6):
    d.social.last -= 200; d.social.next_general = 0; d.social.tick()
v = d.social_view("general"); print("general", len(v["messages"]), [m["text"] for m in v["messages"][:6]])
d.social_do("say", channel="general", text="anyone want to queue? lf party")
for q in d.social.queue: q[0] = 0
v = d.social_view("general"); print("replies", [(m["name"], m["text"]) for m in v["messages"][-3:]])
on = [b for b in d.social._online() if b["id"] not in d.sim.busy][:3] + [b for b in d.social._online() if b["id"] in d.sim.busy][:1]
for b in on: d.social_do("request", id=b["id"])
d.db.execute("UPDATE friends SET ts=ts-500"); d.social.tick()
f = d.social_view(); print("friends", [(x["name"], x["state"]) for x in f["friends"]], "out", len(f["outgoing"]))
for x in f["friends"]:
    try: d.social_do("invite", id=x["id"])
    except ValueError as e: print("invite:", e)
d.social_do("say", channel="w:%d" % f["friends"][0]["id"], text="wanna play?")
for q in d.social.queue: q[0] = 0
f = d.social_view("party"); print("party", [x["name"] for x in f["party"]], [m["text"] for m in f["messages"]], "threads", [(t["name"], t["unread"]) for t in f["threads"]], "unread", f["unread"])
S.find_dota = lambda *_: tempfile.mkdtemp()
c = d.find_match(); pids = set(d.social.party); print("team", [(b["name"], b["role"], b["id"] in pids) for b in d.current["team"]])
assert pids <= {b["id"] for b in d.current["team"]}
d.social.after_match([b["id"] for b in d.current["team"]], [b["id"] for b in d.current["enemy"]], True, dict(k=10, d=1, a=5), "Axe"); print("incoming", [(x["name"], x["note"]) for x in d.social_view()["incoming"]])
d.social_do("leave"); print("left", d.social.party, d.bot_view(f["friends"][0]["id"])["friend"]); print("ok")
