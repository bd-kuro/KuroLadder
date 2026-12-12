"""The living world around the ladder: ladder news, rivals, bot stories, your inbox and act recaps.

Everything here is worked out by the app from what it already has (the standings it shows, its own
match history and the tournaments it knows about), so it works the same on the private ladder and on
the shared one and needs nothing new from the service.

News comes from comparing the standings now with the standings a few minutes ago: a new number one,
players breaking into Grandmaster or reaching Masters, long win and loss streaks, rivals passing each
other, friends going up a league, tournament champions. What concerns you also lands in your inbox.
"""
import time

import json

from .core import LEAGUE_NAMES, league_of, lines as league_lines

NEWS_MAX = 150          # news items kept
INBOX_MAX = 60          # inbox items kept
EVERY = 300             # seconds between two looks at the ladder
WATCH_TOP = 300         # streak news only for the top of the ladder
PER_KIND = 3            # at most this many items of one kind from one look (the rest would be noise)
RIVAL_MIN_GAMES = 3     # games against the same opponent before they count as a rival
RIVAL_DAYS = 120


def _league_name(mmr, gm):
    key, tier = league_of(mmr, gm)
    return LEAGUE_NAMES[key] + (f" {tier}" if tier else "")


class World:
    def __init__(self, ladder):
        self.L = ladder

    # ------------------------------------------------------------------ storage
    def news(self, limit=40, about=None):
        items = self.L.store.get("news", []) or []
        if about is not None:
            items = [n for n in items if about in (n.get("ids") or [])]
        return items[:limit]

    def inbox(self, limit=INBOX_MAX):
        items = self.L.store.get("inbox", []) or []
        seen = float(self.L.store.get("inbox_seen", 0) or 0)
        return dict(items=items[:limit], unread=sum(1 for n in items if n["ts"] > seen))

    def mark_read(self):
        self.L.store.set("inbox_seen", time.time())

    def _add(self, items, mine):
        if items:
            news = (items + (self.L.store.get("news", []) or []))[:NEWS_MAX]
            self.L.store.set("news", news)
        if mine:
            box = (mine + (self.L.store.get("inbox", []) or []))[:INBOX_MAX]
            self.L.store.set("inbox", box)

    # ------------------------------------------------------------------ rivals
    def rivals(self, limit=3):
        """Opponents you keep meeting, with close records. A rival needs a few games in the last months."""
        since = time.time() - RIVAL_DAYS * 86400
        rows = self.L.store.q(
            "SELECT opp_id, opp_name, opp_race, SUM(outcome='win') w, SUM(outcome='loss') l, MAX(ts) last FROM matches "
            "WHERE kind IN ('ranked','friend','event') AND outcome IN ('win','loss') AND opp_id != 0 AND ts > ? "
            "GROUP BY opp_id HAVING COUNT(*) >= ?", (since, RIVAL_MIN_GAMES))
        out = []
        for r in rows:
            n = r["w"] + r["l"]
            close = 1.0 - abs(r["w"] - r["l"]) / n
            out.append(dict(id=r["opp_id"], name=r["opp_name"], race=r["opp_race"], wins=r["w"], losses=r["l"], last=r["last"],
                            heat=n * (0.4 + close)))
        out.sort(key=lambda r: (-r["heat"], -r["last"]))
        for r in out:
            b = self.L.sim.bots.get(r["id"])
            if b:
                r["name"] = b["name"]
                r["race"] = b.get("race") or r["race"]
        return out[:limit]

    def rivalry(self, opp_id):
        """Your record against one opponent, and whether they are one of your rivals."""
        r = self.L.store.one("SELECT SUM(outcome='win') w, SUM(outcome='loss') l FROM matches WHERE opp_id=? AND "
                             "kind IN ('ranked','friend','event') AND outcome IN ('win','loss')", (opp_id,))
        w, l = int((r or {}).get("w") or 0), int((r or {}).get("l") or 0)
        rival = any(x["id"] == opp_id for x in self.rivals())
        return dict(wins=w, losses=l, rival=rival)

    # ------------------------------------------------------------------ bot stories
    def story(self, b, rank=None):
        """A few short lines about what a player has been up to, newest first."""
        lines = []
        s = int(b.get("streak") or 0)
        if s >= 5:
            lines.append(f"Has won {s} in a row.")
        elif s <= -5:
            lines.append(f"Has lost {-s} in a row.")
        arc = (b.get("x") or {}).get("arc") or b.get("arc")
        if arc == "rising":
            lines.append("Has been putting in the hours and climbing.")
        elif arc == "falling":
            lines.append("Has been playing less and slipping.")
        peak = float(b.get("peak") or 0)
        if peak and peak > float(b.get("mmr") or 0) + 250:
            lines.append(f"Best ever was {round(peak)} MMR, {_league_name(peak, False)}.")
        for n in self.news(limit=NEWS_MAX, about=b["id"])[:4]:
            lines.append(n["text"])
        return lines

    # ------------------------------------------------------------------ the look at the ladder
    def snapshot(self):
        sim = self.L.sim
        rows = sim.standings()
        gm_n = league_lines()["gm_n"]
        snap = {}
        for i, b in enumerate(rows):
            if b.get("id") in (None, 0) or str(b["id"]) in snap:
                continue        # the player, or another real player's second race
            snap[str(b["id"])] = [i + 1, round(b["mmr"]), int(b.get("streak") or 0)]
        return snap, gm_n

    def tick(self, now=None, force=False):
        now = now or time.time()
        st = self.L.store
        last = float(st.get("world_at", 0) or 0)
        if not force and now - last < EVERY:
            return 0
        st.set("world_at", now)
        snap, gm_n = self.snapshot()
        old = st.get("world_snap")
        st.set("world_snap", snap)
        items, mine = [], []
        me_old = st.get("world_me_rank")
        if old:
            self._diff(old, snap, gm_n, now, items, mine, me_old)
        p = self.L.player()
        st.set("world_me_rank", self.L.sim.rank_of(p["mmr"]) if p.get("ranked") else None)
        self._me(now, mine)
        self._events(now, items, mine)
        self._add(items, mine)
        return len(items) + len(mine)

    def _diff(self, old, snap, gm_n, now, items, mine, me_old):
        bots = self.L.sim.bots
        lines = league_lines()["lines"]
        masters = lines[5]
        rivals = {str(r["id"]): r for r in self.rivals(5)}
        friends = {str(i) for i, b in bots.items() if b.get("friend")}
        p = self.L.player()
        me_rank = self.L.sim.rank_of(p["mmr"]) if p.get("ranked") else None
        count = {}

        def say(kind, text, ids, to_me=False, cap=True):
            if cap:
                count[kind] = count.get(kind, 0) + 1
                if count[kind] > PER_KIND:
                    return
            item = dict(ts=now, kind=kind, text=text, ids=ids)
            items.append(item)
            if to_me:
                mine.append(dict(item))

        def name(bid):
            b = bots.get(int(bid))
            return b["name"] if b else "Someone"

        # a new number one
        top_now = min(snap.items(), key=lambda kv: kv[1][0], default=None)
        top_old = min(old.items(), key=lambda kv: kv[1][0], default=None)
        if top_now and top_old and top_now[0] != top_old[0] and top_now[1][0] == 1:
            say("top1", f"{name(top_now[0])} is the new number one on the ladder at {top_now[1][1]} MMR.", [int(top_now[0])], cap=False)
        for bid, (rank, mmr, streak) in snap.items():
            was = old.get(bid)
            n = name(bid)
            iid = int(bid)
            near = me_rank is not None and abs(rank - me_rank) <= 25
            watched = bid in rivals or bid in friends
            if was:
                o_rank, o_mmr, o_streak = was
                # into Grandmaster (the top 50)
                if gm_n and rank <= gm_n < o_rank:
                    say("gm", f"{n} broke into Grandmaster at rank {rank}.", [iid], to_me=watched)
                # reached Masters
                elif o_mmr < masters <= mmr and rank > gm_n:
                    say("masters", f"{n} reached Masters.", [iid], to_me=watched)
                # a friend (another real player) goes up a league
                if bid in friends:
                    k0, k1 = league_of(o_mmr)[0], league_of(mmr)[0]
                    order = ["bronze", "silver", "gold", "platinum", "diamond", "masters"]
                    if order.index(k1) > order.index(k0):
                        say("friend", f"Your friend {n} reached {LEAGUE_NAMES[k1]}.", [iid], to_me=True, cap=False)
                # streaks at the top of the ladder or around you
                if rank <= WATCH_TOP or near or watched:
                    for s in (10, 15, 20):
                        if streak >= s > o_streak:
                            say("streak", f"{n} is on a {streak} game win streak.", [iid], to_me=watched)
                    if streak <= -8 < o_streak:
                        say("slump", f"{n} has lost {-streak} in a row.", [iid], to_me=watched)
                # your rivals passing you, and you passing them
                if bid in rivals and me_rank is not None and me_old is not None:
                    if o_rank > me_old and rank < me_rank:
                        say("rival", f"Your rival {n} passed you on the ladder.", [iid], to_me=True, cap=False)
                    elif o_rank < me_old and rank > me_rank:
                        say("rival", f"You passed your rival {n} on the ladder.", [iid], to_me=True, cap=False)

    def _me(self, now, mine):
        """Things only about you: the act ending soon."""
        st = self.L.store
        try:
            se = self.L.season_view()
        except Exception:
            return
        left = (se.get("end") or now) - now
        for days in (3, 1):
            key = f"{se.get('key')}:{days}"
            if 0 < left <= days * 86400 and st.get("world_act_warn") != key and (days == 1 or left > 86400):
                st.set("world_act_warn", key)
                nxt = "a new episode, a hard reset" if se.get("next_hard") else "a new act, a soft reset"
                mine.append(dict(ts=now, kind="act", ids=[], text=f"{'One day' if days == 1 else 'Three days'} left in "
                                 f"{se.get('name', 'this act').split(' (')[0]}. Then comes {nxt}."))

    def _events(self, now, items, mine):
        """Tournament champions."""
        st = self.L.store
        done = set(st.get("world_events", []) or [])
        try:
            rows = self.L.events.list(15)
            cache = getattr(self.L, "pro_cache", None)
            if cache and cache[1]:
                for e in cache[1].get("events") or []:
                    rows.append(dict(id=-int(e["id"]), kind="pro", name=e["name"], status="finished", champion=e.get("champion"),
                                     champion_pid=e.get("champion_pid"), player=False, player_place=None))
        except Exception:
            return
        fresh = []
        first = not done
        for e in rows:
            if e.get("status") != "finished" or not e.get("champion") or e["id"] in done:
                continue
            fresh.append(e["id"])
            if first:
                continue                   # the first look only remembers what already happened
            if e.get("player") and e.get("player_place") == "Champion":
                text = f"You won the {e['name']}."
            else:
                text = f"{e['champion']} won the {e['name']}."
            item = dict(ts=now, kind="champion", text=text, ids=[e["champion_pid"]] if e.get("champion_pid") else [])
            items.append(item)
            if e.get("player"):
                mine.append(dict(item))
        if fresh:
            st.set("world_events", (list(done) + fresh)[-200:])

    # ------------------------------------------------------------------ act recap
    def recap(self, key):
        """What one act came to for you: games and wins per race, best MMR, your toughest win, your rival
        that act, tournaments. Built from your own match history, so it works on either ladder."""
        rows = self.L.store.q("SELECT * FROM matches WHERE season=? AND outcome IN ('win','loss') ORDER BY ts", (key,))
        if not rows:
            return None
        races, opps = {}, {}
        best_win, streak, best_streak = None, 0, 0
        events = 0
        for m in rows:
            won = m["outcome"] == "win"
            if m["kind"] in ("ranked", "friend"):
                r = m.get("rated_race") or m["my_race"]
                x = races.setdefault(r, dict(race=r, games=0, wins=0, peak=None, last=None, placement=0))
                x["games"] += 1
                x["wins"] += won
                if m["placement"]:
                    x["placement"] += 1
                if m["mmr_after"] is not None and not m["placement"]:
                    x["peak"] = max(x["peak"] or 0, m["mmr_after"])
                if m["mmr_after"] is not None:
                    x["last"] = m["mmr_after"]
                streak = streak + 1 if won else 0
                best_streak = max(best_streak, streak)
            if m["kind"] == "event":
                events += 1
            if m["opp_id"]:
                o = opps.setdefault(m["opp_id"], dict(name=m["opp_name"], w=0, l=0))
                o["w" if won else "l"] += 1
            if won and m["opp_mmr"] and (best_win is None or m["opp_mmr"] > best_win["mmr"]):
                best_win = dict(name=m["opp_name"], mmr=round(m["opp_mmr"]), race=m["opp_race"])
        for x in races.values():
            x["peak"] = round(x["peak"]) if x["peak"] else None
            x["last"] = round(x["last"]) if x["last"] else None
            x["league"] = _league_name(x["peak"], False) if x["peak"] else None
            x["league_key"] = league_of(x["peak"])[0] if x["peak"] else "unranked"
        nemesis = max(opps.values(), key=lambda o: (o["w"] + o["l"], -abs(o["w"] - o["l"])), default=None)
        if nemesis and nemesis["w"] + nemesis["l"] < 2:
            nemesis = None
        summary = self.L.store.one("SELECT summary FROM seasons WHERE key=?", (key,))
        s = json.loads(summary["summary"]) if summary else {}
        games = sum(x["games"] for x in races.values())
        wins = sum(x["wins"] for x in races.values())
        return dict(key=key, name=s.get("name"), games=games, wins=wins, losses=games - wins, races=sorted(races.values(), key=lambda x: -x["games"]),
                    best_win=best_win, best_streak=best_streak, rival=nemesis, tournament_games=events,
                    rank=s.get("rank"), final=s.get("league"))

    def pending_recap(self):
        """The recap of the act that just ended, once, the first time you open the app in the new act."""
        st = self.L.store
        try:
            cur = self.L.season_view()["key"]
        except Exception:
            return None
        seen = st.get("recap_seen")
        if seen is None:
            st.set("recap_seen", cur)       # first run: nothing to look back on yet
            return None
        if seen == cur:
            return None
        y, m = (int(v) for v in cur.split("-"))
        prev = f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"
        r = self.recap(prev)
        if not r:
            st.set("recap_seen", cur)
        return r

    def recap_done(self):
        try:
            self.L.store.set("recap_seen", self.L.season_view()["key"])
        except Exception:
            pass
