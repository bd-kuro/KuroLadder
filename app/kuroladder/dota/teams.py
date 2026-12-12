"""Dota teams and organizations.

  Open teams      Anyone can join one near their level. Team queue then gives you the same four teammates every game,
                  in their roles, against another team. Every team has a rating of its own.
  Organizations   Twelve orgs. Each runs a main roster in the Pro League (tier 1) and an academy in the Challengers
                  League (tier 2, with four independent teams). They sign the ladder's best players and look at you
                  too: a good enough rank brings an academy trial offer, and results there bring a call-up.
  Leagues         Eight-week seasons, two matches a week. Your team's league matches are real games you play; one
                  you do not get to before the week ends is played by your stand-in.

All of it is on this PC. Team and league games never move ladder MMR."""

import json
import random
import time

from . import sim as dsim

WEEK = 7 * 86400
SEASON_WEEKS = 8
ORGS = ["Kestrel", "Northwind", "Black Lantern", "Vanta", "Paper Tigers", "Halcyon", "Ironclad", "Saffron", "Nightjar", "Meridian", "Cold Harbor", "Longshot"]
INDEPENDENT = ["Fifth Roshan", "Smoke Break", "Last Pick", "Courier Snipers"]
ADJ = ["Iron", "Pale", "Burning", "Silent", "Crimson", "Hollow", "Gilded", "Feral", "Midnight", "Broken", "Ashen", "Wild", "Northern", "Lucky", "Sleepless", "Velvet", "Salty", "Tilted"]
NOUN = ["Lotus", "Couriers", "Wards", "Roshan Club", "Fountain", "Smoke", "Outpost", "Ancients", "Creep Wave", "Rapier", "Tormentors", "Buyback", "Runes", "Aegis", "Lanterns", "Stack"]
OPEN_TEAMS = 80
TIER_NAME = {"T1": "Pro League", "T2": "Challengers League", "open": "Open"}
T2_TOP_SHARE, T1_TOP_SHARE = 0.10, 0.02          # how high on the ladder you have to be for an academy offer / a call-up


class Teams:
    def __init__(self, ladder):
        self.L = ladder
        self.db = ladder.db
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS teams (id INTEGER PRIMARY KEY, name TEXT, tag TEXT, tier TEXT, org TEXT, roster TEXT, rating REAL DEFAULT 1500,
                                              wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, pts INTEGER DEFAULT 0, played INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS tmatches (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, a INTEGER, b INTEGER, winner INTEGER, tier TEXT, week INTEGER, mine INTEGER DEFAULT 0);
        """)
        self.rng = random.Random()
        if not self.db.execute("SELECT 1 FROM teams LIMIT 1").fetchone():
            self._create()

    # ------------------------------------------------------------------ making the teams
    def _create(self):
        rng = random.Random(5757)
        bots = self.L.sim.bots
        by_role = {r: sorted((b for b in bots.values() if b["role"] == r), key=lambda b: -(b["pot"] + rng.gauss(0, 250))) for r in range(1, 6)}
        rows, tid = [], 1

        def take(role):
            return by_role[role].pop(0)["id"]
        for org in ORGS:                              # the orgs sign the most promising players first: main roster, then academy
            rows.append((tid, org, org[:3].upper() if " " not in org else "".join(w[0] for w in org.split()).upper() + org.split()[-1][1].upper(), "T1", org,
                         json.dumps([take(r) for r in range(1, 6)])))
            tid += 1
        for org in ORGS:
            rows.append((tid, org + " Academy", rows[ORGS.index(org)][2] + "a", "T2", org, json.dumps([take(r) for r in range(1, 6)])))
            tid += 1
        for name in INDEPENDENT:
            rows.append((tid, name, "".join(w[0] for w in name.split()).upper(), "T2", "", json.dumps([take(r) for r in range(1, 6)])))
            tid += 1
        names = set()
        for r in range(1, 6):
            rng.shuffle(by_role[r])
        while len(names) < OPEN_TEAMS:
            name = "%s %s" % (rng.choice(ADJ), rng.choice(NOUN))
            if name in names:
                continue
            names.add(name)
            rows.append((tid, name, "".join(w[0] for w in name.split()).upper()[:3], "open", "", json.dumps([take(r) for r in range(1, 6)])))
            tid += 1
        self.db.executemany("INSERT INTO teams (id,name,tag,tier,org,roster) VALUES (?,?,?,?,?,?)", rows)
        self.L.set_kv("team_season", dict(start=self._monday(self.L.kv("ladder_start") or time.time()), week=-1, no=1))
        self.db.commit()

    @staticmethod
    def _monday(ts):
        lt = time.localtime(ts)
        return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)) - lt.tm_wday * 86400

    # ------------------------------------------------------------------ helpers
    def team(self, tid):
        r = self.db.execute("SELECT * FROM teams WHERE id=?", (int(tid),)).fetchone()
        if not r:
            return None
        t = dict(r)
        t["roster"] = json.loads(t["roster"])
        return t

    def mine(self):
        m = self.L.kv("my_team")
        return m if m and self.team(m["id"]) else None

    def skill(self, t):
        bots, vals = self.L.sim.bots, []
        for i in t["roster"]:
            if i == 0:
                vals.append((self.L.player() or {}).get("mmr", dsim.START_MMR))
            elif i in bots:
                vals.append(self.L.sim.play_skill(bots[i]))
        return sum(vals) / max(1, len(vals))

    def mmr(self, t):
        bots = self.L.sim.bots
        vals = [bots[i]["mmr"] for i in t["roster"] if i in bots]
        return sum(vals) / max(1, len(vals))

    def _result(self, a, b, a_won, tier, week, mine=0, ts=None):
        """Record one team match: ratings (Elo, 32), records, league points."""
        ea = 1.0 / (1.0 + 10 ** ((b["rating"] - a["rating"]) / 400.0))
        d = 32.0 * ((1.0 if a_won else 0.0) - ea)
        league = tier in ("T1", "T2") and week is not None
        for t, won, dd in ((a, a_won, d), (b, not a_won, -d)):
            self.db.execute("UPDATE teams SET rating=rating+?, wins=wins+?, losses=losses+?, pts=pts+?, played=played+? WHERE id=?",
                            (dd, int(won), int(not won), 3 * int(won) if league else 0, 1 if league else 0, t["id"]))
        self.db.execute("INSERT INTO tmatches (ts,a,b,winner,tier,week,mine) VALUES (?,?,?,?,?,?,?)",
                        (ts or time.time(), a["id"], b["id"], a["id"] if a_won else b["id"], tier, -1 if week is None else week, mine))

    # ------------------------------------------------------------------ the clock: weeks, league matches, scouting
    def tick(self, now=None):
        now = now or time.time()
        s = self.L.kv("team_season")
        week = int((now - s["start"]) // WEEK)
        changed = False
        while s["week"] < week:
            s["week"] += 1
            self._close_week(s["week"] - 1, s)
            if s["week"] and s["week"] % SEASON_WEEKS == 0:
                self._new_season(s)
            self._open_week(s["week"], s["start"] + s["week"] * WEEK)
            changed = True
        if changed:
            self.L.set_kv("team_season", s)
        self._scout(now)
        if changed:
            self.db.commit()

    def _open_week(self, week, ts):
        """This week's matches. Bot teams' games are decided now; yours wait for you."""
        rng, mine = self.rng, self.mine()
        fixtures = []
        for tier in ("T1", "T2", "open"):
            teams = [self.team(r["id"]) for r in self.db.execute("SELECT id FROM teams WHERE tier=?", (tier,)).fetchall()]
            for rnd in range(2):
                teams.sort(key=lambda t: t["rating"] + rng.gauss(0, 60))
                if rnd:
                    teams = teams[1:] + teams[:1]
                for i in range(0, len(teams) - 1, 2):
                    a, b = self.team(teams[i]["id"]), self.team(teams[i + 1]["id"])
                    if mine and mine["id"] in (a["id"], b["id"]):
                        fixtures.append(dict(week=week, opp=b["id"] if a["id"] == mine["id"] else a["id"], tier=tier, done=False))
                        continue
                    self._result(a, b, rng.random() < dsim.expected(self.skill(a), self.skill(b)), tier, week, ts=ts + rng.uniform(0, WEEK * 0.9))
        self.L.set_kv("fixtures", fixtures)

    def _close_week(self, week, s):
        """Your matches you did not play are played by your stand-in. Then the transfer window: one move per pro team."""
        mine = self.mine()
        for f in self.L.kv("fixtures") or []:
            if not f["done"] and mine:
                a, b = self.team(mine["id"]), self.team(f["opp"])
                if a and b:
                    self._result(a, b, self.rng.random() < dsim.expected(self.skill(a), self.skill(b)), f["tier"], f["week"])
        self.L.set_kv("fixtures", [])
        if week < 0:
            return
        bots, signed = self.L.sim.bots, set()
        pro = [self.team(r["id"]) for r in self.db.execute("SELECT id FROM teams WHERE tier IN ('T1','T2') ORDER BY tier, rating DESC").fetchall()]
        for t in pro:
            signed.update(t["roster"])
        for t in pro:
            seats = [(bots[i]["mmr"], n) for n, i in enumerate(t["roster"]) if i in bots and self.L.sim.is_ranked(bots[i])]
            if not seats:
                continue
            low, n = min(seats)
            free = [b for b in bots.values() if b["role"] == n + 1 and b["id"] not in signed and self.L.sim.is_ranked(b) and b["mmr"] > low + 200]
            if free:
                best = max(free, key=lambda b: b["mmr"])
                signed.add(best["id"])
                t["roster"][n] = best["id"]
                self.db.execute("UPDATE teams SET roster=? WHERE id=?", (json.dumps(t["roster"]), t["id"]))

    def _new_season(self, s):
        champs = {}
        for tier in ("T1", "T2"):
            top = self.db.execute("SELECT id, name FROM teams WHERE tier=? ORDER BY pts DESC, rating DESC LIMIT 1", (tier,)).fetchone()
            if top:
                champs[tier] = top["name"]
        hist = self.L.kv("team_champions") or []
        hist.append(dict(no=s.get("no", 1), **champs))
        self.L.set_kv("team_champions", hist[-20:])
        s["no"] = s.get("no", 1) + 1
        self.db.execute("UPDATE teams SET pts=0, played=0")

    def _scout(self, now):
        """Orgs look at the ladder. One standing offer at a time; they do not ask twice in a week."""
        p = self.L.player()
        if not p or p.get("placements_left"):
            return
        offers = [o for o in (self.L.kv("team_offers") or []) if o["until"] > now]
        last = self.L.kv("team_scouted") or 0
        mine = self.mine()
        ranked = self.L.sim.standings()
        if len(ranked) < 200 or now - last < WEEK or offers:
            self.L.set_kv("team_offers", offers)
            return
        share = (1 + sum(1 for b in ranked if b["mmr"] > p["mmr"])) / float(len(ranked) + 1)
        my_tier = self.team(mine["id"])["tier"] if mine else None
        offer = None
        if my_tier == "T2" and (share <= T1_TOP_SHARE or (mine.get("games", 0) >= 6 and mine.get("wins", 0) >= 0.6 * mine["games"])):
            t2 = self.team(mine["id"])
            main = self.db.execute("SELECT id FROM teams WHERE tier='T1' AND org=? AND org!=''", (t2["org"],)).fetchone() or \
                self.db.execute("SELECT id FROM teams WHERE tier='T1' ORDER BY rating LIMIT 1").fetchone()
            t = self.team(main["id"])
            offer = dict(id=t["id"], tier="T1", text="%s are calling you up to the main roster. You'd play the %s as their %s." % (t["name"], TIER_NAME["T1"], ""))
        elif my_tier not in ("T1", "T2") and share <= T2_TOP_SHARE:
            rows = self.db.execute("SELECT id FROM teams WHERE tier='T2' ORDER BY rating").fetchall()
            t = self.team(self.rng.choice(rows[:8])["id"])
            offer = dict(id=t["id"], tier="T2", text="%s have been watching your ladder games and want you on a trial. You'd play the %s as their %s." % (t["name"], TIER_NAME["T2"], ""))
        if offer:
            from .ladder import ROLES
            offer["text"] = offer["text"].replace(" as their .", " as their %s." % ROLES[p.get("role", 2)].lower())
            offer.update(ts=now, until=now + 5 * 86400)
            self.L.set_kv("team_offers", [offer])
            self.L.set_kv("team_scouted", now)

    # ------------------------------------------------------------------ joining and leaving
    def join(self, tid, offer=False):
        L = self.L
        with L.lock:
            p = L.player()
            t = self.team(tid)
            if not p or not t:
                raise ValueError("Team not found.")
            if L.current and L.current["phase"] in ("found", "launching", "playing"):
                raise ValueError("Finish or cancel your current match first.")
            offers = L.kv("team_offers") or []
            if t["tier"] != "open" and not any(o["id"] == t["id"] and o["until"] > time.time() for o in offers):
                raise ValueError("%s haven't made you an offer. Pro teams scout the ladder; climb and they come to you." % t["name"])
            if t["tier"] == "open" and not p.get("placements_left") and abs(self.mmr(t) - p["mmr"]) > 900:
                raise ValueError("%s are looking for players nearer their own level." % t["name"])
            self.leave()
            seat = p.get("role", 2) - 1
            benched = t["roster"][seat]
            t["roster"][seat] = 0
            self.db.execute("UPDATE teams SET roster=? WHERE id=?", (json.dumps(t["roster"]), t["id"]))
            L.set_kv("my_team", dict(id=t["id"], since=time.time(), seat=seat, benched=benched, games=0, wins=0))
            L.set_kv("team_offers", [o for o in offers if o["id"] != t["id"]])
            L.set_kv("fixtures", [])
            self.db.commit()
            return self.view()

    def decline(self, tid):
        self.L.set_kv("team_offers", [o for o in (self.L.kv("team_offers") or []) if o["id"] != int(tid)])
        return self.view()

    def leave(self):
        L = self.L
        with L.lock:
            m = self.mine()
            if m:
                t = self.team(m["id"])
                t["roster"][m["seat"]] = m["benched"]
                self.db.execute("UPDATE teams SET roster=? WHERE id=?", (json.dumps(t["roster"]), t["id"]))
            L.set_kv("my_team", None)
            L.set_kv("fixtures", [])
            self.db.commit()

    # ------------------------------------------------------------------ playing
    def play(self, fixture=None):
        """Team queue (no fixture): a match against a team near your team's rating. Or one of this week's league matches."""
        L = self.L
        with L.lock:
            m = self.mine()
            if not m:
                raise ValueError("Join a team first.")
            mine = self.team(m["id"])
            if (L.player() or {}).get("role", 2) - 1 != m["seat"]:
                raise ValueError("Your seat on %s is %s. Change your role back on the Play page, or leave and rejoin." % (mine["name"], ["carry", "mid", "offlane", "soft support", "hard support"][m["seat"]]))
            fx = L.kv("fixtures") or []
            if fixture is not None:
                f = fx[int(fixture)]
                if f["done"]:
                    raise ValueError("That match has been played.")
                opp, league = self.team(f["opp"]), f["tier"]
            else:
                rows = self.db.execute("SELECT id FROM teams WHERE tier=? AND id!=? ORDER BY ABS(rating-?) LIMIT 6", (mine["tier"], mine["id"], mine["rating"])).fetchall()
                opp, league = self.team(self.rng.choice(rows)["id"]), None
            return L.find_match(fixed=dict(team=[i for i in mine["roster"] if i], enemy=opp["roster"],
                                           tmatch=dict(opp=opp["id"], opp_name=opp["name"], league=TIER_NAME[league] if league else None, fixture=fixture, team=mine["name"])))

    def on_result(self, c, won):
        m = self.mine()
        tm = c.get("tmatch") or {}
        if not m or won is None:
            return
        a, b = self.team(m["id"]), self.team(tm.get("opp"))
        if not a or not b:
            return
        fx = self.L.kv("fixtures") or []
        f = fx[int(tm["fixture"])] if tm.get("fixture") is not None and int(tm["fixture"]) < len(fx) else None
        self._result(a, b, won, f["tier"] if f else a["tier"], f["week"] if f else None, mine=1)
        if f:
            f["done"] = True
            self.L.set_kv("fixtures", fx)
        m["games"] = m.get("games", 0) + 1
        m["wins"] = m.get("wins", 0) + int(won)
        self.L.set_kv("my_team", m)
        self.db.commit()

    # ------------------------------------------------------------------ views
    def _team_view(self, t, full=False):
        from .ladder import ROLES, medal_label
        bots, sim = self.L.sim.bots, self.L.sim
        p = self.L.player() or {}
        players = []
        for n, i in enumerate(t["roster"]):
            if i == 0:
                players.append(dict(id=0, name=p.get("name", "You"), role=ROLES[n + 1], medal=medal_label(p.get("mmr", 0)) if not p.get("placements_left") else "Uncalibrated", me=True))
            elif i in bots:
                b = bots[i]
                players.append(dict(id=i, name=b["name"], role=ROLES[n + 1], medal=medal_label(b["mmr"]) if sim.is_ranked(b) else "Uncalibrated"))
        out = dict(id=t["id"], name=t["name"], tag=t["tag"], tier=t["tier"], tier_name=TIER_NAME[t["tier"]], org=t["org"], rating=round(t["rating"]), wins=t["wins"], losses=t["losses"],
                   pts=t["pts"], played=t["played"], players=players)
        if full:
            rows = self.db.execute("SELECT * FROM tmatches WHERE a=? OR b=? ORDER BY id DESC LIMIT 12", (t["id"], t["id"])).fetchall()
            names = {r["id"]: r["name"] for r in self.db.execute("SELECT id, name FROM teams").fetchall()}
            out["recent"] = [dict(ts=r["ts"], opp=names.get(r["b"] if r["a"] == t["id"] else r["a"], "?"), won=r["winner"] == t["id"], league=r["week"] >= 0, mine=bool(r["mine"])) for r in rows]
        return out

    def view(self, tid=None):
        L = self.L
        with L.lock:
            self.tick()
            if tid:
                t = self.team(tid)
                return dict(team=self._team_view(t, True)) if t else None
            p, m, s = L.player(), self.mine(), L.kv("team_season")
            out = dict(onboarded=bool(p), season=s.get("no", 1), week=s["week"] % SEASON_WEEKS + 1, weeks=SEASON_WEEKS, champions=(L.kv("team_champions") or [])[-5:],
                       offers=[dict(o, team=self._team_view(self.team(o["id"]))) for o in (L.kv("team_offers") or []) if o["until"] > time.time() and self.team(o["id"])])
            if m:
                t = self.team(m["id"])
                out["mine"] = dict(self._team_view(t, True), my_games=m.get("games", 0), my_wins=m.get("wins", 0), seat_ok=(p or {}).get("role", 2) - 1 == m["seat"])
                out["fixtures"] = [dict(i=i, opp=self.team(f["opp"])["name"], opp_id=f["opp"], done=f["done"], league=TIER_NAME[f["tier"]]) for i, f in enumerate(L.kv("fixtures") or []) if self.team(f["opp"])]
            leagues = {}
            for tier in ("T1", "T2"):
                rows = self.db.execute("SELECT * FROM teams WHERE tier=? ORDER BY pts DESC, rating DESC", (tier,)).fetchall()
                leagues[tier] = [dict(id=r["id"], name=r["name"], tag=r["tag"], pts=r["pts"], played=r["played"], rating=round(r["rating"]), mine=bool(m and m["id"] == r["id"])) for r in rows]
            out["leagues"] = leagues
            centre = p["mmr"] if p else dsim.START_MMR
            opens = [self.team(r["id"]) for r in self.db.execute("SELECT id FROM teams WHERE tier='open'").fetchall()]
            opens.sort(key=lambda t: abs(self.mmr(t) - centre))
            out["open"] = [dict(self._team_view(t), avg=round(self.mmr(t))) for t in opens[:12] if not (m and m["id"] == t["id"])]
            return out
