"""The pro circuit: Challengers (tier 2), the Pro League (tier 1) and the Kuro World Cup.

  Challengers   Opens once your best MMR this act (any race) reaches Diamond. Separate from ranked:
                tournament games never change ladder MMR. Every Saturday at 20:00 the strongest
                Diamond-and-up bots who are not pros play a Challengers Week, and once a week you can
                enter a Challengers Open of your own (16 players around your level). Places earn
                circuit points for the act.
  Pro League    16 pros, bots at first. Every Saturday at 20:00 they play a Pro League Week. If you
                are a pro, your bracket waits for you until the next week starts.
  Movement      When an act ends, the top 4 of the Challengers standings move up and the bottom 4
                of the Pro League standings drop down.
  World Cup     In the last 7 days of an episode's final act the 16 pros play the Kuro World Cup,
                seeded by their Pro League points over the episode.

Everything here runs in the app, on either ladder. On the shared ladder the bots are the shared
bots, and the server keeps your tier and your titles so everyone sees them."""

import json
import random
import time

from . import events as ev
from .core import PRO_MIN_LADDER, lines, season_bounds

T1_SIZE = 16
MOVERS = 4              # up and down at each act's end
KWC_DAYS = 7            # the World Cup opens this many days before an episode's last act ends
CHALLENGER_KINDS = ("challengers", "challengers_open")
LEAGUE_KINDS = ("pro_league",)
CIRCUIT_KINDS = CHALLENGER_KINDS + LEAGUE_KINDS + ("kwc",)
EVERY = 60              # seconds between looks


def saturdays(start, end):
    """Every Saturday 20:00 (local time) from start up to end."""
    out = []
    t = start
    # look two days past the end: the steps keep the start's time of day, so without this a Saturday
    # 20:00 was missed until the clock passed that time of day (three hours late after clocks go back)
    while t < end + 2 * 86400:
        lt = time.localtime(t)
        if lt.tm_wday == 5:
            when = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 20, 0, 0, 0, 0, -1))
            if start <= when < end:
                out.append(when)
        t += 86400
    return out


def episode_of(no):
    return int(no or 0) // 3 + 1


class Circuit:
    def __init__(self, ladder):
        self.L = ladder
        self._at = 0.0
        self._pros = None

    # ------------------------------------------------------------------ state
    def state(self):
        c = self.L.store.get("circuit") or {}
        c.setdefault("key", None)
        c.setdefault("t1", [])
        c.setdefault("acts", {})        # act key -> act number, to add up an episode
        c.setdefault("done", [])        # weeks of this act already played
        c.setdefault("kwc", [])         # episodes whose World Cup has been made
        c.setdefault("log", [])         # who moved up and down, newest first
        c.setdefault("opens", [])       # weeks of this act you entered an Open
        return c

    def save(self, c):
        self.L.store.set("circuit", c)
        self._pros = set(c["t1"])

    def t1(self):
        return list(self.state()["t1"])

    def is_pro(self, pid):
        if self._pros is None:
            self._pros = set(self.state()["t1"])
        return int(pid) in self._pros

    def tier(self):
        """Your tier this act: 't1' (a pro), 't2' (Challengers is open to you) or None."""
        if self.is_pro(0):
            return "t1"
        return "t2" if self.eligible() else None

    def diamond(self):
        return lines()["lines"][4]

    def player_peak(self):
        p = self.L.player()
        peaks = [e.get("season_peak") or 0 for e in (p.get("races") or {}).values() if e.get("ranked")]
        if p.get("ranked"):
            peaks.append(p.get("season_peak") or p["mmr"])
        return max(peaks) if peaks else 0

    def eligible(self):
        return self.player_peak() >= self.diamond()

    def ready(self):
        """The circuit starts once the ladder has taken shape."""
        return lines().get("n", 0) >= PRO_MIN_LADDER

    def week_of(self, now, info):
        """This act's week number: 1 until the first Saturday 20:00, then one more each Saturday."""
        return len(saturdays(info["start"], min(now, info["end"]) + 1)) + 1

    # ------------------------------------------------------------------ bots
    def _bots(self):
        return [b for b in self.L.sim.bots.values() if not b.get("human") and not b.get("is_player") and b["id"] > 0]

    def _contenders(self, t1):
        """Bots who can play Challengers: Diamond or better this act, not pros."""
        line = self.diamond()
        s = set(t1)
        return [b for b in self._bots() if b["id"] not in s and self.L.sim.is_ranked(b)
                and max(b.get("season_peak") or 0, b["mmr"]) >= line]

    def _me_entrant(self):
        p = self.L.player()
        return dict(pid=0, name=p["name"], clan="", race=p.get("race", "terran"), mmr=round(p["mmr"]), seed=0)

    def _insert(self, kind, name, when, key, st, running):
        if not running:
            ev.progress(st, self.L.sim, when)
        eid = self.L.store.run("INSERT INTO events (kind,name,created,finished,status,season,state) VALUES (?,?,?,?,?,?,?)",
                               (kind, name, when, None if running else when, "running" if running else "finished", key,
                                json.dumps(st)))
        if running:
            ev.progress(st, self.L.sim, when)       # play out every other series that is ready
            self.L.events.save(eid, st)
        return eid

    # ------------------------------------------------------------------ standings
    def standings(self, kinds, key):
        """Circuit points for one act: [{pid, points, events, titles}], best first."""
        rows = self.L.store.q(f"SELECT state FROM events WHERE status='finished' AND season=? AND kind IN "
                              f"({','.join('?' * len(kinds))})", (key, *kinds))
        pts, played, wins, names = {}, {}, {}, {}
        for r in rows:
            st = json.loads(r["state"])
            for e in st["entrants"]:
                names[e["pid"]] = e
            for pid, p in ev.points_table(st).items():
                pts[pid] = pts.get(pid, 0) + p
                played[pid] = played.get(pid, 0) + 1
            cp = st["entrants"][st["champion"]]["pid"]
            wins[cp] = wins.get(cp, 0) + 1
        out = [dict(pid=pid, points=v, events=played[pid], titles=wins.get(pid, 0)) for pid, v in pts.items()]
        out.sort(key=lambda x: (-x["points"], -x["titles"]))
        return out

    def view_rows(self, rows, limit=None):
        """Standings rows with names, races and MMR for the page."""
        p = self.L.player()
        t1 = set(self.state()["t1"])
        out = []
        for r in rows[:limit] if limit else rows:
            b = self.L.sim.bots.get(r["pid"])
            if r["pid"] == 0:
                out.append(dict(r, name=p["name"], race=p["race"], mmr=round(p["mmr"]) if p.get("ranked") else None, me=True,
                                pro=0 in t1))
            elif b:
                out.append(dict(r, name=b["name"], race=b["race"], mmr=round(b["mmr"]), me=False, pro=r["pid"] in t1))
        return out

    def league_rows(self, key):
        """The Pro League table: all 16 pros, with 0 points for those who have not played yet."""
        c = self.state()
        have = {r["pid"]: r for r in self.standings(LEAGUE_KINDS, key)}
        rows = [have.get(pid, dict(pid=pid, points=0, events=0, titles=0)) for pid in c["t1"]]

        def mmr(pid):
            if pid == 0:
                return self.L.player()["mmr"]
            b = self.L.sim.bots.get(pid)
            return b["mmr"] if b else 0
        rows.sort(key=lambda r: (-r["points"], -r["titles"], -mmr(r["pid"])))
        return rows

    # ------------------------------------------------------------------ the clock
    def tick(self, now=None, force=False):
        now = now or time.time()
        if not force and now - self._at < EVERY:
            return 0
        self._at = now
        info = self.L.act_info(now)
        if not info:                       # the shared ladder has not been reached yet
            return 0
        key = info["key"]
        c = self.state()
        made = 0
        if c["key"] and c["key"] != key:
            self.act_change(c, c["key"], key, now)
        if c["key"] != key:
            c["key"] = key
            c["done"] = []
            c["opens"] = []
        c["acts"][key] = info["no"]
        if len(c["acts"]) > 12:
            c["acts"] = dict(sorted(c["acts"].items())[-12:])
        self._repair(c)
        if not c["t1"]:
            if not self.ready():
                self.save(c)
                return 0
            top = sorted((b for b in self._bots() if self.L.sim.is_ranked(b)), key=lambda b: -b["mmr"])[:T1_SIZE]
            if len(top) < T1_SIZE:
                self.save(c)
                return 0
            c["t1"] = [b["id"] for b in top]
            self._news([f"The Pro League is here: {', '.join(b['name'] for b in top[:3])} and 13 more are the first 16 pros."],
                       [b["id"] for b in top[:3]], now)
        for i, when in enumerate(saturdays(info["start"], min(now + 1, info["end"]))):
            week = i + 1
            if week in c["done"]:
                continue
            c["done"].append(week)
            self._close_running(("pro_league",), before=when)
            self._challengers_week(c, key, week, when)
            self._league_week(c, key, week, when)
            made += 2
        ep = episode_of(info["no"])
        if info["no"] % 3 == 2 and now >= info["end"] - KWC_DAYS * 86400 and ep not in c["kwc"]:
            c["kwc"].append(ep)
            self._kwc(c, key, ep, now)
            made += 1
        self.save(c)
        self._report_tier()
        return made

    def _repair(self, c):
        """Pros who left the ladder are replaced by the strongest Challengers."""
        if not c["t1"]:
            return
        gone = [pid for pid in c["t1"] if pid != 0 and pid not in self.L.sim.bots]
        if not gone:
            return
        c["t1"] = [pid for pid in c["t1"] if pid not in gone]
        for b in sorted(self._contenders(c["t1"]), key=lambda b: -b["mmr"])[:T1_SIZE - len(c["t1"])]:
            c["t1"].append(b["id"])

    # ------------------------------------------------------------------ events
    def _challengers_week(self, c, key, week, when):
        rng = random.Random(f"{key}:chl:{week}")
        pool = sorted(self._contenders(c["t1"]), key=lambda b: -b["mmr"])[:32]
        if len(pool) < 16:
            return None
        picks = rng.sample(pool, 16)
        st = ev.new_state("challengers", [ev.entrant(b, 0) for b in picks])
        return self._insert("challengers", f"Challengers Week {week}", when, key, st, running=False)

    def _league_week(self, c, key, week, when):
        ents = []
        for pid in c["t1"]:
            if pid == 0:
                ents.append(self._me_entrant())
            elif pid in self.L.sim.bots:
                ents.append(ev.entrant(self.L.sim.bots[pid], 0))
        if len(ents) < 16:
            return None
        mine = 0 in c["t1"]
        st = ev.new_state("pro_league", ents)
        eid = self._insert("pro_league", f"Pro League Week {week}", when, key, st, running=mine)
        if mine:
            self._inbox(f"Pro League Week {week} is ready. Your bracket waits for you until next Saturday at 20:00.", when)
        return eid

    def _kwc(self, c, key, ep, now):
        keys = [k for k, no in c["acts"].items() if episode_of(no) == ep]
        pts = {}
        for k in keys:
            for r in self.standings(LEAGUE_KINDS, k):
                pts[r["pid"]] = pts.get(r["pid"], 0) + r["points"]
        ents = []
        for pid in c["t1"]:
            if pid == 0:
                e = self._me_entrant()
            elif pid in self.L.sim.bots:
                e = ev.entrant(self.L.sim.bots[pid], 0)
            else:
                continue
            e["points"] = pts.get(pid, 0)
            ents.append(e)
        if len(ents) < 16:
            return None
        ents.sort(key=lambda e: (-e["points"], -e["mmr"]))
        for i, e in enumerate(ents):
            e["seed"] = i + 1
        mine = 0 in c["t1"]
        st = ev.new_state("kwc", ents, seeded=True)
        eid = self._insert("kwc", f"Kuro World Cup E{ep}", now, key, st, running=mine)
        if mine:
            self._inbox(f"You are in the Kuro World Cup E{ep}, seeded {next(e['seed'] for e in ents if e['pid'] == 0)} of 16. "
                        "Play it before the act ends.", now)
        else:
            self._news([f"The Kuro World Cup E{ep} has been played."], [], now)
        return eid

    def open_for_player(self):
        """Your weekly Challengers Open: 16 players around your level, best of 1 then best of 3."""
        now = time.time()
        info = self.L.act_info(now)
        if not info:
            raise ValueError("The shared ladder can't be reached right now.")
        c = self.state()
        if not c["t1"]:
            raise ValueError("The pro circuit starts once 300 players are ranked.")
        if 0 in c["t1"]:
            raise ValueError("You are a pro this act: your bracket is the Pro League.")
        if not self.eligible():
            raise ValueError("Challengers opens once your best MMR this act reaches Diamond "
                             f"({round(self.diamond())}).")
        week = self.week_of(now, info)
        if c["key"] == info["key"] and week in c["opens"]:
            raise ValueError("You have played this week's Challengers Open. The next one opens Saturday at 20:00.")
        if self.L.events.active():
            raise ValueError("You are already in a tournament. Finish or leave it first.")
        me = self._me_entrant()
        rng = random.Random()
        aim = me["mmr"] + 150
        near = sorted(self._contenders(c["t1"]), key=lambda b: abs(b["mmr"] - aim) + rng.uniform(0, 160))[:45]
        if len(near) < 15:
            raise ValueError("There are not enough Challengers yet.")
        ents = [ev.entrant(b, 0) for b in rng.sample(near, 15)] + [me]
        st = ev.new_state("challengers_open", ents)
        c["opens"].append(week)
        self.save(c)
        eid = self._insert("challengers_open", f"Challengers Open #{len(c['opens'])}", now, info["key"], st, running=True)
        return self.L.events.get(eid)

    def _close_running(self, kinds, before=None):
        """Forfeit whatever is left of your bracket in events that have run out of time."""
        rows = self.L.store.q(f"SELECT id, state, created FROM events WHERE status='running' AND kind IN "
                              f"({','.join('?' * len(kinds))})", kinds)
        for r in rows:
            if before is not None and r["created"] >= before:
                continue
            st = json.loads(r["state"])
            while ev.pending_player_match(st):
                ev.forfeit_player(st)
                ev.progress(st, self.L.sim)
            ev.progress(st, self.L.sim)
            self.L.events.save(r["id"], st)
            p = self.L.player()
            self.L.finish_event(r["id"], st, p)
            self.L.save_player(p)

    # ------------------------------------------------------------------ the end of an act
    def act_change(self, c, old_key, new_key, now):
        """Top 4 Challengers up, bottom 4 pros down."""
        self._close_running(("pro_league", "kwc", "challengers_open"))
        if not c["t1"]:
            return
        t1 = set(c["t1"])
        ups = [r for r in self.standings(CHALLENGER_KINDS, old_key)
               if r["pid"] not in t1 and (r["pid"] == 0 or r["pid"] in self.L.sim.bots)][:MOVERS]
        table = self.league_rows(old_key)
        downs = list(reversed(table))[:len(ups)]
        down_ids = {r["pid"] for r in downs}
        c["t1"] = [pid for pid in c["t1"] if pid not in down_ids] + [r["pid"] for r in ups]

        def nm(pid):
            if pid == 0:
                return self.L.player()["name"]
            b = self.L.sim.bots.get(pid)
            return b["name"] if b else "?"
        entry = dict(key=old_key, ts=now, up=[dict(pid=r["pid"], name=nm(r["pid"]), points=r["points"]) for r in ups],
                     down=[dict(pid=r["pid"], name=nm(r["pid"]), points=r["points"]) for r in downs],
                     champion=(dict(pid=table[0]["pid"], name=nm(table[0]["pid"]), points=table[0]["points"]) if table else None))
        c["log"].insert(0, entry)
        del c["log"][24:]
        if ups:
            self._news([f"Up to the Pro League: {', '.join(x['name'] for x in entry['up'])}. "
                        f"Down to Challengers: {', '.join(x['name'] for x in entry['down'])}."],
                       [x["pid"] for x in entry["up"] + entry["down"] if x["pid"]], now)
        if 0 in [r["pid"] for r in ups]:
            self._inbox("You made it: you are a pro in the Pro League next act.", now)
        if 0 in down_ids:
            self._inbox("You dropped out of the Pro League. Win your way back through Challengers.", now)

    # ------------------------------------------------------------------ telling people
    def _news(self, texts, ids, now):
        try:
            self.L.living._add([dict(ts=now, kind="circuit", text=t, ids=ids) for t in texts], [])
        except Exception:
            pass

    def _inbox(self, text, now):
        try:
            item = dict(ts=now, kind="circuit", text=text, ids=[])
            self.L.living._add([], [item])
        except Exception:
            pass

    def _report_tier(self):
        """The shared ladder keeps your tier for the act, so others see it and you can wear it as a title."""
        fn = getattr(self.L, "report_pro_tier", None)
        if fn:
            try:
                fn(self.tier())
            except Exception:
                pass

    # ------------------------------------------------------------------ the page
    def view(self):
        now = time.time()
        info = self.L.act_info(now) or self._fallback(now)
        key = info["key"]
        c = self.state()
        tier = self.tier()
        week = self.week_of(now, info)
        nxt = [t for t in saturdays(now, info["end"])]
        ep = episode_of(info["no"])
        kwc_at = info["end"] - KWC_DAYS * 86400 if info["no"] % 3 == 2 else None
        return dict(
            started=bool(c["t1"]), need=PRO_MIN_LADDER, tier=tier, diamond=round(self.diamond()), peak=round(self.player_peak()),
            week=week, next_week=nxt[0] if nxt else None, act_end=info["end"], episode=ep,
            open_done=(c["key"] == key and week in c["opens"]), can_open=bool(c["t1"]) and tier == "t2"
            and not (c["key"] == key and week in c["opens"]),
            league=self.view_rows(self.league_rows(key)) if c["t1"] else [],
            challengers=self.view_rows(self.standings(CHALLENGER_KINDS, key), 20),
            movers=MOVERS, log=c["log"][:6],
            kwc=dict(at=kwc_at, played=ep in c["kwc"], episode=ep, final_act=info["no"] % 3 == 2))

    @staticmethod
    def _fallback(now):
        key, start, end = season_bounds(now)
        return dict(key=key, start=start, end=end, no=0)
