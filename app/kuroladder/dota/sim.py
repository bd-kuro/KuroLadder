"""The living Dota ladder. No Dota runs for any of this: bot games are 5v5 and are decided from each bot's hidden
skill rating, the same way the StarCraft II ladder does it (kuroladder/sim.py and core.strength).

It is a new game: every bot starts unranked at the same MMR. A bot has a hidden skill (how well it plays now)
and a ceiling, and gets better by playing. MMR is only the visible number: it moves on wins and losses alone
and never feeds back into skill. Time is real time: a game lasts as long as a real one, a bot is in one game
at a time, and time the app was closed is worked out from the clock when it opens again.

Not simulated: roles in bot-only games (ten players near the same MMR are split into two even teams)."""

import json
import math
import random
import time

from ..core import clamp, learning_dip, prodigy, week_swing
from ..sim import HOUR_CURVE

START_MMR = 2500.0            # everyone's first MMR; also the level above which skill has to be unlocked by playing
SCALE = 1000.0                # 1000 apart on team averages = about 91%
PLACEMENTS = 5
K_BASE = 30.0
STEP, SLOT = 60, 900
SLOTS_PER_DAY = 86400 // SLOT
MAX_CATCHUP_DAYS = 21
PLACEMENT_RUSH = 8.0          # someone still in placements plays this much more: everyone wants their medal
REGIONS = (("NA", 30, (-8, -5)), ("EU", 34, (0, 3)), ("CN", 23, (8, 8)), ("KR", 13, (9, 9)))     # share of players, time zones
RUSH_DAYS = 3                 # launch days: everyone plays far more than usual
BUSY = 2.0                    # everyone sits down to play this much more often than their habits say (a fuller ladder at any hour)
SKILL_MIN, SKILL_MAX, MMR_MAX = 50.0, 7200.0, 9000.0
UNLOCK_GAMES = 300.0


def expected(a, b):
    return 1.0 / (1.0 + 10 ** ((b - a) / SCALE))


def k_for(games):
    """Calibration: big steps for the first ten games, then settling."""
    return K_BASE * (6.0 if games < 10 else 3.0 if games < 40 else 2.0 if games < 120 else 1.4)


def strength(b, t=None):
    """How well a bot plays right now: its hidden skill rating (same rules as core.strength)."""
    games, s = b["wins"] + b["losses"], b["skill"]
    if s > START_MMR:
        s = START_MMR + (s - START_MMR) * (1.0 - math.exp(-games / (UNLOCK_GAMES / 4.0 if prodigy(b["id"]) else UNLOCK_GAMES)))
    t = time.time() if t is None else t
    return clamp(s - learning_dip(b["id"], games) + week_swing(b["id"], b["tilt"], t), SKILL_MIN, SKILL_MAX)


def region_of_tz(tz):
    return "NA" if tz <= -4 else "EU" if tz <= 4 else "CN" if tz <= 8 else "KR"


def new_traits(rng, pot):
    """What a bot is like, apart from its name: made once."""
    roll, region, zone = rng.uniform(0, 100), "NA", (-8, -5)
    for name, share, tzs in REGIONS:
        if roll < share:
            region, zone = name, tzs
            break
        roll -= share
    return dict(region=region, pot=float(pot), skill=float(clamp(pot - rng.uniform(0, 350), SKILL_MIN, SKILL_MAX)),
                learn=round(rng.uniform(0.002, 0.008), 4), form=0.0, tilt=round(rng.betavariate(2, 5), 2),
                activity=round(clamp(rng.lognormvariate(0.75, 0.7), 0.2, 12.0), 2), tz=rng.randint(*zone), night=round(rng.random(), 2),
                trend=0.0, streak=0, peak=0.0, last=0.0, recent=[])


class Sim:
    """bots: {id: dict(id, name, mmr, role, pool[list], habit, wins, losses, + new_traits keys)}"""

    def __init__(self, db, rng=None):
        self.db = db
        self.rng = rng or random.Random()
        self.bots, self.sessions, self.ready, self.live, self.busy, self.dirty = {}, {}, {}, [], set(), set()
        self._rank = None
        self.load()

    # ------------------------------------------------------------------ data
    def _kv(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def _set_kv(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))

    def load(self):
        self.bots = {}
        for r in self.db.execute("SELECT * FROM bots").fetchall():
            b = dict(r)
            b.update(json.loads(b.pop("sim") or "{}"))
            b["pool"] = json.loads(b["pool"]) if isinstance(b["pool"], str) else b["pool"]
            b.setdefault("region", region_of_tz(b["tz"]))
            self.bots[b["id"]] = b
        st = self._kv("sim_state", {}) or {}
        self.sessions = {int(k): v for k, v in (st.get("sessions") or {}).items() if int(k) in self.bots}
        self.ready = {int(k): v for k, v in (st.get("ready") or {}).items() if int(k) in self.bots}
        self.live = [g for g in (st.get("live") or []) if all(i in self.bots for i in g["r"] + g["d"])]
        self.busy = {i for g in self.live for i in g["r"] + g["d"]}
        self._rank = None

    TRAITS = ("region", "pot", "skill", "learn", "form", "tilt", "activity", "tz", "night", "trend", "streak", "peak", "last", "recent")

    def save(self):
        rows = []
        for bid in self.dirty:
            b = self.bots.get(bid)
            if b:
                rows.append((round(b["mmr"], 1), b["wins"], b["losses"], json.dumps({k: b[k] for k in self.TRAITS}), bid))
        if rows:
            self.db.executemany("UPDATE bots SET mmr=?, wins=?, losses=?, sim=? WHERE id=?", rows)
        self.dirty = set()
        self._set_kv("sim_state", dict(sessions=self.sessions, ready=self.ready, live=self.live))
        self.db.commit()

    # ------------------------------------------------------------------ ranking
    @staticmethod
    def is_ranked(b):
        return b["wins"] + b["losses"] >= PLACEMENTS

    def standings(self):
        if self._rank is None:
            self._rank = sorted((b for b in self.bots.values() if self.is_ranked(b)), key=lambda b: -b["mmr"])
        return self._rank

    def play_skill(self, b, t=None):
        """The level this bot plays at in a real game right now (hidden: never shown)."""
        return clamp(strength(b, t) + b["form"], SKILL_MIN, SKILL_MAX)

    # ------------------------------------------------------------------ one game
    def rate(self, radiant, dire, radiant_won, ts, extra_r=(), extra_d=(), heroes=None, dur=None):
        """Rate a finished 5v5. extra_r / extra_d: MMRs of anyone on a team who is not a bot (you). Returns the
        team averages used (radiant, dire)."""
        ra = sum([b["mmr"] for b in radiant] + list(extra_r)) / max(1, len(radiant) + len(extra_r))
        da = sum([b["mmr"] for b in dire] + list(extra_d)) / max(1, len(dire) + len(extra_d))
        e = expected(ra, da)
        for team, won, exp in ((radiant, radiant_won, e), (dire, not radiant_won, 1.0 - e)):
            for b in team:
                before = b["mmr"]
                b["mmr"] = clamp(before + k_for(b["wins"] + b["losses"]) * ((1.0 if won else 0.0) - exp), 0.0, MMR_MAX)
                b["wins" if won else "losses"] += 1
                b["streak"] = (b["streak"] + 1 if b["streak"] > 0 else 1) if won else (b["streak"] - 1 if b["streak"] < 0 else -1)
                if self.is_ranked(b):
                    b["peak"] = max(b["peak"], b["mmr"])
                b["last"] = ts
                hero = (heroes or {}).get(b["id"]) or self.rng.choice(b["pool"])
                b["recent"] = ([[int(ts), int(won), round(b["mmr"] - before, 1), hero, int(dur or 0)]] + b["recent"])[:10]
                # playing makes you better, a little, toward your ceiling; losses teach slightly more
                gap = b["pot"] - b["skill"]
                if gap > 0:
                    b["skill"] += gap * b["learn"] * (0.9 if won else 1.15)
                if not won and b["streak"] <= -4:          # tilt: a long losing run costs real skill for a while
                    b["skill"] = max(SKILL_MIN, b["skill"] - 10.0 * b["tilt"])
                self.dirty.add(b["id"])
        self._rank = None
        return ra, da

    # ------------------------------------------------------------------ time
    def hour_weight(self, b, ts):
        h = (time.gmtime(ts).tm_hour + b["tz"] + int(b["night"] * 4) - 1) % 24
        return HOUR_CURVE[h] * (1.25 if time.gmtime(ts + b["tz"] * 3600).tm_wday >= 5 else 0.93)

    def start_sessions(self, ts, rush):
        r = self.rng
        for b in self.bots.values():
            if b["id"] in self.sessions:
                continue
            mean_games = 1.5 + b["activity"] * 0.25
            hurry = PLACEMENT_RUSH if b["wins"] + b["losses"] < PLACEMENTS else 1.0
            if r.random() < hurry * BUSY * rush * b["activity"] * self.hour_weight(b, ts) / SLOTS_PER_DAY / mean_games:
                games = 1 + int(r.expovariate(1.0 / mean_games))
                start = ts + r.uniform(0, SLOT)
                self.sessions[b["id"]] = start + games * r.uniform(2400, 3300)
                self.ready[b["id"]] = start

    def finish_games(self, ts):
        done = [g for g in self.live if g["end"] <= ts]
        if not done:
            return 0
        self.live = [g for g in self.live if g["end"] > ts]
        r = self.rng
        for g in sorted(done, key=lambda g: g["end"]):
            rad, dire = [self.bots[i] for i in g["r"]], [self.bots[i] for i in g["d"]]
            sa = sum(self.play_skill(b, g["end"]) for b in rad) / 5.0
            sb = sum(self.play_skill(b, g["end"]) for b in dire) / 5.0
            self.rate(rad, dire, r.random() < expected(sa, sb), g["end"], dur=g["dur"])
            for b in rad + dire:
                self.busy.discard(b["id"])
                self.ready[b["id"]] = g["end"] + r.uniform(40, 300) + (r.uniform(120, 600) if b["streak"] <= -3 else 0)
        return len(done)

    def matchmake(self, ts):
        for bid in [i for i, end in self.sessions.items() if end <= ts and i not in self.busy]:
            del self.sessions[bid]
            self.ready.pop(bid, None)
        queue = [self.bots[i] for i, t in self.ready.items() if t <= ts and i in self.sessions and i not in self.busy]
        if len(queue) < 10:
            return 0
        r = self.rng
        queue.sort(key=lambda b: b["mmr"] + r.gauss(0, 60))
        n, i = 0, 0
        while i + 10 <= len(queue):
            ten = queue[i:i + 10]
            waited = ts - min(self.ready[b["id"]] for b in ten)
            if ten[-1]["mmr"] - ten[0]["mmr"] <= 500 + waited * 1.5:
                rad = [ten[j] for j in (0, 3, 4, 7, 8)]
                dire = [ten[j] for j in (1, 2, 5, 6, 9)]
                if r.random() < 0.5:
                    rad, dire = dire, rad
                dur = int(clamp(r.gauss(38, 9), 17, 80) * 60)
                self.live.append(dict(r=[b["id"] for b in rad], d=[b["id"] for b in dire], start=ts, end=ts + 420 + dur, dur=dur))
                for b in ten:
                    self.busy.add(b["id"])
                    del self.ready[b["id"]]
                n += 1
                i += 10
            else:
                i += 1
        return n

    def new_day(self, ts):
        r = self.rng
        for b in self.bots.values():
            b["form"] = round(0.6 * b["form"] + r.gauss(0, 45), 1)
            b["pot"] = clamp(b["pot"] + b["trend"] + r.gauss(0, 1.5), SKILL_MIN, SKILL_MAX)
            if b["skill"] > b["pot"]:
                b["skill"] -= (b["skill"] - b["pot"]) * 0.05
            if 0 < b["last"] < ts - 3 * 86400 and b["skill"] > 0.85 * b["pot"]:      # rust
                b["skill"] *= 0.996
            if r.random() < 0.015:
                b["trend"] = round(r.choice([0.0, 0.0, 0.0, r.uniform(1.0, 5.0), r.uniform(-4.0, -1.0)]), 2)
            if r.random() < 0.01:
                b["activity"] = round(clamp(b["activity"] * r.choice([0.5, 0.7, 1.4, 2.0]), 0.2, 12.0), 2)
            roll = r.random()
            if roll < 0.0025:                               # something clicks
                b["pot"] = clamp(b["pot"] + r.uniform(300, 1000), SKILL_MIN, SKILL_MAX)
                b["learn"] = max(b["learn"], 0.01)
            elif roll > 0.9982:                             # burnout
                b["pot"] = clamp(b["pot"] - r.uniform(250, 700), SKILL_MIN, SKILL_MAX)
                b["activity"] = round(max(0.3, b["activity"] * 0.6), 2)
            self.dirty.add(b["id"])

    def advance(self, now=None, hold=()):
        """Work out everything between the last tick and now. hold: bot ids in your real game (they do not queue).
        Returns games finished."""
        now = now or time.time()
        last = self._kv("sim_time")
        if last is None:
            return 0
        if now - last > MAX_CATCHUP_DAYS * 86400:
            last = now - MAX_CATCHUP_DAYS * 86400
            self.live, self.busy, self.sessions, self.ready = [], set(), {}, {}
        if now - last < STEP:
            return 0
        opened = self._kv("ladder_start", last)
        games, t = 0, last
        day, slot = int((t + 4 * 3600) // 86400), int(t // SLOT)
        held = set(hold)
        self.busy |= held
        while t + STEP <= now:
            t += STEP
            games += self.finish_games(t)
            s2 = int(t // SLOT)
            if s2 != slot:
                slot = s2
                d2 = int((t + 4 * 3600) // 86400)
                if d2 != day:
                    day = d2
                    self.new_day(t)
                self.start_sessions(t, 2.5 if t - opened < RUSH_DAYS * 86400 else 1.0)
            self.matchmake(t)
        self.busy -= held - {i for g in self.live for i in g["r"] + g["d"]}
        self._set_kv("sim_time", t)
        self.save()
        return games
