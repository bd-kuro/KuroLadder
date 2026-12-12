import os, sys, time, tempfile
sys.path.insert(0, "/home/claude/kl/app"); os.environ["KL_DATA"] = tempfile.mkdtemp()
from kuroladder.dota import ladder as L, setup as S
d = L.DotaLadder(os.path.join(tempfile.mkdtemp(), "dota.db")); time.sleep(0.5)
d.onboard("Kuro", "new"); S.find_dota = lambda *_: tempfile.mkdtemp()
class M:
    reason = ""
    def __init__(s, won): s.won = won
    def result(s): return dict(status="done", won=s.won, players=[], duration_s=1800)
for script in ([True, True, True], [True, False], [False]):
    v = d.cups.enter(); assert v["cup"] and v["waiting"], v
    try: d.find_match(); raise SystemExit("ladder queue should be blocked")
    except ValueError: pass
    for won in script:
        d.cups.play(); c = d.current; assert c["cup"] and len(c["team"]) == 4 and len(c["enemy"]) == 5
        mmr = d.player()["mmr"]; pl = d.player()["placements_left"]
        d._record(c, M(won)); d.current = None
        assert d.player()["mmr"] == mmr and d.player()["placements_left"] == pl
    v = d.cups.view(); print(script, v["cup"]["done"], v["cup"]["place"], v["cup"]["champion"], [len(r["matches"]) for r in v["cup"]["rounds"]])
    assert v["cup"]["done"]; d.cups.leave()
print(d.cups.view()["history"], d.cups.view()["trophies"], [m["cup"] for m in d.matches(3)]); d.find_match(); print("ok")
