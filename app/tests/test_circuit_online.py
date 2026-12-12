"""The pro circuit on the shared ladder, against a local copy of the service.
Start it first:  node --no-warnings server/test/serve.mjs 8799
then, from the app folder:  KL_ONLINE_URL=http://127.0.0.1:8799 python -m tests.test_circuit_online"""
import os
import random
import tempfile
import time

os.environ["KL_DATA"] = tempfile.mkdtemp()
os.environ.setdefault("KL_ONLINE_URL", "http://127.0.0.1:8799")

from kuroladder import events as ev  # noqa: E402
from kuroladder.core import lines, set_lines  # noqa: E402
from kuroladder.online import OnlineLadder  # noqa: E402


def shape(L):
    """The local test service starts empty, so make the mirrored bots look like a ladder that has run a while."""
    rng = random.Random(3)
    for b in L.sim.bots.values():
        if not b.get("human"):
            b["s_wins"], b["s_losses"] = 3, 2
            b["mmr"] = b["season_peak"] = rng.uniform(1500, 5400)
    L.sim.invalidate()
    d = dict(lines())
    d["n"] = len(L.sim.bots)
    set_lines(d)


def diamond(L):
    """Your ratings come from the service; here they are set locally to stand for an act peak in Diamond."""
    p = L.player()
    for e in p["races"].values():
        e["ranked"], e["season_peak"] = True, 3600.0
    p["ranked"], p["season_peak"], p["mmr"] = True, 3600.0, 3600.0
    L.save_player(p)


def main():
    L = OnlineLadder()
    L.onboard("Circ" + str(int(time.time()) % 10000), "unsure", "zerg")
    for _ in range(60):
        L.sync(force=True)
        if L.sim.bots and L.world:
            break
        time.sleep(1)
    info = L.act_info()
    assert info and info["key"] == L.world["season"]["key"], info
    print("1 ok: act from the service", info["key"], info["no"])

    with L.lock:
        shape(L)
        L.circuit.tick(force=True)
        c = L.circuit.state()
        assert len(c["t1"]) == 16 and all(pid > 0 for pid in c["t1"]), c["t1"]
    print("2 ok: 16 pros from the shared bots")

    # reach Diamond: Challengers opens, and the service hears the tier
    with L.lock:
        diamond(L)
        shape(L)
        L.circuit.tick(force=True)
    assert L.store.get("pro_tier_sent") == f"{info['key']}:t2"
    assert L.player()["prog"]["pro"][info["key"]]["tier"] == "t2", L.player().get("prog", {}).get("pro")
    print("3 ok: tier t2 on the service")

    # win a Challengers Open: the trophy and the champion title reach the service
    with L.lock:
        diamond(L)
        shape(L)
        e = L.circuit.open_for_player()
        st = e["state"]
        while ev.pending_player_match(st):
            ev.report_player_game(st, True, dict(map="x", dur=600))
            ev.progress(st, L.sim)
        L.events.save(e["id"], st)
        p = L.player()
    out = L.finish_event(e["id"], st, p)
    with L.lock:
        L.save_player(p)
    assert out["place"] == "Champion"
    prog = L.player()["prog"]
    assert prog["champ"][info["key"]]["won"]["challengers"] == 1, prog.get("champ")
    assert "challengers_champ" in prog["ach"]
    L.set_title(f"champ:{info['key']}:challengers")
    print("4 ok: Challengers Open trophy and title on the service")

    # made a pro: the service keeps it, and the pro title can be worn
    with L.lock:
        c = L.circuit.state()
        c["t1"][-1] = 0
        L.circuit.save(c)
        L.circuit.tick(force=True)
    assert L.player()["prog"]["pro"][info["key"]]["tier"] == "t1"
    L.set_title(f"pro:{info['key']}")
    assert L.player()["prog"]["title"] == f"pro:{info['key']}"
    v = L.events_view()
    assert v["shared"] and v["circuit"]["tier"] == "t1" and any(r.get("me") for r in v["circuit"]["league"])
    print("5 ok: a pro on the shared ladder")
    print("circuit online: all checks passed")


if __name__ == "__main__":
    main()
