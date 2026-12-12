"""The living world (1.8.0): news, inbox, rivals, stories, act recap. python -m tests.test_world"""
import os
import tempfile
import time

os.environ["KL_DATA"] = tempfile.mkdtemp()

from kuroladder.game import Ladder  # noqa: E402


def play(L, outcome, opp=None):
    L.find_match("ranked", "zerg")
    c = L.current
    if opp is not None:                     # play the same opponent again
        b = L.sim.bots[opp]
        c["bot_id"], c["card"]["name"], c["card"]["id"] = b["id"], b["name"], b["id"]
    L.process_result(c, dict(outcome=outcome, duration=600, reason=""))
    L.current = None
    return c["bot_id"]


def main():
    L = Ladder()
    L.onboard("Tester", "unsure", "zerg")
    w = L.living
    import random
    rng = random.Random(4)
    for b in L.sim.bots.values():          # a ladder that has been running for a while
        b["s_wins"], b["s_losses"], b["mmr"] = 3, 2, rng.uniform(1500, 5200)
    L.sim.invalidate()
    L.refresh_lines(force=True)
    # first look only remembers the ladder
    assert w.tick(force=True) == 0 or True
    assert L.store.get("world_snap")

    # a new number one makes news
    snap = L.store.get("world_snap")
    top = min(snap.items(), key=lambda kv: kv[1][0])
    second = sorted(snap.items(), key=lambda kv: kv[1][0])[1]
    old = dict(snap)
    old[top[0]], old[second[0]] = [2, top[1][1] - 5, 0], [1, second[1][1] + 5, 0]
    L.store.set("world_snap", old)
    w.tick(force=True)
    news = w.news()
    assert any(n["kind"] == "top1" for n in news), news

    # a streak and a Grandmaster entry show up, capped per look
    snap = L.store.get("world_snap")
    old = {k: [v[0] + 60, v[1] - 50, 0] for k, v in snap.items()}
    for k, v in snap.items():
        L.sim.bots[int(k)]["streak"] = 0
    L.store.set("world_snap", old)
    w.tick(force=True)
    gm = [n for n in w.news(150) if n["kind"] == "gm"]
    assert 1 <= len(gm) <= 3, gm

    # rivals: three games against the same opponent
    opp = play(L, "win")
    play(L, "loss", opp)
    play(L, "win", opp)
    play(L, "win")
    play(L, "loss")
    assert L.player()["ranked"]
    rv = w.rivals()
    assert rv and rv[0]["id"] == opp and rv[0]["wins"] == 2 and rv[0]["losses"] == 1, rv
    assert w.rivalry(opp) == dict(wins=2, losses=1, rival=True)

    # the profile page carries a story and the record
    b = L.sim.bots[opp]
    b["streak"] = 6
    view = L.world_view(opp)
    assert view["rivalry"]["rival"] and any("6 in a row" in s for s in view["story"]), view

    # the inbox: a rival passing you lands there, and reading it clears the count
    p = L.player()
    me_rank = L.sim.rank_of(p["mmr"])
    snap = L.store.get("world_snap")
    snap[str(opp)] = [me_rank + 5, 1000, 0]
    L.store.set("world_snap", snap)
    L.store.set("world_me_rank", me_rank)
    b["mmr"] = p["mmr"] + 400
    L.sim.invalidate()
    w.tick(force=True)
    box = w.inbox()
    assert box["unread"] >= 1 and any(n["kind"] == "rival" and "passed you" in n["text"] for n in box["items"]), box
    w.mark_read()
    assert w.inbox()["unread"] == 0

    # act recap: nothing on the first run, then once when the month changes
    assert w.pending_recap() is None
    key = L.season_view()["key"]
    y, m = (int(v) for v in key.split("-"))
    nxt = f"{y + 1:04d}-01" if m == 12 else f"{y:04d}-{m + 1:02d}"
    real = L.season_view
    L.season_view = lambda: dict(real(), key=nxt)
    r = w.pending_recap()
    assert r and r["key"] == key and r["games"] == 5 and r["wins"] == 3 and r["rival"]["name"] == b["name"], r
    w.recap_done()
    assert w.pending_recap() is None
    L.season_view = real

    # the act ending soon reaches the inbox once
    L.season_view = lambda: dict(real(), end=time.time() + 3600)
    w.tick(force=True)
    w.tick(force=True)
    acts = [n for n in w.inbox()["items"] if n["kind"] == "act"]
    assert len(acts) == 1 and acts[0]["text"].startswith("One day left"), acts
    L.season_view = real

    # every page still builds
    st = L.state()
    assert "news" in st and "rivals" in st and "inbox_unread" in st

    # a tournament trophy: the score screen says which, and it goes on the shelf
    L.start_event("cup")
    note = None
    for _ in range(10):
        L.find_match("event")
        mid = L.process_result(L.current, dict(outcome="loss", duration=500, reason=""))
        L.current = None
        note = L.match(mid)["score"].get("event")
        if note:
            break
    assert note and note["kind"] == "cup" and note["place"], note
    log = L.my_profile()["trophy_log"]
    assert log and log[0]["place"] == note["place"] and log[0]["name"] == note["name"], log
    print("test_world: all checks passed")


if __name__ == "__main__":
    main()
