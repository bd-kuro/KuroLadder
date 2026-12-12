"""Per-race ratings on the shared ladder, against a local copy of the service.
Start it first:  node --no-warnings server/test/serve.mjs 8799
then, from the app folder:  KL_ONLINE_URL=http://127.0.0.1:8799 python -m tests.test_races_online"""
import os
import tempfile
import time

os.environ["KL_DATA"] = tempfile.mkdtemp()
os.environ.setdefault("KL_ONLINE_URL", "http://127.0.0.1:8799")

from kuroladder.core import PLACEMENTS  # noqa: E402
from kuroladder.online import Net, OnlineLadder  # noqa: E402


def play(L, race, outcome):
    L.find_match("ranked", race)
    c = L.current
    mid = L.process_result(c, dict(outcome=outcome, duration=30, reason=""))
    L.current = None
    return mid, L.player()


def main():
    L = OnlineLadder()
    L.onboard("Netty" + str(int(time.time()) % 10000), "unsure", "zerg")
    L.sync(force=True)
    p = L.player()
    assert p["race"] == "zerg", p

    for i in range(PLACEMENTS):
        _, p = play(L, "zerg", "win" if i % 2 == 0 else "loss")
    assert p["ranked"] and p["races"]["zerg"]["ranked"] and p["races"]["zerg"]["wins"] == 3, p["races"]
    zerg = p["mmr"]

    mid, p = play(L, "protoss", "win")
    m = L.store.one("SELECT mmr_before, delta, rated_race FROM matches WHERE id=?", (mid,))
    assert m["rated_race"] == "protoss" and m["delta"] >= 300, m
    assert p["race"] == "protoss" and not p["ranked"] and p["races"]["zerg"]["mmr"] == zerg

    for i in range(PLACEMENTS - 1):
        _, p = play(L, "protoss", "win")
    L.last_roster = 0
    L.sync(force=True)
    rows = [r for r in L.ladder_view(per=5000)["rows"] if r["is_player"]]
    assert sorted(r["race"] for r in rows) == ["protoss", "zerg"], rows

    # another player ranked with two races shows up twice on my ladder
    other = Net()
    name = "Twin" + str(int(time.time()) % 10000)
    other.token = other.call("/register", dict(name=name, race="terran"))["token"]
    for race in ("terran", "random"):
        for _ in range(PLACEMENTS):
            other.call("/queue", dict(mode="ranked", race=race))
            other.call("/result", dict(outcome="win", duration=30, map="x", my_race="zerg"))
    time.sleep(1)
    L.last_roster = 0
    L.sync(force=True)
    twin = [r for r in L.ladder_view(per=5000)["rows"] if r["name"] == name]
    assert sorted(r["race"] for r in twin) == ["random", "terran"], twin

    L.update_profile(race="zerg")
    pv = L.player_view()
    assert pv["mmr"] == round(zerg) and pv["career"]["wins"] == 3 + PLACEMENTS, pv
    print("test_races_online: all checks passed")


if __name__ == "__main__":
    main()
