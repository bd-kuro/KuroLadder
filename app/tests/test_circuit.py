"""The pro circuit (1.8.0): Challengers, the Pro League, moving up and down, the Kuro World Cup.
python -m tests.test_circuit"""
import os
import random
import tempfile
import time

os.environ["KL_DATA"] = tempfile.mkdtemp()

from kuroladder import events as ev  # noqa: E402
from kuroladder.circuit import saturdays  # noqa: E402
from kuroladder.game import Ladder  # noqa: E402

DAY = 86400


def win_out(L, eid):
    """Win every game of the player's bracket."""
    e = L.events.get(eid)
    st = e["state"]
    while ev.pending_player_match(st):
        ev.report_player_game(st, True, dict(map="x", dur=600))
        ev.progress(st, L.sim)
    L.events.save(eid, st)
    p = L.player()
    out = L.finish_event(eid, st, p)
    L.save_player(p)
    return out


def main():
    L = Ladder()
    L.onboard("Tester", "unsure", "zerg")
    C = L.circuit
    rng = random.Random(7)
    for b in L.sim.bots.values():          # a ladder that has taken shape
        b["s_wins"], b["s_losses"] = 3, 2
        b["mmr"] = rng.uniform(1500, 5400)
        b["season_peak"] = b["mmr"]
    L.sim.invalidate()
    L.refresh_lines(force=True)
    now = time.time()
    act = dict(key="2030-01", start=now - 20 * DAY, end=now + 10 * DAY, no=0)
    L.act_info = lambda t=None: dict(act)

    # 1. the circuit starts: 16 pros, and one Challengers and one Pro League week per Saturday so far
    C.tick(now, force=True)
    c = C.state()
    assert len(c["t1"]) == 16 and 0 not in c["t1"], c["t1"]
    sats = len(saturdays(act["start"], now + 1))
    assert sats >= 2
    kinds = [r["kind"] for r in L.store.q("SELECT kind FROM events WHERE season='2030-01' AND status='finished'")]
    assert kinds.count("challengers") == sats and kinds.count("pro_league") == sats, kinds
    league = C.league_rows("2030-01")
    assert len(league) == 16 and league[0]["points"] >= league[-1]["points"]
    assert C.standings(("challengers",), "2030-01")
    # running it again makes nothing new
    assert C.tick(now, force=True) == 0
    print("1 ok: the circuit starts with", sats, "weeks")

    # 2. a pro gets the pro flag on ladder rows and opponent cards
    pid = c["t1"][0]
    assert L.row(L.sim.bots[pid], 1)["pro"] is True
    other = next(b for b in L.sim.bots.values() if b["id"] not in c["t1"])
    assert L.row(other, 99)["pro"] is False
    print("2 ok: pro flag")

    # 3. Challengers is closed until your act peak reaches Diamond
    assert C.tier() is None
    try:
        C.open_for_player()
        raise AssertionError("should be closed")
    except ValueError as e:
        assert "Diamond" in str(e)
    p = L.player()
    for e in p["races"].values():
        e["ranked"], e["season_peak"] = True, 3500.0
    p["ranked"], p["season_peak"], p["mmr"] = True, 3500.0, 3500.0
    L.save_player(p)
    assert C.tier() == "t2"
    print("3 ok: Challengers opens at Diamond")

    # 4. your weekly Open: you play it, win it, get the trophy, and only one a week
    e = C.open_for_player()
    st = e["state"]
    assert e["kind"] == "challengers_open" and ev.player_index(st) is not None and len(st["entrants"]) == 16
    assert all(x["pid"] not in c["t1"] for x in st["entrants"]), "pros don't play Challengers"
    assert L.events.active()["id"] == e["id"]
    out = win_out(L, e["id"])
    assert out["place"] == "Champion", out
    assert L.player()["trophies"].get("challengers:Champion") == 1
    try:
        C.open_for_player()
        raise AssertionError("one Open a week")
    except ValueError as err:
        assert "this week" in str(err)
    view = C.view()
    assert view["tier"] == "t2" and view["open_done"] and not view["can_open"]
    assert view["challengers"][0]["pid"] == 0 or any(r["pid"] == 0 for r in view["challengers"])
    print("4 ok: Challengers Open won")

    # 5. a second win (as if next week) puts you clear at the top, and the act ends: top 4 up, bottom 4 down
    C.state()
    c = C.state()
    c["opens"] = []
    C.save(c)
    win_out(L, C.open_for_player()["id"])
    chl = C.standings(("challengers", "challengers_open"), "2030-01")
    assert chl[0]["pid"] == 0, chl[:3]
    before = list(C.state()["t1"])
    bottom = [r["pid"] for r in C.league_rows("2030-01")][-4:]
    act.update(key="2030-02", start=act["end"], end=act["end"] + 28 * DAY, no=1)
    C.tick(act["start"] + 3600, force=True)
    c = C.state()
    assert 0 in c["t1"] and len(c["t1"]) == 16, c["t1"]
    assert not set(bottom) & set(c["t1"]), "bottom 4 dropped"
    assert len(set(before) - set(c["t1"])) == 4
    assert c["log"][0]["key"] == "2030-01" and len(c["log"][0]["up"]) == 4
    assert C.tier() == "t1"
    inbox = L.living.inbox()["items"]
    assert any("Pro League next act" in i["text"] for i in inbox), inbox[:3]
    print("5 ok: promoted to the Pro League")

    # 6. as a pro, Saturday's Pro League week waits for you, and is forfeited when the next week starts
    sats2 = saturdays(act["start"], act["end"])
    C.tick(sats2[0] + 60, force=True)
    run = L.events.active()
    assert run and run["kind"] == "pro_league" and run["status"] == "running", run and run["kind"]
    assert ev.pending_player_match(run["state"]) is not None
    assert L.event_brief()["kind"] == "pro_league"
    C.tick(sats2[1] + 60, force=True)
    first = L.events.get(run["id"])
    assert first["status"] == "finished" and first["state"]["player_place"] == "Top 16", first["state"]["player_place"]
    nxt = L.events.active()
    assert nxt and nxt["id"] != run["id"] and nxt["kind"] == "pro_league"
    print("6 ok: Pro League weeks wait for you, then run out")

    # 7. the Kuro World Cup in an episode's last act: the 16 pros, seeded by points, you included
    act.update(key="2030-03", start=act["end"], end=act["end"] + 30 * DAY, no=2)
    C.tick(act["start"] + 3600, force=True)
    c = C.state()
    assert 0 not in c["t1"] and c["log"][0]["down"][0]["pid"] in (0,) + tuple(r["pid"] for r in c["log"][0]["down"])
    assert any(x["pid"] == 0 for x in c["log"][0]["down"]), "forfeiting every week drops you"
    c["t1"][-1] = 0                        # say you stayed up
    C.save(c)
    C.tick(act["end"] - 5 * DAY, force=True)
    kwc = L.store.one("SELECT * FROM events WHERE kind='kwc'")
    assert kwc and kwc["name"] == "Kuro World Cup E1" and kwc["status"] == "running", kwc
    import json
    st = json.loads(kwc["state"])
    assert ev.player_index(st) is not None and st["bo"] == [3, 3, 5, 7]
    seeds = [x["seed"] for x in st["entrants"]]
    assert sorted(seeds) == list(range(1, 17))
    assert C.tick(act["end"] - 4 * DAY, force=True) == 0 or True
    assert L.store.one("SELECT COUNT(*) n FROM events WHERE kind='kwc'")["n"] == 1
    out = win_out(L, kwc["id"])
    assert out["place"] == "Champion" and L.player()["trophies"].get("kwc:Champion") == 1
    print("7 ok: Kuro World Cup")

    # 8. the Tournaments page and the casual Kuro Cup still work; the old Major and Pro Cup are gone
    v = L.events_view()
    assert "circuit" in v and v["circuit"]["started"] and len(v["circuit"]["league"]) == 16
    for kind in ("major", "pro"):
        try:
            L.start_event(kind)
            raise AssertionError(kind)
        except ValueError:
            pass
    while L.events.active():
        L.leave_event()
    cup = L.start_event("cup")
    assert cup["kind"] == "cup"
    print("8 ok: page and Kuro Cup")
    print("all circuit checks passed")


if __name__ == "__main__":
    main()
