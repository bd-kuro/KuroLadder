"""Per-race ratings on the private ladder (1.7.0). Run from the app folder: python -m tests.test_races"""
import os
import tempfile

os.environ["KL_DATA"] = tempfile.mkdtemp()

from kuroladder.core import PLACEMENTS, START_MMR  # noqa: E402
from kuroladder.game import Ladder  # noqa: E402


def play(L, race, outcome):
    c = L.find_match("ranked", race)
    c = L.current
    mid = L.process_result(c, dict(outcome=outcome, duration=600, reason=""))
    L.current = None
    return mid, L.player()


def main():
    L = Ladder()
    L.onboard("Tester", "unsure", "zerg")
    p = L.player()
    assert p["race"] == "zerg" and set(p["races"]) == {"zerg"}, p["races"]

    # 1. placements as Zerg
    for i in range(PLACEMENTS):
        _, p = play(L, "zerg", "win" if i % 2 == 0 else "loss")
    assert p["ranked"] and p["races"]["zerg"]["ranked"], p
    zerg_mmr = p["mmr"]
    assert p["races"]["zerg"]["wins"] == 3 and p["races"]["zerg"]["losses"] == 2

    # 2. queueing as Protoss starts a new rating at the start line, with full-size placements
    mid, p = play(L, "protoss", "win")
    assert p["race"] == "protoss"
    m = L.store.one("SELECT mmr_before, delta, rated_race FROM matches WHERE id=?", (mid,))
    assert m["mmr_before"] == START_MMR and m["delta"] >= 300 and m["rated_race"] == "protoss", m
    assert p["races"]["zerg"]["mmr"] == zerg_mmr, "zerg's rating did not move"
    assert not p["ranked"] and p["placements_left"] == PLACEMENTS - 1

    # 3. the ladder shows Zerg (ranked) and nothing for Protoss yet
    rows = [r for r in L.ladder_view(per=5000)["rows"] if r["is_player"]]
    assert [r["race"] for r in rows] == ["zerg"], rows
    for i in range(PLACEMENTS - 1):
        _, p = play(L, "protoss", "win")
    rows = [r for r in L.ladder_view(per=5000)["rows"] if r["is_player"]]
    assert sorted(r["race"] for r in rows) == ["protoss", "zerg"], rows

    # 4. switching back brings Zerg's numbers to the front; career sums both
    L.update_profile(race="zerg")
    pv = L.player_view()
    assert pv["race"] == "zerg" and pv["mmr"] == round(zerg_mmr)
    assert pv["career"]["wins"] == 3 + PLACEMENTS and pv["career"]["losses"] == 2
    assert [r["race"] for r in pv["races"]] == ["terran", "zerg", "protoss", "random"]
    assert pv["races"][1]["active"] and pv["races"][2]["ranked"] and not pv["races"][0]["played"]

    # 5. the MMR graph follows the race being played
    g = L.stats()
    assert g["graph_race"] == "zerg" and len(g["graph"]) == PLACEMENTS

    # every page still builds
    L.state(); L.my_profile(); L.events_view(); L.season_view(); L.matches()

    # 6. a new act resets every race
    L.on_month(L.store.get("season"), "2099-01", 0)
    p = L.player()
    assert all(not e["ranked"] and e["placements_left"] == PLACEMENTS and e["s_wins"] == 0 for e in p["races"].values()), p["races"]

    # 7. a save from before 1.7.0 (no "races"): the old rating belongs to the profile race
    old = dict(L.player())
    old.pop("races")
    old.pop("legacy_race", None)
    old.update(race="terran", mmr=3333.0, ranked=True, wins=40, losses=30)
    L.store.set("player", old)
    p = L.player()
    assert p["races"] == {"terran": {k: old[k] for k in p["races"]["terran"]}} and p["legacy_race"] == "terran"

    # 8. leagues: fixed lines, Grandmaster is the top 50 whatever the MMR
    from kuroladder import core
    d = core.lines_from([5000 - i * 20 for i in range(120)])
    assert d["lines"] == core.DEFAULT_LINES and d["gm_n"] == 50, d
    assert core.lines_from([3000.0, 2900.0])["gm_n"] == 2
    assert core.league_label(4100, True).startswith("(GM) Diamond") and core.league_label(4700, True) == "Grandmaster"
    assert not core.league_label(4100).startswith("(GM)")
    print("test_races: all checks passed")


if __name__ == "__main__":
    main()
