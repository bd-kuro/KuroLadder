"""The living ladder. No StarCraft runs for any of this: bot-vs-bot games are simulated from each
bot's hidden skill, form, tilt, matchup and map habits, playstyle clashes and when they like to play.

Time is real time. A simulated game lasts as long as a real one, a bot is in one game at a time, and
the result only counts when the game ends. Close the app for two days and, next time it opens, two
days of ladder are worked out from the clock - never more games than real time allows.

Everyone starts a new ladder unranked at the same hidden MMR. Bots have a current skill and a ceiling
(potential) and get better by playing, so ranks spread out and shift the way a real ladder's do."""

import json
import math
import random
import time

from .core import (BOT_MMR_MAX, K_BASE, MAPS, PLACEMENTS, RATING_SCALE, START_MMR, clamp, expected,
                   SOFT_PULL, hard_act, provisional_k, season_bounds, strength)
from . import core, roster

BOT_K = 2.3                     # bots take bigger steps than the base (about 50 for an even game, your minimum)
WIDE_SHARE, WIDE_SPREAD, WIDE_REACH = 0.25, 600.0, 1500.0      # one search in four goes wide (see matchmake)
SLUMP_FROM, SLUMP_LOSS = 4, 10.0
RUST_AFTER_DAYS, RUST_PER_NIGHT, RUST_FLOOR = 3, 0.004, 0.85
STEP = 60                       # matchmaking runs once per simulated minute
SESSION_SLOT = 900              # people decide to sit down and play in 15-minute blocks
SLOTS_PER_DAY = 86400 // SESSION_SLOT
MAX_CATCHUP_DAYS = 45
KEEP_SIM_GAMES = 160000

# how busy the ladder is by local hour (average 1.0)
HOUR_CURVE = [0.45, 0.30, 0.20, 0.14, 0.12, 0.14, 0.22, 0.38, 0.55, 0.70, 0.82, 0.95,
              1.05, 1.10, 1.12, 1.18, 1.30, 1.50, 1.75, 1.98, 2.10, 2.00, 1.55, 0.95]
_avg = sum(HOUR_CURVE) / 24.0
HOUR_CURVE = [h / _avg for h in HOUR_CURVE]

# playstyle clashes: MMR-equivalent edge of the first style over the second (full size at low MMR)
STYLE_EDGE = {
    ("cheese", "macro"): 90, ("cheese", "standard"): 25, ("cheese", "turtle"): -45, ("cheese", "harass"): 20,
    ("cheese", "allin"): -10, ("allin", "macro"): 70, ("allin", "turtle"): -60, ("allin", "standard"): 15,
    ("macro", "turtle"): 50, ("macro", "standard"): 20, ("macro", "harass"): -20, ("timing", "macro"): 30,
    ("timing", "turtle"): -20, ("harass", "turtle"): 40, ("harass", "standard"): 10, ("standard", "turtle"): 15,
}


def style_edge(a: str, b: str, skill: float) -> float:
    e = STYLE_EDGE.get((a, b))
    if e is None:
        e = -STYLE_EDGE.get((b, a), 0)
    return e * clamp(1.25 - skill / 6000.0, 0.3, 1.0)


class Sim:
    def __init__(self, store, rng=None):
        self.store = store
        self.rng = rng or random.Random()
        self.bots = {}
        self.sessions = {}          # bot id -> time their session ends
        self.ready = {}             # bot id -> time they queue for the next game
        self.live = []              # games being played right now
        self.busy = set()
        self.dirty = set()
        self.pending_games = []
        self._rank_cache = None
        self.season_no = int(self.store.get("season_no", 0) or 0)
        self.load()

    # ------------------------------------------------------------------ data
    def load(self):
        self.bots = {}
        for r in self.store.q("SELECT * FROM bots WHERE retired=0"):
            try:
                r["x"] = json.loads(r.get("extra") or "{}")
            except Exception:
                r["x"] = {}
            self.bots[r["id"]] = r
        st = self.store.get("sim_state", {}) or {}
        self.sessions = {int(k): v for k, v in (st.get("sessions") or {}).items() if int(k) in self.bots}
        self.ready = {int(k): v for k, v in (st.get("ready") or {}).items() if int(k) in self.bots}
        self.live = [g for g in (st.get("live") or []) if g["a"] in self.bots and g["b"] in self.bots]
        self.busy = {g["a"] for g in self.live} | {g["b"] for g in self.live}
        self._rank_cache = None

    def save(self):
        if self.dirty:
            rows = []
            for bid in self.dirty:
                b = self.bots.get(bid)
                if not b:
                    continue
                rows.append((b["skill"], b["mmr"], b["peak"], b["season_peak"], b["wins"], b["losses"], b["s_wins"],
                             b["s_losses"], b["streak"], b["form"], b["trend"], b["last_played"], b["activity"],
                             json.dumps(b["x"]), bid))
            self.store.many("UPDATE bots SET skill=?, mmr=?, peak=?, season_peak=?, wins=?, losses=?, s_wins=?, "
                            "s_losses=?, streak=?, form=?, trend=?, last_played=?, activity=?, extra=? WHERE id=?", rows)
            self.dirty = set()
        if self.pending_games:
            self.store.many("INSERT INTO sim_games (ts,a,b,winner,map,dur,a_mmr,b_mmr,delta,note,a_race,b_race,a_after,b_after) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", self.pending_games)
            self.pending_games = []
            row = self.store.one("SELECT COUNT(*) c, MAX(id) m FROM sim_games")
            if row and row["c"] > KEEP_SIM_GAMES * 1.15:
                self.store.run("DELETE FROM sim_games WHERE id < ?", (row["m"] - KEEP_SIM_GAMES,))
        self.store.set("sim_state", dict(sessions=self.sessions, ready=self.ready, live=self.live))

    # ------------------------------------------------------------------ ranking
    @staticmethod
    def is_ranked(b):
        return b["s_wins"] + b["s_losses"] >= PLACEMENTS

    def standings(self, player=None):
        """Everyone who has finished placements, best first. The player (id 0) is slotted in if ranked."""
        if self._rank_cache is None:
            self._rank_cache = sorted((b for b in self.bots.values() if self.is_ranked(b)), key=lambda b: -b["mmr"])
        rows = self._rank_cache
        if player and player.get("ranked"):
            out, placed = [], False
            for b in rows:
                if not placed and player["mmr"] >= b["mmr"]:
                    out.append(player)
                    placed = True
                out.append(b)
            if not placed:
                out.append(player)
            return out
        return list(rows)

    def unranked(self):
        return [b for b in self.bots.values() if not self.is_ranked(b)]

    def invalidate(self):
        self._rank_cache = None

    def gm_cut(self, player=None):
        """MMR of the last Grandmaster right now (Grandmaster is the top 50 of the ladder)."""
        rows = self.standings(player)
        n = core.lines()["gm_n"]
        if n and len(rows) >= n:
            return rows[n - 1]["mmr"]
        return rows[0]["mmr"] if rows else float(START_MMR)

    def rank_of(self, mmr):
        rows = self.standings(None)
        lo, hi = 0, len(rows)
        while lo < hi:                      # rows are sorted high -> low
            mid = (lo + hi) // 2
            if rows[mid]["mmr"] > mmr:
                lo = mid + 1
            else:
                hi = mid
        return lo + 1

    # ------------------------------------------------------------------ who is online
    def hour_weight(self, b, ts):
        h = (time.gmtime(ts).tm_hour + b["tz"] + int(b["night"] * 4) - 1) % 24
        wd = time.gmtime(ts + b["tz"] * 3600).tm_wday
        return HOUR_CURVE[h] * (1.25 if wd >= 5 else 0.93)

    def online(self):
        return [self.bots[i] for i in self.sessions if i in self.bots]

    def in_game(self, bid):
        for g in self.live:
            if g["a"] == bid or g["b"] == bid:
                return g
        return None

    # ------------------------------------------------------------------ one game
    def effective(self, a, b, b_race, game_map):
        s = strength(a) + a["form"]
        s += {"terran": a["off_t"], "zerg": a["off_z"], "protoss": a["off_p"]}.get(b_race, 0.0)
        if game_map == a["fav_map"]:
            s += 25
        elif game_map == a["bad_map"]:
            s -= 25
        s += style_edge(a["style"], b["style"], strength(a))
        st = a["streak"]
        if st < 0:
            s -= min(-st, 5) * 14 * a["tilt"]
        elif st > 0:
            s += min(st, 5) * 4
        return s

    def race_for(self, b):
        return b["race"] if b["race"] != "random" else self.rng.choice(["terran", "zerg", "protoss"])

    def duration(self, a, b):
        r = self.rng
        styles = {a["style"], b["style"]}
        quit_prone = (a["gg"] == "ragequit" or b["gg"] == "ragequit")
        if quit_prone and r.random() < 0.07:
            return int(r.uniform(70, 235)), "rage quit"
        if "cheese" in styles and r.random() < 0.6:
            return int(r.uniform(190, 430)), "cheese"
        if "allin" in styles and r.random() < 0.5:
            return int(r.uniform(330, 620)), "all-in"
        base = r.lognormvariate(math.log(720), 0.38)
        if "turtle" in styles or styles == {"macro"}:
            base *= 1.35
        return int(clamp(base, 240, 3000)), ""

    def win_prob(self, a, b, ra, rb, game_map):
        ea, eb = self.effective(a, b, rb, game_map), self.effective(b, a, ra, game_map)
        return 1.0 / (1.0 + 10 ** (-(ea - eb) / RATING_SCALE))

    def practice(self, b, won):
        """Playing makes you better, a little, toward your ceiling. Losses teach slightly more."""
        x = b["x"]
        pot = x.get("pot", b["skill"])
        gap = pot - b["skill"]
        if gap > 0:
            b["skill"] += gap * x.get("learn", 0.004) * (1.15 if not won else 0.9)
        # tilt: from the fourth loss in a row each further loss costs real skill; playing brings it back
        if not won and b["streak"] <= -SLUMP_FROM:
            b["skill"] = max(900.0, b["skill"] - SLUMP_LOSS * (b.get("tilt") or 0.0))

    def delta(self, b, opp_mmr, won):
        """A bot's MMR change: results only (same as the shared ladder's service: botDelta). A plain
        step, no placements, minimums or streak bonus, and no reference to how well the bot plays."""
        k = BOT_K * provisional_k(b["s_wins"] + b["s_losses"], self.season_no)
        return k * ((1.0 if won else 0.0) - expected(b["mmr"], opp_mmr))

    def apply(self, w, l, w_race, l_race, ts, game_map, dur, note, record=True):
        """Rate a finished game between two bots."""
        # see delta(): results only
        w_before, l_before = w["mmr"], l["mmr"]
        w["mmr"] = min(BOT_MMR_MAX, w["mmr"] + self.delta(w, l_before, True))
        l["mmr"] = max(600.0, l["mmr"] + self.delta(l, w_before, False))
        for x, won, opp_race in ((w, True, l_race), (l, False, w_race)):
            x["wins" if won else "losses"] += 1
            x["s_wins" if won else "s_losses"] += 1
            x["streak"] = (x["streak"] + 1 if x["streak"] > 0 else 1) if won else (x["streak"] - 1 if x["streak"] < 0 else -1)
            if self.is_ranked(x):
                x["peak"] = max(x["peak"], x["mmr"])
                x["season_peak"] = max(x["season_peak"], x["mmr"])
            x["last_played"] = ts
            rec = x["x"].setdefault("vs", {}).setdefault(opp_race[0].upper(), [0, 0])
            rec[0 if won else 1] += 1
            mrec = x["x"].setdefault("maps", {}).setdefault(game_map, [0, 0])
            mrec[0 if won else 1] += 1
            self.practice(x, won)
            self.dirty.add(x["id"])
        if record:
            # stored from player a's side = the winner here
            self.pending_games.append((ts, w["id"], l["id"], w["id"], game_map, dur, round(w_before, 1), round(l_before, 1),
                                       round(w["mmr"] - w_before, 1), note, w_race, l_race, round(w["mmr"], 1), round(l["mmr"], 1)))
        self._rank_cache = None

    def play(self, a, b, ts, game_map=None, record=True, rated=True):
        """Decide one game instantly (used for tournament series). Returns (winner, loser, info)."""
        r = self.rng
        game_map = game_map or r.choice(MAPS)
        ra, rb = self.race_for(a), self.race_for(b)
        p = self.win_prob(a, b, ra, rb, game_map)
        a_won = r.random() < p
        w, l = (a, b) if a_won else (b, a)
        dur, note = self.duration(a, b)
        if rated:
            self.apply(w, l, ra if a_won else rb, rb if a_won else ra, ts, game_map, dur, note, record)
        return w, l, dict(map=game_map, dur=dur, note=note, p=p, races=(ra, rb))

    # ------------------------------------------------------------------ time
    def start_sessions(self, ts):
        """Every 15 minutes some people sit down to play for a while."""
        r = self.rng
        # the first day of a season everyone wants their rank back and plays far more than usual
        rush = 2.5 if ts - season_bounds(ts)[1] < 86400 else 1.0
        for b in self.bots.values():
            if b["id"] in self.sessions:
                continue
            mean_games = 2.0 + b["activity"] * 0.35
            p_start = rush * b["activity"] * self.hour_weight(b, ts) / SLOTS_PER_DAY / mean_games
            if r.random() < p_start:
                games = 1 + int(r.expovariate(1.0 / mean_games))
                start = ts + r.uniform(0, SESSION_SLOT)
                self.sessions[b["id"]] = start + games * r.uniform(780, 1080)
                self.ready[b["id"]] = start

    def finish_games(self, ts):
        if not self.live:
            return 0
        done = [g for g in self.live if g["end"] <= ts]
        if not done:
            return 0
        self.live = [g for g in self.live if g["end"] > ts]
        r = self.rng
        for g in sorted(done, key=lambda g: g["end"]):
            a, b = self.bots.get(g["a"]), self.bots.get(g["b"])
            self.busy.discard(g["a"])
            self.busy.discard(g["b"])
            if not a or not b:
                continue
            p = self.win_prob(a, b, g["ra"], g["rb"], g["map"])
            a_won = r.random() < p
            w, l = (a, b) if a_won else (b, a)
            self.apply(w, l, g["ra"] if a_won else g["rb"], g["rb"] if a_won else g["ra"], g["end"], g["map"], g["dur"], g["note"])
            for x in (a, b):
                # a breather, then back in the queue if the session isn't over
                self.ready[x["id"]] = g["end"] + r.uniform(25, 200) + (r.uniform(60, 400) if x["streak"] <= -3 else 0)
        return len(done)

    def matchmake(self, ts):
        """Pair people who are sitting in the queue. The longer someone waits, the wider the search."""
        for bid in [i for i, end in self.sessions.items() if end <= ts and i not in self.busy]:
            del self.sessions[bid]
            self.ready.pop(bid, None)
        queue = [self.bots[i] for i, t in self.ready.items() if t <= ts and i in self.sessions and i not in self.busy and i in self.bots]
        if len(queue) < 2:
            return 0
        r = self.rng
        # Most games are between neighbours on the ladder; one search in four goes wide, the way a real
        # queue does when nobody close is around. Those games are what lets results alone sort the
        # whole ladder: with only neighbour games MMR takes months to spread out.
        wide, keys = set(), {}
        for b in queue:
            if r.random() < WIDE_SHARE:
                wide.add(b["id"])
                keys[b["id"]] = b["mmr"] + r.gauss(0, WIDE_SPREAD)
            else:
                keys[b["id"]] = b["mmr"] + r.gauss(0, 40)
        queue.sort(key=lambda b: keys[b["id"]])
        n, i = 0, 0
        while i < len(queue) - 1:
            a, b = queue[i], queue[i + 1]
            waited = ts - min(self.ready[a["id"]], self.ready[b["id"]])
            rematch = a["x"].get("last") == b["id"] or b["x"].get("last") == a["id"]
            reach = WIDE_REACH if (a["id"] in wide or b["id"] in wide) else 150 + waited * 1.5
            if abs(a["mmr"] - b["mmr"]) <= reach and not (rematch and waited < 600):
                a["x"]["last"], b["x"]["last"] = b["id"], a["id"]
                dur, note = self.duration(a, b)
                game = dict(a=a["id"], b=b["id"], ra=self.race_for(a), rb=self.race_for(b), map=r.choice(MAPS),
                            start=ts, end=ts + 20 + dur, dur=dur, note=note)
                self.live.append(game)
                self.busy.add(a["id"])
                self.busy.add(b["id"])
                del self.ready[a["id"]]
                del self.ready[b["id"]]
                n += 1
                i += 2
            else:
                i += 1
        return n

    def new_day(self, ts):
        """Form swings from day to day; ceilings creep; the odd player changes how much they play."""
        r = self.rng
        for b in self.bots.values():
            b["form"] = round(0.6 * b["form"] + r.gauss(0, 45), 1)
            x = b["x"]
            if "pot" in x:
                x["pot"] = clamp(x["pot"] + b["trend"] + r.gauss(0, 1.5), 900.0, 6900.0)
                if b["skill"] > x["pot"]:
                    b["skill"] -= (b["skill"] - x["pot"]) * 0.05      # nobody plays above their ceiling for long
                # rust: three days without a game and skill starts to slip, down to 15% off the ceiling
                last = b.get("last_played") or 0
                if 0 < last < ts - RUST_AFTER_DAYS * 86400 and b["skill"] > 900.0 + RUST_FLOOR * (x["pot"] - 900.0):
                    b["skill"] -= (b["skill"] - 900.0) * RUST_PER_NIGHT
            if r.random() < 0.015:
                b["trend"] = round(r.choice([0.0, 0.0, 0.0, r.uniform(1.0, 5.0), r.uniform(-4.0, -1.0)]), 2)
            if r.random() < 0.01:
                b["activity"] = round(clamp(b["activity"] * r.choice([0.5, 0.7, 1.4, 2.0]), 0.2, 26.0), 2)
            # Rare turning points: something clicks (new coach, new build, finally fixed their macro)
            # or they burn out. This is how a Bronze player can end up near the top, or a pro can fall.
            if "pot" in x:
                roll = r.random()
                if roll < 0.0025 * (1.5 if b["activity"] > 6 else 1.0):
                    x["pot"] = clamp(x["pot"] + r.uniform(300, 1000), 900.0, 6900.0)
                    x["learn"] = max(x.get("learn", 0.004), 0.01)
                    x["arc"] = "rising"
                elif roll > 0.9982:
                    x["pot"] = clamp(x["pot"] - r.uniform(250, 700), 900.0, 6900.0)
                    b["activity"] = round(max(0.3, b["activity"] * 0.6), 2)
                    x["arc"] = "falling"
            self.dirty.add(b["id"])

    def advance(self, now=None, on_month=None):
        """Work out everything that happened between the last tick and now. Returns games finished."""
        now = now or time.time()
        last = self.store.get("sim_time")
        if last is None:
            self.store.set("sim_time", now)
            return 0
        if now - last > MAX_CATCHUP_DAYS * 86400:
            last = now - MAX_CATCHUP_DAYS * 86400
            self.live, self.busy, self.sessions, self.ready = [], set(), {}, {}
        if now - last < STEP:
            return 0
        games = 0
        t = last
        day = int((t + 4 * 3600) // 86400)
        slot = int(t // SESSION_SLOT)
        key = season_bounds(t)[0]
        while t + STEP <= now:
            t += STEP
            core.CLOCK = t          # how a bot plays depends on the week it is, so replay with the right clock
            games += self.finish_games(t)
            s2 = int(t // SESSION_SLOT)
            if s2 != slot:
                slot = s2
                k2 = season_bounds(t)[0]
                if k2 != key:
                    self.save()
                    if on_month:
                        on_month(key, k2, t)
                    key = k2
                d2 = int((t + 4 * 3600) // 86400)
                if d2 != day:
                    day = d2
                    self.new_day(t)
                self.start_sessions(t)
            self.matchmake(t)
        core.CLOCK = None
        self.store.set("sim_time", t)
        self.save()
        return games

    # ------------------------------------------------------------------ seasons
    def season_reset(self, new_key, ts, churn=True):
        """New month, new act: records reset and everyone plays placements again. A new act pulls
        every MMR a quarter of the way back to the start (soft reset); the first act of an episode
        puts everyone back on the start (hard reset). What a bot has learned stays. A few people
        quit and new accounts appear."""
        r = self.rng
        self.season_no = int(self.store.get("season_no", 0) or 0)
        pull = 1.0 if hard_act(self.season_no) else SOFT_PULL
        quitters = []
        for b in self.bots.values():
            if churn:
                b["mmr"] += (START_MMR - b["mmr"]) * pull
                b["x"]["perf"] = 0.0
            b["s_wins"] = b["s_losses"] = 0
            b["season_peak"] = b["mmr"]
            b["streak"] = 0
            self.dirty.add(b["id"])
            if churn and r.random() < 0.03 and b["mmr"] < 5000 and b["id"] not in self.busy:
                quitters.append(b)
        self.save()
        for b in quitters:
            self.store.run("UPDATE bots SET retired=1 WHERE id=?", (b["id"],))
            self.sessions.pop(b["id"], None)
            self.ready.pop(b["id"], None)
            roster.newcomer(self.store, r, new_key)
        if quitters:
            self.save()
            self.load()
        self.invalidate()

    def start_fresh(self, now=None):
        """Brand new ladder: nothing has happened yet. The clock starts now."""
        self.store.set("sim_time", now or time.time())
        self.store.set("season_no", 0)
        self.season_no = 0
