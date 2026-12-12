"""Tournaments.

  cup               Kuro Cup: 8 players around your MMR, single elimination, best of 1 (like the in-game ones)
  challengers       Challengers Week: the weekly tier 2 event of the pro circuit (see circuit.py)
  challengers_open  Challengers Open: your own weekly entry into tier 2, once your act peak is Diamond
  pro_league        Pro League Week: the weekly tier 1 event, the 16 pros
  kwc               Kuro World Cup: once an episode, the 16 pros, the biggest title there is

  major, pro, pro_player   the Kuro Major and Pro Cups from before 1.8. They are not run any more, but
                           old ones stay in the list and their trophies stay on your shelf.

Your own series are real games. Every other series is simulated the same way ladder games are.
Tournament games never change ladder MMR."""

import json
import random
import time

from .core import PRO_MIN_LADDER, lines, season_bounds

FORMATS = {
    "cup": dict(name="Kuro Cup", size=8, bo=[1, 1, 1]),
    "major": dict(name="Kuro Major", size=16, bo=[1, 1, 3, 3]),
    "pro": dict(name="Pro Cup", size=16, bo=[3, 3, 3, 5]),
    "challengers": dict(name="Challengers", size=16, bo=[1, 3, 3, 3]),
    "challengers_open": dict(name="Challengers Open", size=16, bo=[1, 3, 3, 3]),
    "pro_league": dict(name="Pro League", size=16, bo=[3, 3, 3, 5]),
    "kwc": dict(name="Kuro World Cup", size=16, bo=[3, 3, 5, 7]),
}
# the kinds you can be playing in (the bots' own events are played out the moment they are made)
PLAYER_KINDS = ("cup", "major", "pro_player", "challengers_open", "pro_league", "kwc")
ROUND_NAMES = {8: ["Quarterfinals", "Semifinals", "Final"], 16: ["Round of 16", "Quarterfinals", "Semifinals", "Final"]}
PRO_POINTS = [5, 15, 35, 60, 100]       # out in Ro16, QF, SF, runner-up, champion
PLACE_NAMES = {8: ["Top 8", "Top 4", "Runner-up", "Champion"], 16: ["Top 16", "Top 8", "Top 4", "Runner-up", "Champion"]}
SEEDS = {8: [0, 7, 3, 4, 1, 6, 2, 5], 16: [0, 15, 7, 8, 3, 12, 4, 11, 1, 14, 6, 9, 2, 13, 5, 10]}


def entrant(b, seed):
    return dict(pid=b["id"], name=b["name"], clan=b.get("clan", ""), race=b["race"], mmr=round(b["mmr"]), seed=seed)


def new_state(kind, entrants, seeded=False):
    """seeded: the entrants are already in seed order (the World Cup seeds by points, not MMR)."""
    fmt = FORMATS[kind]
    size = fmt["size"]
    entrants = list(entrants) if seeded else sorted(entrants, key=lambda e: -e["mmr"])
    for i, e in enumerate(entrants):
        e["seed"] = i + 1
    order = SEEDS[size]
    first = [dict(a=order[i], b=order[i + 1], wins=[0, 0], winner=None, games=[]) for i in range(0, size, 2)]
    bracket = [first]
    n = size // 4
    while n >= 1:
        bracket.append([dict(a=None, b=None, wins=[0, 0], winner=None, games=[]) for _ in range(n)])
        n //= 2
    return dict(kind=kind, size=size, bo=fmt["bo"], rounds=ROUND_NAMES[size], entrants=entrants, bracket=bracket,
                champion=None, player_place=None, out={})


def player_index(st):
    for i, e in enumerate(st["entrants"]):
        if e["pid"] == 0:
            return i
    return None


def pending_player_match(st):
    """(round number, match) the player has to play next, or None."""
    pi = player_index(st)
    if pi is None:
        return None
    for r, rnd in enumerate(st["bracket"]):
        for m in rnd:
            if m["winner"] is None and pi in (m["a"], m["b"]) and m["a"] is not None and m["b"] is not None:
                return r, m
    return None


def _advance_winner(st, r, idx, winner):
    if r + 1 < len(st["bracket"]):
        nxt = st["bracket"][r + 1][idx // 2]
        nxt["a" if idx % 2 == 0 else "b"] = winner
    else:
        st["champion"] = winner


def _settle(st, r, idx, m, winner):
    m["winner"] = winner
    loser = m["b"] if winner == m["a"] else m["a"]
    st["out"][str(loser)] = r            # round they went out in
    _advance_winner(st, r, idx, winner)


def progress(st, sim, ts=None):
    """Play out every series that doesn't involve the player and is ready to go."""
    ts = ts or time.time()
    pi = player_index(st)
    changed = True
    while changed:
        changed = False
        for r, rnd in enumerate(st["bracket"]):
            need = st["bo"][r] // 2 + 1
            for idx, m in enumerate(rnd):
                if m["winner"] is not None or m["a"] is None or m["b"] is None:
                    continue
                if pi is not None and pi in (m["a"], m["b"]):
                    continue
                ea, eb = st["entrants"][m["a"]], st["entrants"][m["b"]]
                ba, bb = sim.bots.get(ea["pid"]), sim.bots.get(eb["pid"])
                while max(m["wins"]) < need:
                    if ba and bb:
                        w, _, info = sim.play(ba, bb, ts, record=False, rated=False)
                        a_won = w is ba
                        game = dict(map=info["map"], dur=info["dur"], w=0 if a_won else 1)
                    else:
                        a_won = random.random() < 0.5
                        game = dict(map="", dur=600, w=0 if a_won else 1)
                    m["wins"][0 if a_won else 1] += 1
                    m["games"].append(game)
                _settle(st, r, idx, m, m["a"] if m["wins"][0] > m["wins"][1] else m["b"])
                changed = True
    finalize(st)
    return st


def report_player_game(st, won, game_info=None):
    """Record one real game of the player's current series."""
    pm = pending_player_match(st)
    if not pm:
        return st
    r, m = pm
    pi = player_index(st)
    side = 0 if m["a"] == pi else 1
    win_side = side if won else 1 - side
    m["wins"][win_side] += 1
    g = dict(w=win_side)
    g.update(game_info or {})
    m["games"].append(g)
    need = st["bo"][r] // 2 + 1
    if max(m["wins"]) >= need:
        idx = st["bracket"][r].index(m)
        _settle(st, r, idx, m, m["a"] if m["wins"][0] > m["wins"][1] else m["b"])
    return st


def forfeit_player(st):
    """Player abandons the event: their current series is lost."""
    pm = pending_player_match(st)
    if not pm:
        return st
    r, m = pm
    pi = player_index(st)
    idx = st["bracket"][r].index(m)
    _settle(st, r, idx, m, m["b"] if m["a"] == pi else m["a"])
    return st


def finalize(st):
    if st["champion"] is None:
        return
    pi = player_index(st)
    if pi is not None and st["player_place"] is None:
        names = PLACE_NAMES[st["size"]]
        if st["champion"] == pi:
            st["player_place"] = names[-1]
        else:
            st["player_place"] = names[int(st["out"].get(str(pi), 0))]


def finished(st):
    return st["champion"] is not None


def points_table(st):
    """Pro points for everyone in a finished pro event: {pid: points}."""
    out = {}
    nr = len(st["bracket"])
    for i, e in enumerate(st["entrants"]):
        if st["champion"] == i:
            pts = PRO_POINTS[-1]
        else:
            r = int(st["out"].get(str(i), 0))
            pts = PRO_POINTS[r + (len(PRO_POINTS) - 1 - nr)] if nr == 4 else PRO_POINTS[r]
        out[e["pid"]] = pts
    return out


# --------------------------------------------------------------------------- manager
class Events:
    def __init__(self, store, sim):
        self.store = store
        self.sim = sim

    def _row(self, row):
        row = dict(row)
        row["state"] = json.loads(row["state"])
        return row

    def get(self, eid):
        row = self.store.one("SELECT * FROM events WHERE id=?", (eid,))
        return self._row(row) if row else None

    def save(self, eid, st):
        done = finished(st)
        self.store.run("UPDATE events SET state=?, status=?, finished=? WHERE id=?",
                       (json.dumps(st), "finished" if done else "running", time.time() if done else None, eid))

    def active(self):
        # oldest first: a Pro League week can start while you are still in a Kuro Cup
        row = self.store.one(f"SELECT * FROM events WHERE status='running' AND kind IN ({','.join('?' * len(PLAYER_KINDS))}) "
                             "ORDER BY id ASC", PLAYER_KINDS)
        return self._row(row) if row else None

    def list(self, limit=30):
        rows = self.store.q("SELECT id, kind, name, created, finished, status, season, state FROM events ORDER BY created DESC LIMIT ?", (limit,))
        out = []
        for r in rows:
            st = json.loads(r["state"])
            champ = st["entrants"][st["champion"]] if st["champion"] is not None else None
            out.append(dict(id=r["id"], kind=r["kind"], name=r["name"], created=r["created"], finished=r["finished"],
                            status=r["status"], season=r["season"], champion=champ["name"] if champ else None,
                            champion_pid=champ["pid"] if champ else None,
                            player=player_index(st) is not None, player_place=st.get("player_place")))
        return out

    def create_for_player(self, kind, player):
        """Start a tournament with the player in it. kind: cup | major | pro."""
        if self.active():
            raise ValueError("You are already in a tournament. Finish or leave it first.")
        fmt = FORMATS[kind]
        size = fmt["size"]
        rng = random.Random()
        bots = [b for b in self.sim.bots.values() if not b.get("human")]      # other real players are never drafted in
        if kind == "pro":
            top = [b for b in self.sim.standings()[:max(lines()["gm_n"], size)] if not b.get("human")][:32]
            if len(top) < size - 1:
                raise ValueError("There are not enough Grandmasters yet for a Pro Cup.")
            picks = top[:10] + rng.sample(top[10:], size - 1 - 10) if len(top) > size - 1 else top[:size - 1]
        else:
            near = sorted(bots, key=lambda b: abs(b["mmr"] - player["mmr"]) + rng.uniform(0, 140))
            pool = near[: size * 3]
            picks = rng.sample(pool, size - 1)
        ents = [entrant(b, 0) for b in picks]
        ents.append(dict(pid=0, name=player["name"], clan="", race=player.get("race", "terran"), mmr=round(player["mmr"]), seed=0))
        st = new_state(kind, ents)
        n = (self.store.one("SELECT COUNT(*) c FROM events WHERE kind=?", ("pro_player" if kind == "pro" else kind,)) or {"c": 0})["c"] + 1
        name = f"{fmt['name']} #{n}" if kind != "pro" else f"Pro Cup Open #{n}"
        key = season_bounds(time.time())[0]
        eid = self.store.run("INSERT INTO events (kind,name,created,status,season,state) VALUES (?,?,?,?,?,?)",
                             ("pro_player" if kind == "pro" else kind, name, time.time(), "running", key, json.dumps(st)))
        progress(st, self.sim)
        self.save(eid, st)
        return self.get(eid)

    def ensure_weekly_pro(self, now=None):
        """One all-bot Pro Cup per finished Saturday of the current season."""
        now = now or time.time()
        key, start, _ = season_bounds(now)
        have = {r["name"] for r in self.store.q("SELECT name FROM events WHERE kind='pro' AND season=?", (key,))}
        made = 0
        t = start
        week = 0
        while t < now:
            lt = time.localtime(t)
            if lt.tm_wday == 5:                       # Saturday
                week += 1
                when = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 20, 0, 0, 0, 0, -1))
                name = f"Pro Cup Week {week}"
                if when <= now and name not in have:
                    # the pro circuit starts once the ladder has taken shape: the 16 best play it
                    top = self.sim.standings()[:16] if lines()["n"] >= PRO_MIN_LADDER else []
                    if len(top) == 16:
                        st = new_state("pro", [entrant(b, 0) for b in top])
                        progress(st, self.sim, when)
                        self.store.run("INSERT INTO events (kind,name,created,finished,status,season,state) VALUES (?,?,?,?,?,?,?)",
                                       ("pro", name, when, when, "finished", key, json.dumps(st)))
                        made += 1
            t += 86400
        return made

    def pro_standings(self, season_key, player_name="You"):
        pts, played, wins = {}, {}, {}
        for r in self.store.q("SELECT state FROM events WHERE kind IN ('pro','pro_player') AND status='finished' AND season=?", (season_key,)):
            st = json.loads(r["state"])
            names = {e["pid"]: e["name"] for e in st["entrants"]}
            for pid, p in points_table(st).items():
                pts[pid] = pts.get(pid, 0) + p
                played[pid] = played.get(pid, 0) + 1
            champ = st["entrants"][st["champion"]]["pid"]
            wins[champ] = wins.get(champ, 0) + 1
        out = []
        for pid, p in pts.items():
            b = self.sim.bots.get(pid)
            out.append(dict(pid=pid, name=(player_name if pid == 0 else (b["name"] if b else "?")),
                            race=(b["race"] if b else ""), mmr=round(b["mmr"]) if b else None,
                            points=p, events=played.get(pid, 0), titles=wins.get(pid, 0)))
        out.sort(key=lambda x: (-x["points"], -x["titles"]))
        return out
