"""The ladder itself: your profile, matchmaking, launching games, results, score screens, stats."""

import json
import os
import random
import re
import subprocess
import sys
import threading
import time

from . import events as ev
from . import replay as replay_mod
from . import learn, roster, winutil
from .world import World
from .circuit import Circuit, CIRCUIT_KINDS
from .core import (START_MMR, GM_SIZE, is_gm, lines_from, set_lines, sr_offset, lines as league_lines, REGIONS, region_of_tz, K_BASE, LEAGUE_NAMES, LEAGUES, MAP_NAMES, MAPS, PLACEMENTS, RACE_LETTER, VERSION, Store,
                   app_root, clamp, data_dir, expected, fmt_time, human_delta, k_factor, league_label, league_of, provisional_k,
                   rating_delta, season_bounds, season_name, strength, BOT_MMR_MAX, SOFT_PULL, hard_act, progress_view,
                   RACE_KEYS, career, ensure_races, set_active_race, sync_active, gm_below_masters)
from .sim import Sim

DEFAULT_SETTINGS = dict(fullscreen=True, keep_open=True, mute_bot=True, discord=True, sc2_path="",
                        veto_map="", maps_off="", search_feel=True, browser="auto", discord_webhook="", share_results=True,
                        display_mode="", gamma=0.0, window_size="1920x1080", confine_cursor=True)
DISPLAY_MODES = ("fullscreen", "borderless", "windowed")
WINDOW_SIZES = ("1280x720", "1600x900", "1920x1080", "2560x1440")


def post_webhook(url, text):
    """Post one line to a Discord channel through a webhook the player pasted in Settings.
    Runs in the background and never matters to the game: no internet, no post."""
    if not url or not url.startswith(("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/",
                                      "https://ptb.discord.com/api/webhooks/", "https://canary.discord.com/api/webhooks/")):
        if not (url or "").startswith(os.environ.get("KL_TEST_WEBHOOK", "\0")):
            return

    def send():
        try:
            import urllib.request
            req = urllib.request.Request(url, data=json.dumps({"content": text[:1800], "username": "KuroLadder",
                                                               "allowed_mentions": {"parse": []}}).encode("utf-8"),
                                         headers={"Content-Type": "application/json", "User-Agent": "KuroLadder/1.0"})
            urllib.request.urlopen(req, timeout=8).read()
        except Exception:
            pass

    threading.Thread(target=send, daemon=True).start()


def match_summary(headline, score, me_name=None, opp_name=None, note=""):
    """A short write-up of one game for Discord: the headline, then a score-screen style comparison
    of the two players, the fights, and what kind of opponent it was. Missing numbers are left out."""
    lines = [headline]
    me, opp = (score or {}).get("me") or {}, (score or {}).get("opp") or {}
    a = str(me_name or me.get("name") or "You")[:14]
    b = str(opp_name or opp.get("name") or "Opponent")[:14]

    def at(t, side, key):
        for cp in (score or {}).get("checkpoints") or []:
            if cp.get("t") == t and cp.get(side):
                return cp[side].get(key)
        return None
    fin = (score or {}).get("final") or {}
    rows = [("APM", me.get("apm"), opp.get("apm"), ""),
            ("Workers at 6:00", at(360, "me", "wrk"), at(360, "opp", "wrk"), ""),
            ("Supply at 8:00", at(480, "me", "sup"), at(480, "opp", "sup"), ""),
            ("Most workers", me.get("peak_wrk"), opp.get("peak_wrk"), ""),
            ("Biggest army", me.get("peak_army"), opp.get("peak_army"), ""),
            ("Army lost", (fin.get("me") or {}).get("lost"), (fin.get("opp") or {}).get("lost"), ""),
            ("Average unspent", me.get("avg_unspent"), opp.get("avg_unspent"), ""),
            ("Supply blocked", me.get("supply_block_s"), opp.get("supply_block_s"), "s")]
    rows = [r for r in rows if r[1] is not None or r[2] is not None]
    if rows:
        f = lambda v, unit: "-" if v is None else f"{round(v):,}{unit}"
        w = max(len(r[0]) for r in rows)
        ca = max(len(a), max(len(f(r[1], r[3])) for r in rows))
        cb = max(len(b), max(len(f(r[2], r[3])) for r in rows))
        table = [f"{'':<{w}}  {a:>{ca}}  {b:>{cb}}"] + [f"{r[0]:<{w}}  {f(r[1], r[3]):>{ca}}  {f(r[2], r[3]):>{cb}}" for r in rows]
        lines.append("```\n" + "\n".join(table) + "\n```")
    tail = []
    fights = (score or {}).get("fights") or []
    if fights:
        won = sum(1 for x in fights if x.get("verdict") == "won")
        lost = sum(1 for x in fights if x.get("verdict") == "lost")
        big = max(fights, key=lambda x: (x.get("lost") or 0) + (x.get("killed") or 0))
        tail.append(f"Fights: {won} won, {lost} lost. Biggest at {fmt_time(big.get('t', 0))}: lost {round(big.get('lost') or 0):,}, "
                    f"killed {round(big.get('killed') or 0):,}.")
    info = (score or {}).get("opp_info") or {}
    bits = []
    if info.get("style_name"):
        bits.append(f"{b} is a {info['style_name'].lower()} player" + (f" and opened with a {info['cheese']} cheese" if info.get("cheese") else ""))
    if info.get("ragequit"):
        bits.append("they rage quit")
    if bits:
        text = ", ".join(bits)
        tail.append(text[0].upper() + text[1:] + ".")
    if note:
        tail.append(note)
    if tail:
        lines.append("\n".join(tail))
    return "\n".join(lines)[:1800]


# Your own hidden starting point comes from the league you say you are (bots all start level).
LEAGUE_GUESS = {"bronze": 1500, "silver": 2000, "gold": 2550, "platinum": 3050, "diamond": 3700, "masters": 4700,
                "unsure": 2600}
CHECKPOINTS = [240, 360, 480, 600, 720, 900, 1200]


def ref_bin(mmr):
    """Which real-player table an MMR plays like. These are NA/EU leagues: the bots were tuned on them,
    so they stay put even though KuroLadder's own league lines are Korea's."""
    for top, name in ((2300, "BS"), (2800, "Gold"), (3300, "Plat"), (3900, "LowDia"), (4500, "HiDia"), (5300, "Masters")):
        if mmr < top:
            return name
    return "GM"


REF_LABEL = {"BS": "Bronze-Silver", "Gold": "Gold", "Plat": "Platinum", "LowDia": "low Diamond", "HiDia": "high Diamond",
             "Masters": "Masters", "GM": "Grandmaster"}


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9_\-]", "", s)[:20] or "x"


class Ladder:
    online = False          # True for the shared ladder (online.OnlineLadder)

    def __init__(self, db_path=None, rng=None):
        self.lock = threading.RLock()
        self.store = Store(db_path)
        self.rng = rng or random.Random()
        self.setup_world()
        self.events = ev.Events(self.store, self.sim)
        self.circuit = Circuit(self)
        self.living = World(self)
        self.current = None             # the match being found / played / reviewed
        self.last_tick = 0.0
        self.reference = {}
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference.json"), "r") as f:
                self.reference = json.load(f)
        except Exception:
            pass
        self.recover()
        self.tick(force=True)

    def setup_world(self):
        """The private ladder: simulated on this PC."""
        self.fresh = self.store.one("SELECT COUNT(*) c FROM bots")["c"] == 0
        if self.fresh:
            # Season 0: a thousand unranked accounts and an empty ladder. The clock starts now.
            key = season_bounds(time.time())[0]
            roster.generate(self.store, seed=self.rng.random(), season_key=key)
            self.sim = Sim(self.store, self.rng)
            self.sim.start_fresh()
            self.store.set("season", key)
            self.store.set("ladder_born", time.time())
        else:
            self.sim = Sim(self.store, self.rng)

    def world_counts(self):
        today = time.time() - 86400
        ranked_n = len(self.sim.standings())
        return dict(online=len(self.sim.sessions), in_game=len(self.sim.live) * 2,
                    ranked_count=ranked_n, unranked_count=len(self.sim.bots) - ranked_n,
                    games_today=self.store.one("SELECT COUNT(*) c FROM sim_games WHERE ts>?", (today,))["c"],
                    games_total=self.store.one("SELECT COUNT(*) c FROM sim_games")["c"])

    def online_view(self):
        return dict(on=False)

    def bot_pool(self):
        """Everyone you could be matched against."""
        return list(self.sim.bots.values())

    def roll_race(self, b):
        return b["race"] if b["race"] != "random" else self.rng.choice(["terran", "zerg", "protoss"])

    # ------------------------------------------------------------------ profile / settings
    def player(self):
        p = self.store.get("player")
        if not p:
            p = dict(name="Player", race="terran", mmr=2700.0, ranked=False, placements_left=PLACEMENTS, wins=0, losses=0,
                     s_wins=0, s_losses=0, streak=0, best_streak=0, peak=0.0, season_peak=0.0, onboarded=False,
                     created=time.time(), last_opps=[], trophies={}, races={})
        return ensure_races(p)

    def save_player(self, p):
        self.store.set("player", sync_active(p))

    def start_mmr(self):
        """Where a race's rating starts the first time it is played."""
        return float(START_MMR)

    def set_race(self, p, race):
        """Play as `race` from now on: its own rating comes to the front."""
        if race in RACE_KEYS and race != p.get("race"):
            set_active_race(p, race, self.start_mmr())
        return p

    def settings(self):
        s = dict(DEFAULT_SETTINGS)
        s.update(self.store.get("settings", {}) or {})
        if s.get("display_mode") not in DISPLAY_MODES:          # older saves only had the fullscreen switch
            s["display_mode"] = "fullscreen" if s.get("fullscreen", True) else "windowed"
        try:
            g = float(s.get("gamma") or 0)
        except (TypeError, ValueError):
            g = 0.0
        s["gamma"] = 0.0 if g <= 0 else round(clamp(g, 0.5, 2.8), 2)
        if s.get("window_size") not in WINDOW_SIZES:
            s["window_size"] = "1920x1080"
        return s

    def save_settings(self, patch):
        s = self.settings()
        for k, v in (patch or {}).items():
            if k in DEFAULT_SETTINGS:
                s[k] = type(DEFAULT_SETTINGS[k])(v) if not isinstance(DEFAULT_SETTINGS[k], str) else str(v).strip()
        if "display_mode" in (patch or {}):
            s["fullscreen"] = s["display_mode"] != "windowed"
        self.store.set("settings", s)
        return self.settings()

    def onboard(self, name, league, race, region=None):
        with self.lock:
            p = self.player()
            if region in REGIONS:
                p["region"] = region
            name = re.sub(r"[^\w\- ]", "", str(name or "")).strip()[:16] or "Player"
            p["name"] = name
            race = race if race in RACE_KEYS else "terran"
            if not p.get("onboarded"):
                p["race"] = race
                p["races"] = {}
                p["mmr"] = float(START_MMR)        # everyone starts level; nobody picks a league
                p["start_league"] = "unsure"
                p.pop("legacy_race", None)
                ensure_races(p)
            else:
                self.set_race(p, race)
            p["onboarded"] = True
            self.save_player(p)
            return p

    def update_profile(self, name=None, race=None, region=None):
        with self.lock:
            p = self.player()
            if region in REGIONS:
                p["region"] = region
            if name is not None:
                name = re.sub(r"[^\w\- ]", "", str(name)).strip()[:16]
                if name:
                    p["name"] = name
            self.set_race(p, race)
            self.save_player(p)
            return p

    def player_entries(self, p=None):
        """The player's ladder rows: one for each race they are ranked with (the active race's even when
        it is still in placements, so it can be shown as unranked)."""
        p = sync_active(p or self.player())
        out = [self.player_entry(p)]
        for race, e in p["races"].items():
            if race != p["race"] and e.get("ranked"):
                out.append(self.player_entry(dict(p, race=race, **e)))
        return out

    def races_view(self, p=None):
        """Every race the player has a rating for, in the order Terran, Zerg, Protoss, Random."""
        p = sync_active(p or self.player())
        out = []
        for race in RACE_KEYS:
            e = p["races"].get(race)
            if not e:
                out.append(dict(race=race, played=False, active=race == p["race"], ranked=False))
                continue
            row = dict(race=race, played=bool(e.get("wins", 0) + e.get("losses", 0)), active=race == p["race"],
                       ranked=bool(e.get("ranked")), placements_left=e.get("placements_left", PLACEMENTS),
                       wins=e.get("wins", 0), losses=e.get("losses", 0), s_wins=e.get("s_wins", 0), s_losses=e.get("s_losses", 0),
                       streak=e.get("streak", 0))
            if e.get("ranked"):
                rank = self.sim.rank_of(e["mmr"])
                gm = is_gm(rank)
                row.update(mmr=round(e["mmr"]), peak=round(e.get("peak") or e["mmr"]), rank=rank, league=league_of(e["mmr"], gm)[0],
                           tier=league_of(e["mmr"], gm)[1], league_name=league_label(e["mmr"], gm))
            out.append(row)
        return out

    def player_entry(self, p=None):
        """The player as a ladder row."""
        p = p or self.player()
        return dict(id=0, name=p["name"], clan="", race=p["race"], mmr=p["mmr"], ranked=p.get("ranked", False),
                    s_wins=p["s_wins"], s_losses=p["s_losses"], streak=p["streak"], is_player=True, country="",
                    region=p.get("region") if p.get("region") in REGIONS else "NA")

    def player_view(self):
        p = self.player()
        out = dict(name=p["name"], race=p["race"], onboarded=p.get("onboarded", False), ranked=p.get("ranked", False),
                   region=p.get("region") if p.get("region") in REGIONS else "NA",
                   placements_left=p.get("placements_left", 0), placements_total=PLACEMENTS,
                   wins=p["wins"], losses=p["losses"], s_wins=p["s_wins"], s_losses=p["s_losses"],
                   streak=p["streak"], best_streak=p.get("best_streak", 0), trophies=p.get("trophies", {}),
                   progress=progress_view(p.get("prog")) if self.online else None, avatar_url=self.avatar_url(None, p.get("avatar")),
                   races=self.races_view(p), career=career(p), pro=self.circuit.is_pro(0))
        if p.get("ranked"):
            rank = self.sim.rank_of(p["mmr"])
            cut = self.sim.gm_cut()
            gm = is_gm(rank)
            key, tier = league_of(p["mmr"], gm)
            out.update(mmr=round(p["mmr"]), peak=round(p.get("peak", p["mmr"])), season_peak=round(p.get("season_peak", p["mmr"])),
                       rank=rank, total=len(self.sim.standings()) + 1, league=key, tier=tier, league_name=league_label(p["mmr"], gm),
                       gm=gm, gm_cut=round(cut))
            # progress to the next step up / distance to the step down
            lo, hi = self.band(p["mmr"], gm, cut)
            out.update(band_lo=round(lo), band_hi=round(hi) if hi else None)
        return out

    def avatar_url(self, pid, ver):
        """Where a player's profile picture can be fetched (shared ladder only). None when they have none."""
        return None

    def take_progress(self, rating):
        """Attach what the last rated game earned (XP, level-ups, achievements) to its result block."""
        earned = getattr(self, "_progress", None)
        self._progress = None
        if earned and rating is not None:
            rating["progress"] = earned

    def band(self, mmr, gm, cut):
        """MMR range of the player's current league tier (for the progress bar)."""
        if gm:
            return cut, None
        key, tier = league_of(mmr)
        ln = league_lines()["lines"]
        i = [k for k, _, _, _ in LEAGUES].index(key)
        lo, step = ln[i], (ln[i + 1] - ln[i]) / 3.0
        lo3 = lo + (3 - tier) * step
        return lo3, lo3 + step

    def refresh_lines(self, force=False):
        """Private ladder: work the league lines out again from the standings (hourly; the shared
        ladder sends its own)."""
        now = time.time()
        if self.online or (not force and now - getattr(self, "_lines_at", 0) < 3600):
            return
        self._lines_at = now
        p = self.player()
        rows = self.sim.standings()
        mmrs = sorted([b["mmr"] for b in rows] + ([p["mmr"]] if p.get("ranked") else []), reverse=True)
        d = lines_from(mmrs)
        d["offset"] = round(sum(b["mmr"] - strength(b) for b in rows) / len(rows)) if len(rows) >= 20 else 0
        set_lines(d)

    # ------------------------------------------------------------------ time
    def tick(self, force=False):
        """Advance the simulated ladder to now. Cheap when little time has passed."""
        with self.lock:
            now = time.time()
            if not force and now - self.last_tick < 20:
                return 0
            self.last_tick = now
            n = self.sim.advance(now, on_month=self.on_month)
            self.refresh_lines()
            cur = season_bounds(now)[0]
            if self.store.get("season") != cur:
                self.on_month(self.store.get("season"), cur, now)
            return n

    def on_month(self, old_key, new_key, ts):
        """A new act (calendar month): archive the standings, soft or hard reset, new placements."""
        with self.lock:
            if self.store.get("season") == new_key:
                return
            p = self.player()
            if old_key:
                rows = self.sim.standings()
                top = [dict(name=b["name"], race=b["race"], mmr=round(b["mmr"])) for b in rows[:10]]
                no = int(self.store.get("season_no", 0) or 0)
                summary = dict(key=old_key, number=no, name=season_name(old_key, no), top=top, gm_cut=round(self.sim.gm_cut()),
                               games=p["s_wins"] + p["s_losses"])
                if p.get("ranked"):
                    rank = self.sim.rank_of(p["mmr"])
                    gm = is_gm(rank)
                    summary.update(mmr=round(p["mmr"]), rank=rank, league=league_label(p["mmr"], gm),
                                   league_key=league_of(p["mmr"], gm)[0], wins=p["s_wins"], losses=p["s_losses"],
                                   peak=round(p.get("season_peak", p["mmr"])))
                try:
                    summary["pro"] = self.circuit.view_rows(self.circuit.league_rows(old_key), 8)
                except Exception:
                    summary["pro"] = []
                self.store.run("INSERT OR REPLACE INTO seasons(key, summary) VALUES(?,?)", (old_key, json.dumps(summary)))
            if old_key:
                self.store.set("season_no", int(self.store.get("season_no", 0) or 0) + 1)
            self.sim.season_reset(new_key, ts, churn=bool(old_key))
            sync_active(p)
            pull = 1.0 if hard_act(self.store.get("season_no", 0)) else SOFT_PULL
            for e in p["races"].values():          # every race's rating resets the same way
                if old_key:
                    # new act: a quarter of the way back to the start; new episode: all the way back
                    e["mmr"] = e["mmr"] + (START_MMR - e["mmr"]) * pull
                    e["streak"] = 0
                e["s_wins"] = e["s_losses"] = 0
                e["ranked"] = False
                e["placements_left"] = PLACEMENTS
                e["season_peak"] = e["mmr"]
            for k, v in p["races"][p["race"]].items():
                p[k] = v
            self.save_player(p)
            self.store.set("season", new_key)

    def act_info(self, now=None):
        """The act the pro circuit runs in: its key, when it starts and ends, and its number."""
        key, start, end = season_bounds(now or time.time())
        return dict(key=key, start=start, end=end, no=int(self.store.get("season_no", 0) or 0))

    def season_view(self):
        key, start, end = season_bounds(time.time())
        no = int(self.store.get("season_no", 0) or 0)
        return dict(key=key, number=no, name=season_name(key, no), start=start, end=end,
                    days_left=max(0, int((end - time.time()) // 86400)), born=self.store.get("ladder_born"),
                    next_hard=hard_act(no + 1))

    # ------------------------------------------------------------------ ladder views
    def row(self, b, rank=None):
        ranked = bool(b.get("is_player")) or self.sim.is_ranked(b)
        gm = bool(rank and is_gm(rank))
        key, tier = league_of(b["mmr"], gm) if ranked else ("unranked", 0)
        games = b["s_wins"] + b["s_losses"]
        live = self.sim.in_game(b["id"]) if b["id"] else None
        return dict(id=b["id"], rank=rank if ranked else None, name=b["name"], clan=b.get("clan", ""), country=b.get("country", ""),
                    race=b["race"], mmr=round(b["mmr"]) if ranked else None, league=key, tier=tier, ranked=ranked,
                    placements=min(games, PLACEMENTS), wins=b["s_wins"], losses=b["s_losses"], streak=b["streak"],
                    sub=league_label(b["mmr"]) if ranked and gm_below_masters(b["mmr"], gm) else None,
                    online=(b["id"] in self.sim.sessions) if b["id"] else True, in_game=bool(live),
                    is_player=bool(b.get("is_player")), human=bool(b.get("human")), friend=bool(b.get("friend")),
                    region=self.region_of(b), pro=self.circuit.is_pro(0 if b.get("is_player") else b["id"]))

    @staticmethod
    def region_of(b):
        r = b.get("region")
        if r in REGIONS:
            return r
        return region_of_tz(b["tz"]) if b.get("tz") is not None and not b.get("is_player") else "NA"

    def ladder_view(self, league="", q="", page=0, per=50, around=False, region=""):
        with self.lock:
            p = self.player()
            rows = self.sim.standings(self.player_entries(p))
            ranked = [self.row(b, i + 1) for i, b in enumerate(rows)]
            counts = {}
            for r in ranked:
                counts[r["league"]] = counts.get(r["league"], 0) + 1
            unranked = sorted(self.sim.unranked(), key=lambda b: (-(b["s_wins"] + b["s_losses"]), b["name"].lower()))
            counts["unranked"] = len(unranked) + (0 if p.get("ranked") or not p.get("onboarded") else 1)
            me_unranked = None
            if p.get("onboarded") and not p.get("ranked"):
                me_unranked = self.row(self.player_entry(p))
                me_unranked.update(ranked=False, league="unranked", mmr=None, rank=None,
                                   placements=PLACEMENTS - p.get("placements_left", PLACEMENTS))
            # you and your friends: ranked ones in ladder order (with their real rank), then those still in placements
            circle = [r for r in ranked if r["friend"] or r["is_player"]]
            circle += ([me_unranked] if me_unranked else []) + [r for r in (self.row(b) for b in unranked) if r["friend"]]
            counts["friends"] = sum(1 for r in circle if not r["is_player"])
            if league == "friends":
                view = circle
            elif league == "unranked":
                view = [self.row(b) for b in unranked]
                if p.get("onboarded") and not p.get("ranked"):
                    me = self.row(self.player_entry(p))
                    me.update(ranked=False, league="unranked", mmr=None, rank=None, placements=PLACEMENTS - p.get("placements_left", PLACEMENTS))
                    view.insert(0, me)
            else:
                view = ranked
                if league:
                    view = [r for r in view if r["league"] == league]
            if region in REGIONS:
                view = [r for r in view if r["region"] == region]
            if q:
                ql = q.lower()
                pool = view if league else ranked + [self.row(b) for b in unranked]
                if league == "friends":
                    pool = circle
                view = [r for r in pool if (ql in r["name"].lower() or ql == (r["clan"] or "").lower())
                        and (region not in REGIONS or r["region"] == region)]
            total = len(view)
            if around:
                idx = next((i for i, r in enumerate(view) if r["is_player"]), None)
                if idx is not None:
                    page = idx // per
            start = max(0, page) * per
            return dict(rows=view[start:start + per], total=total, page=page, per=per, counts=counts,
                        online=len(self.sim.sessions), in_game=len(self.sim.live) * 2, size=len(ranked),
                        gm_cut=round(self.sim.gm_cut()), gm_open=any(r["league"] == "grandmaster" for r in ranked[:GM_SIZE]))

    def name_of(self, pid, cache={}):
        if pid == 0:
            return self.player()["name"]
        b = self.sim.bots.get(pid)
        if b:
            return b["name"]
        row = self.store.one("SELECT name FROM bots WHERE id=?", (pid,))
        return row["name"] if row else "(unknown)"

    def profile_view(self, pid, page=0, per=25):
        """One profile page for anybody on the ladder - a bot or you (id 0). Same layout for both."""
        with self.lock:
            pid = int(pid)
            if pid == 0:
                return self.my_profile(page, per)
            b = self.sim.bots.get(pid)
            retired = False
            if not b:
                b = self.store.one("SELECT * FROM bots WHERE id=?", (pid,))
                if not b:
                    return None
                b["x"] = json.loads(b.get("extra") or "{}")
                retired = True
            ranked = self.sim.is_ranked(b) and not retired
            rank = self.sim.rank_of(b["mmr"]) if ranked else None
            out = self.row(b, rank)
            x = b["x"]
            met = self.store.one("SELECT COUNT(*) c FROM matches WHERE opp_id=? AND outcome IN ('win','loss')", (b["id"],))["c"]
            games = b["wins"] + b["losses"]
            out.update(
                peak=round(b["peak"]) if b["peak"] else None, season_peak=round(b["season_peak"]) if ranked else None,
                career_wins=b["wins"], career_losses=b["losses"], vs=x.get("vs", {}),
                maps={MAP_NAMES.get(k, k): v for k, v in (x.get("maps") or {}).items()},
                joined=b.get("joined", ""), retired=retired,
                background=roster.BACKGROUND_BLURB.get(x.get("bg"), ""), arc=x.get("arc"),
                activity=("Plays a lot" if b["activity"] > 9 else "Plays most days" if b["activity"] > 3 else "Plays now and then"),
                fav_map=MAP_NAMES.get(b["fav_map"], b["fav_map"]), met=met,
                league_name=(league_label(b["mmr"], out["league"] == "grandmaster") if ranked else "Unranked"),
                total=len(self.sim.standings()))
            live = self.sim.in_game(b["id"]) if not retired else None
            if live:
                other = live["b"] if live["a"] == b["id"] else live["a"]
                out["live"] = dict(opp=self.name_of(other), opp_id=other, map=MAP_NAMES.get(live["map"], live["map"]),
                                   elapsed=max(0, int(time.time() - live["start"])))
            # the scouting report unlocks once you have played them
            if met:
                out.update(style=b["style"], style_name=roster.STYLE_NAMES[b["style"]], style_blurb=roster.STYLE_BLURB[b["style"]],
                           manner=roster.MANNER_BLURB[b["manner"]],
                           quits=("Leaves early when behind" if b["gg"] in ("early", "ragequit") else
                                  "Makes you finish the game" if b["gg"] == "never" else "Says gg when it's over"))
            total = self.store.one("SELECT COUNT(*) c FROM sim_games WHERE a=? OR b=?", (pid, pid))["c"]
            rows = self.store.q("SELECT * FROM sim_games WHERE a=? OR b=? ORDER BY ts DESC LIMIT ? OFFSET ?",
                                (pid, pid, per, max(0, int(page)) * per))
            hist = []
            for g in rows:
                mine_a = g["a"] == pid
                other = g["b"] if mine_a else g["a"]
                before = g["a_mmr"] if mine_a else g["b_mmr"]
                after = g["a_after"] if mine_a else g["b_after"]
                hist.append(dict(ts=g["ts"], opp=self.name_of(other), opp_id=other,
                                 opp_race=(g["b_race"] if mine_a else g["a_race"]) or "", my_race=(g["a_race"] if mine_a else g["b_race"]) or "",
                                 opp_mmr=round(g["b_mmr"] if mine_a else g["a_mmr"]), won=g["winner"] == pid,
                                 delta=round((after - before), 1) if after is not None and before is not None else None,
                                 map=MAP_NAMES.get(g["map"], g["map"]), dur=g["dur"], note=g["note"] or ""))
            out["history"] = hist
            out["history_total"] = total
            out["page"] = page
            pts = self.store.q("SELECT ts, a, a_after, b_after FROM sim_games WHERE (a=? OR b=?) ORDER BY ts DESC LIMIT 400", (pid, pid))
            graph = [dict(ts=g["ts"], mmr=round(g["a_after"] if g["a"] == pid else g["b_after"])) for g in reversed(pts)
                     if (g["a_after"] if g["a"] == pid else g["b_after"]) is not None]
            # their rating is hidden until placements are done, same as yours
            out["graph"] = graph[PLACEMENTS - 1:] if (ranked and len(graph) >= PLACEMENTS and total <= 400) else (graph if ranked else [])
            h2h = self.store.q("SELECT id, ts, outcome, delta, map, duration, kind FROM matches WHERE opp_id=? ORDER BY ts DESC LIMIT 20", (b["id"],))
            for m in h2h:
                m["map_name"] = MAP_NAMES.get(m["map"], m["map"])
            out["h2h"] = h2h
            out["h2h_wins"] = sum(1 for m in h2h if m["outcome"] == "win")
            out["h2h_losses"] = sum(1 for m in h2h if m["outcome"] == "loss")
            return out

    def my_profile(self, page=0, per=25):
        p = self.player()
        pv = self.player_view()
        out = dict(id=0, is_player=True, name=p["name"], clan="", country="", race=p["race"], ranked=pv.get("ranked", False),
                   region=pv.get("region", "NA"),
                   rank=pv.get("rank"), mmr=pv.get("mmr"), league=pv.get("league", "unranked"), tier=pv.get("tier", 0),
                   league_name=pv.get("league_name", "Unranked"), placements=PLACEMENTS - p.get("placements_left", PLACEMENTS),
                   wins=p["s_wins"], losses=p["s_losses"], streak=p["streak"], online=True, in_game=False,
                   peak=pv.get("peak"), season_peak=pv.get("season_peak"), career_wins=pv["career"]["wins"],
                   career_losses=pv["career"]["losses"],
                   joined=self.store.get("season", ""), retired=False, background="That's you", activity="", met=0,
                   total=len(self.sim.standings()) + 1, trophies=p.get("trophies", {}), trophy_log=p.get("trophy_log", [])[:30],
                   progress=pv.get("progress"), avatar_url=pv.get("avatar_url"), races=pv["races"], pro=pv.get("pro", False))
        rows = self.store.q("SELECT id, ts, kind, opp_id, opp_name, opp_race, opp_mmr, my_race, map, outcome, delta, duration, placement "
                            "FROM matches WHERE outcome IN ('win','loss') ORDER BY ts DESC LIMIT ? OFFSET ?", (per, max(0, int(page)) * per))
        out["history"] = [dict(ts=m["ts"], opp=m["opp_name"], opp_id=m["opp_id"], opp_race=m["opp_race"], my_race=m["my_race"],
                               opp_mmr=round(m["opp_mmr"]) if m["opp_mmr"] else None, won=m["outcome"] == "win",
                               delta=(round(m["delta"], 1) if m["kind"] == "ranked" and not m["placement"] else None),
                               map=MAP_NAMES.get(m["map"], m["map"]), dur=m["duration"], note=("" if m["kind"] == "ranked" else m["kind"]),
                               match_id=m["id"]) for m in rows]
        out["history_total"] = self.store.one("SELECT COUNT(*) c FROM matches WHERE outcome IN ('win','loss')")["c"]
        out["page"] = page
        vs, maps = {}, {}
        for m in self.store.q("SELECT opp_race, map, outcome FROM matches WHERE outcome IN ('win','loss')"):
            vs.setdefault(m["opp_race"][0].upper(), [0, 0])[0 if m["outcome"] == "win" else 1] += 1
            maps.setdefault(MAP_NAMES.get(m["map"], m["map"]), [0, 0])[0 if m["outcome"] == "win" else 1] += 1
        out["vs"], out["maps"] = vs, maps
        out["graph"] = [dict(ts=g["ts"], mmr=g["mmr"]) for g in self.stats()["graph"] if not g["placement"]] if pv.get("ranked") else []
        out["h2h"] = []
        return out

    def feed(self, limit=14):
        """Ladder news: games that just finished at the top of the ladder and around the player."""
        with self.lock:
            p = self.player()
            rows = self.store.q("SELECT * FROM sim_games WHERE a>0 ORDER BY ts DESC LIMIT 300")
            top_ids = {b["id"] for b in self.sim.standings()[:40]}
            out = []
            for g in rows:
                a, b = self.sim.bots.get(g["a"]), self.sim.bots.get(g["b"])
                if not a or not b:
                    continue
                top = a["id"] in top_ids or b["id"] in top_ids
                near = bool(p.get("ranked")) and abs((g["a_mmr"] + g["b_mmr"]) / 2 - p["mmr"]) < 80
                if not top and not near and not (g["note"] and self.rng.random() < 0.1):
                    continue
                w, l = (a, b) if g["winner"] == a["id"] else (b, a)
                out.append(dict(ts=g["ts"], winner=w["name"], winner_id=w["id"], loser=l["name"], loser_id=l["id"],
                                w_race=(g["a_race"] if g["winner"] == g["a"] else g["b_race"]) or w["race"],
                                l_race=(g["b_race"] if g["winner"] == g["a"] else g["a_race"]) or l["race"],
                                map=MAP_NAMES.get(g["map"], g["map"]), dur=g["dur"], note=g["note"] or "", top=top, near=near and not top))
                if len(out) >= limit:
                    break
            return out

    def live_view(self, limit=12):
        """Games being played right now, best first."""
        now = time.time()
        games = []
        for g in self.sim.live:
            a, b = self.sim.bots.get(g["a"]), self.sim.bots.get(g["b"])
            if a and b:
                games.append(dict(a=a["name"], a_id=a["id"], b=b["name"], b_id=b["id"], a_race=g["ra"], b_race=g["rb"],
                                  map=MAP_NAMES.get(g["map"], g["map"]), elapsed=max(0, int(now - g["start"])),
                                  top=max(a["mmr"] if self.sim.is_ranked(a) else 0, b["mmr"] if self.sim.is_ranked(b) else 0)))
        games.sort(key=lambda g: -g["top"])
        return games[:limit]

    def world_tick(self):
        """News, inbox and the rest of the living world (from the background thread, every few minutes)."""
        with self.lock:
            try:
                self.circuit.tick()
            except Exception:
                import traceback
                self.store.set("circuit_error", traceback.format_exc()[-2000:])
            return self.living.tick()

    def world_view(self, pid=None):
        """Extra lines for a profile page: their story, and your record against them."""
        with self.lock:
            b = self.sim.bots.get(int(pid)) if pid else None
            if not b:
                return {}
            return dict(story=self.living.story(b), rivalry=self.living.rivalry(int(pid)))

    def state(self):
        with self.lock:
            self.poll()
            pv = self.player_view()
            return dict(
                version=VERSION, player=pv, season=self.season_view(), lines=league_lines(), settings=self.settings(),
                ladder_size=len(self.sim.bots), shared=self.online_view(), **self.world_counts(),
                current=self.current_view(), event=self.event_brief(), recent=self.matches(limit=6)["rows"],
                sc2=self.sc2_status(), feed=self.feed(), live=self.live_view(),
                news=self.living.news(8), inbox_unread=self.living.inbox()["unread"], recap=self.living.pending_recap(),
                rivals=self.living.rivals(),
            )

    def sc2_status(self):
        path = winutil.find_sc2(self.settings().get("sc2_path", ""))
        v = winutil.read_variables()
        maps = [m for m in MAPS if os.path.isfile(os.path.join(app_root(), "maps", m + ".SC2Map"))]
        try:
            own_gamma = round(float(v.get("gamma") or 0), 2) if v else 0.0
        except (TypeError, ValueError):
            own_gamma = 0.0
        return dict(found=bool(path), path=path, maps=len(maps), gamma=own_gamma,
                    display=(f"{v.get('width', '?')}x{v.get('height', '?')}" + (f" @ {v['refreshrate']}Hz" if v.get("refreshrate") else "")) if v else "",
                    hotkeys=v.get("hotkeyprofile", "") if v else "")

    # ------------------------------------------------------------------ matchmaking
    @staticmethod
    def est(b):
        """Best guess of how strong a bot is for YOUR games. While an account is still provisional
        its MMR says little, so lean on how it actually plays; once it has ~20 games this season its
        MMR is the whole story."""
        if b.get("est_exact") is not None:       # the shared ladder already worked it out for this game
            return float(b["est_exact"])
        w = min(1.0, (b["s_wins"] + b["s_losses"]) / 20.0)
        return w * b["mmr"] + (1 - w) * (strength(b) + sr_offset())

    def pick_opponent(self, p, exclude=()):
        mmr = p["mmr"]
        exclude = set(exclude) | set(p.get("last_opps", [])[-6:])
        est = self.est

        online = [b for b in self.sim.online() if b["id"] not in exclude and b["id"] not in self.sim.busy]
        window = 90
        while window <= 900:
            cands = [b for b in online if abs(est(b) - mmr) <= window]
            if len(cands) >= 3:
                break
            window += 60
        else:
            cands = []
        if len(cands) < 3:
            everyone = sorted((b for b in self.sim.bots.values() if b["id"] not in exclude and b["id"] not in self.sim.busy),
                              key=lambda b: abs(est(b) - mmr))
            cands = everyone[:8]
        weights = [1.0 / (40.0 + abs(est(b) - mmr)) for b in cands]
        return self.rng.choices(cands, weights=weights, k=1)[0]

    def game_level(self, b):
        """MMR the bot actually plays at tonight: hidden skill, daily form, and this game's luck.
        Mostly a little up or down; now and then a proper off game or a hot one."""
        r = self.rng
        roll = r.random()
        luck = r.gauss(0, 80)
        if roll < 0.07:
            luck -= r.uniform(200, 450)       # off game
        elif roll > 0.955:
            luck += r.uniform(120, 260)       # on fire
        streak_pen = -min(-b["streak"], 5) * 14 * b["tilt"] if b["streak"] < 0 else 0
        return int(clamp(strength(b) + b["form"] + luck + streak_pen, 1200, 6500))

    def opp_card(self, b, level=None):
        ranked = self.sim.is_ranked(b)
        rank = self.sim.rank_of(b["mmr"]) if ranked else None
        gm = bool(rank and is_gm(rank))
        met = self.store.q("SELECT outcome FROM matches WHERE opp_id=? AND outcome IN ('win','loss')", (b["id"],))
        card = dict(id=b["id"], name=b["name"], clan=b.get("clan", ""), country=b.get("country", ""), race=b["race"],
                    mmr=round(b["mmr"]) if ranked else None, real_mmr=b["mmr"], rank=rank, ranked=ranked,
                    league=league_of(b["mmr"], gm)[0] if ranked else "unranked", tier=league_of(b["mmr"], gm)[1] if ranked else 0,
                    league_name=league_label(b["mmr"], gm) if ranked else "Unranked",
                    wins=b["s_wins"], losses=b["s_losses"], streak=b["streak"], pro=self.circuit.is_pro(b["id"]),
                    h2h=[sum(1 for m in met if m["outcome"] == "win"), sum(1 for m in met if m["outcome"] == "loss")])
        if met:
            card.update(style_name=roster.STYLE_NAMES[b["style"]], style_blurb=roster.STYLE_BLURB[b["style"]])
        return card

    def find_match(self, mode="ranked", race=None, opts=None):
        """Pick an opponent and a map. mode: ranked | unranked | event."""
        with self.lock:
            self.poll()
            if self.current and self.current["phase"] in ("found", "launching", "playing"):
                raise ValueError("A match is already in progress.")
            self.close_review()
            self.tick()
            p = self.player()
            if not p.get("onboarded"):
                raise ValueError("Set up your profile first.")
            opts = opts or {}
            race = race if race in RACE_KEYS else p["race"]
            if race != p["race"]:
                # the race you queue as is the rating the game counts for: it becomes your active race
                self.set_race(p, race)
                self.save_player(p)
            s = self.settings()
            maps = self.map_pool(s)
            event_id = None
            series = None
            custom = None
            if mode == "event":
                e = self.events.active()
                if not e:
                    raise ValueError("You are not in a tournament.")
                pm = ev.pending_player_match(e["state"])
                if not pm:
                    raise ValueError("No tournament match is waiting for you.")
                r, m = pm
                st = e["state"]
                pi = ev.player_index(st)
                opp_e = st["entrants"][m["b"] if m["a"] == pi else m["a"]]
                b = self.sim.bots.get(opp_e["pid"])
                if not b:
                    raise ValueError("That opponent is no longer on the ladder.")
                event_id = e["id"]
                mine = m["wins"][0 if m["a"] == pi else 1]
                theirs = m["wins"][1 if m["a"] == pi else 0]
                series = dict(event=e["name"], round=st["rounds"][r], bo=st["bo"][r], score=[mine, theirs])
                used = [g.get("map") for g in m["games"]]
                fresh = [x for x in maps if x not in used]
                maps = fresh or maps
            elif mode == "unranked":
                want = int(clamp(float(opts.get("mmr") or p["mmr"]), 1200, 6500))
                everyone = self.bot_pool()
                pool = sorted(everyone, key=lambda x: abs(x["mmr"] - want))[:25]
                if opts.get("race") in ("terran", "zerg", "protoss"):
                    pool = [x for x in sorted(everyone, key=lambda x: abs(x["mmr"] - want)) if x["race"] == opts["race"]][:15] or pool
                if opts.get("style") in roster.STYLE_NAMES:
                    pool2 = [x for x in sorted(everyone, key=lambda x: abs(x["mmr"] - want))
                             if x["style"] == opts["style"] and (not opts.get("race") or x["race"] == opts.get("race"))][:10]
                    pool = pool2 or pool
                if opts.get("bot_id"):
                    b = self.sim.bots.get(int(opts["bot_id"]))
                    if not b:
                        raise ValueError("That player is no longer on the ladder.")
                else:
                    b = self.rng.choice(pool)
                custom = dict(mmr=want) if not opts.get("bot_id") else None
            elif mode == "test":
                # setup check: a 45-second game against anyone, nothing recorded
                b = self.pick_opponent(p)
            else:
                mode = "ranked"
                b = self.pick_opponent(p)
            bot_race = self.roll_race(b)
            if mode == "unranked" and opts.get("map") in MAPS:
                game_map = opts["map"]
            else:
                game_map = self.rng.choice(maps)
            level = self.game_level(b) if not custom else int(clamp(custom["mmr"] + self.rng.gauss(0, 60), 1200, 6500))
            token = f"{int(time.time())}_{self.rng.randrange(10 ** 6):06d}"
            win_p = expected(p["mmr"], self.est(b))
            placement = mode == "ranked" and p.get("placements_left", 0) > 0
            games_now, streak_now, opp_est = p["s_wins"] + p["s_losses"], int(p.get("streak") or 0), self.est(b)
            if b["id"] in self.sim.sessions:
                self.sim.sessions[b["id"]] = max(self.sim.sessions[b["id"]], time.time() + 1800)
            self.current = dict(
                token=token, phase="found", mode=mode, created=time.time(), race=race, map=game_map,
                bot_id=b["id"], bot_race=bot_race, level=level, event_id=event_id, series=series,
                card=self.opp_card(b), placement=placement,
                stakes=(dict(win=round(human_delta(p["mmr"], opp_est, True, games_now, self.sim.season_no, bool(placement), streak_now)),
                             loss=round(human_delta(p["mmr"], opp_est, False, games_now, self.sim.season_no, bool(placement), streak_now)))
                        if mode == "ranked" else None),
                search_s=(round(self.rng.uniform(2.5, 7.0), 1) if s.get("search_feel", True) and mode == "ranked" else 0.5),
                test_note=None,
                status={}, result_id=None, error=None,
            )
            return self.current_view()

    def current_view(self):
        c = self.current
        if not c:
            return None
        out = {k: c.get(k) for k in ("token", "phase", "mode", "race", "map", "card", "placement", "stakes", "search_s",
                                     "series", "result_id", "error", "event_id", "test_note")}
        out["map_name"] = MAP_NAMES.get(c["map"], c["map"])
        out["bot_race"] = c["bot_race"] if c["card"]["race"] != "random" or c["phase"] not in ("found",) else "random"
        st = c.get("status") or {}
        out["status"] = dict(phase=st.get("phase"), message=st.get("message"), game_time=st.get("game_time", 0), diag=st.get("diag"))
        return out

    def map_pool(self, s=None):
        """Maps you can be put on: everything in the maps folder, minus the ones you switched off
        and any that StarCraft II refused to load on this PC."""
        s = s or self.settings()
        off = {m for m in (s.get("maps_off") or "").split(",") if m} | {s.get("veto_map")} | set(self.store.get("bad_maps", []) or [])
        return [m for m in MAPS if m not in off] or list(MAPS)

    def maps_view(self):
        s = self.settings()
        off = {m for m in (s.get("maps_off") or "").split(",") if m} | {s.get("veto_map")}
        bad = set(self.store.get("bad_maps", []) or [])
        return [dict(key=m, name=MAP_NAMES[m], on=m not in off and m not in bad, bad=m in bad) for m in sorted(MAPS, key=lambda m: MAP_NAMES[m])]

    def cancel(self):
        with self.lock:
            if self.current and self.current["phase"] == "found":
                self.current = None
            return self.current_view()

    # ------------------------------------------------------------------ launching
    def match_dir(self, token):
        d = os.path.join(data_dir(), "matches", token)
        os.makedirs(d, exist_ok=True)
        return d

    def launch(self):
        with self.lock:
            c = self.current
            if not c or c["phase"] != "found":
                raise ValueError("No match to start.")
            s = self.settings()
            p = self.player()
            b = self.sim.bots.get(c["bot_id"])
            if not b:
                self.current = None
                raise ValueError("That opponent just left the ladder. Search again.")
            sc2 = winutil.find_sc2(s.get("sc2_path", ""))
            fake = os.environ.get("KL_RUNNER")
            if not sc2 and not fake:
                raise ValueError("StarCraft II was not found on this PC. Set its folder in Settings.")
            map_path = os.path.join(app_root(), "maps", c["map"] + ".SC2Map")
            if not os.path.isfile(map_path) and not fake:
                raise ValueError(f"Map file missing: {c['map']}.SC2Map")
            d = self.match_dir(c["token"])
            replays = os.path.join(data_dir(), "replays")
            os.makedirs(replays, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d_%H-%M")
            me_r = RACE_LETTER.get(c["race"], "R")
            replay_name = f"{stamp}_{safe_name(p['name'])}({me_r})_vs_{safe_name(b['name'])}({RACE_LETTER[c['bot_race']]})_{MAP_NAMES.get(c['map'], c['map'])}.SC2Replay"
            lines = None
            cfg = dict(
                match_id=c["token"], mode="human", map_path=map_path,
                human=dict(name=p["name"], race=c["race"]),
                bot=dict(name=b["name"], race=c["bot_race"], mmr=c["level"],
                         profile=dict(name=b["name"], style=b["style"], manner=b["manner"], talk=b["talk"], panic=b["panic"],
                                      tilt=b["tilt"], gg=b["gg"], lines=lines)),
                fullscreen=s["display_mode"] != "windowed", display_mode=s["display_mode"], gamma=s["gamma"],
                window_size=[int(x) for x in s["window_size"].split("x")],
                gamma_save=os.path.join(data_dir(), "gamma_restore.json"), keep_open=False,      # StarCraft II closes an API game's window by itself, so there is nothing to keep open
                mute_bot=bool(s.get("mute_bot", True)), confine_cursor=bool(s.get("confine_cursor", True)),
                replay_path=os.path.join(replays, replay_name),
                status_path=os.path.join(d, "status.json"), result_path=os.path.join(d, "result.json"),
                close_signal_path=os.path.join(d, "close.signal"), log_dir=os.path.join(data_dir(), "logs"),
                sc2_path=sc2, variables_path=winutil.variables_path(),
                variables_backup=os.path.join(data_dir(), "Variables.backup.txt"),
                bot_window=dict(w=640, h=480, x=0, y=0),
            )
            if c["mode"] == "test":
                cfg.update(time_limit=45, keep_open=False, replay_path=None)
            cfg_path = os.path.join(d, "cfg.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            runner = fake or os.path.join(app_root(), "app", "bot", "match_runner.py")
            try:
                proc = subprocess.Popen([winutil.python_exe(), runner, cfg_path], cwd=os.path.dirname(runner),
                                        creationflags=winutil.no_window_flags(),
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            except Exception as e:
                raise ValueError(f"Could not start the game runner: {e}")
            c.update(phase="launching", proc=proc, dir=d, cfg=cfg, launched=time.time())
            self.store.set("running", dict(token=c["token"], pid=proc.pid, dir=d, snapshot={k: c[k] for k in
                           ("token", "mode", "race", "map", "bot_id", "bot_race", "level", "event_id", "placement", "card", "series")}))
            return self.current_view()

    def poll(self):
        """Look at the runner's status/result files and move the current match along."""
        with self.lock:
            c = self.current
            if not c or c["phase"] in ("found", "done"):
                return
            d = c.get("dir")
            st = self.read_json(os.path.join(d, "status.json")) or {}
            c["status"] = st
            proc = c.get("proc")
            alive = (proc.poll() is None) if proc is not None else winutil.pid_alive(c.get("pid"))
            if c["phase"] == "launching" and st.get("phase") == "in_game":
                c["phase"] = "playing"
            if c.get("result_id") is None and not c.get("processed"):
                res = self.read_json(os.path.join(d, "result.json"))
                if res and res.get("match_id") == c["token"]:
                    try:
                        if c["mode"] == "test":
                            self.note_bad_map(c, res)
                            ok = res.get("outcome") in ("tie", "win", "loss")
                            n = len((res.get("human") or {}).get("samples") or [])
                            dg = (st.get("diag") or [{}])[-1]
                            win = ""
                            if dg.get("window"):
                                win = (f" Your game window was {dg['size'][0]}x{dg['size'][1]}, "
                                       f"{'had focus' if dg.get('focused') else 'did NOT have focus'}"
                                       f"{', covering the screen' if dg.get('covers_screen') else ', not covering the whole screen'}.")
                            gm = st.get("gamma") or {}
                            if gm:
                                win += (f" Gamma {gm.get('gamma')} was applied to the monitor and is put back when the game closes." if gm.get("ok")
                                        else f" Gamma could NOT be applied: {gm.get('why', 'unknown reason')}.")
                            c["test_note"] = (f"Test game ran for {res.get('duration', 0)} seconds and closed cleanly.{win} Nothing was recorded."
                                              if ok and n else f"Test game did not run properly: {res.get('reason', 'unknown')}")
                        else:
                            c["result_id"] = self.process_result(c, res)
                    except Exception as e:
                        c["error"] = f"Could not record the result: {e}"
                    c["processed"] = True
                    c["phase"] = "review" if alive else "done"
                    self.store.set("running", None)
                elif not alive:
                    # runner died without a result
                    if time.time() - c.get("launched", 0) > 3:
                        c["processed"] = True
                        c["phase"] = "done"
                        c["error"] = "The game did not start. Check Settings, then look at data\\logs\\match_runner.log."
                        self.store.set("running", None)
            elif c["phase"] == "review" and not alive:
                c["phase"] = "done"

    def close_review(self):
        """Ask the runner to close the player's leftover StarCraft window (before the next game)."""
        c = self.current
        if c and c.get("dir") and c["phase"] in ("review",):
            try:
                with open(os.path.join(c["dir"], "close.signal"), "w") as f:
                    f.write("close")
            except Exception:
                pass
            proc = c.get("proc")
            t0 = time.time()
            while time.time() - t0 < 12:
                if (proc is not None and proc.poll() is not None) or (proc is None and not winutil.pid_alive(c.get("pid"))):
                    break
                time.sleep(0.25)
            c["phase"] = "done"
        if c and c["phase"] == "done":
            self.current = None

    def dismiss(self):
        with self.lock:
            self.poll()
            c = self.current
            if c and c["phase"] in ("review", "done"):
                if c["phase"] == "done":
                    self.current = None
                else:
                    c["dismissed"] = True
            return self.current_view()

    def close_sc2(self):
        with self.lock:
            self.close_review()
            return self.current_view()

    def recover(self):
        """After a crash or restart: pick up a game that finished while the app was closed, and make
        sure a leftover settings backup gets put back."""
        run = self.store.get("running")
        if run:
            d = run.get("dir", "")
            snap = run.get("snapshot") or {}
            res = self.read_json(os.path.join(d, "result.json"))
            if res and res.get("match_id") == run.get("token") and snap:
                c = dict(snap)
                c.update(phase="done", dir=d, status={}, result_id=None, error=None, proc=None, pid=run.get("pid"))
                try:
                    if c.get("mode") != "test":
                        c["result_id"] = self.process_result(c, res)
                except Exception:
                    pass
                c["processed"] = True
                if winutil.pid_alive(run.get("pid")):
                    c["phase"] = "review"
                self.current = c
                self.store.set("running", None)
            elif winutil.pid_alive(run.get("pid")) and snap:
                c = dict(snap)
                c.update(phase="playing", dir=d, status={}, result_id=None, error=None, proc=None, pid=run.get("pid"),
                         launched=time.time())
                self.current = c
            else:
                self.store.set("running", None)
        backup = os.path.join(data_dir(), "Variables.backup.txt")
        if os.path.isfile(backup) and not (self.current and self.current["phase"] in ("playing", "review", "launching")):
            try:
                sys.path.insert(0, os.path.join(app_root(), "app", "bot"))
                import match_runner
                match_runner.restore_display_settings(winutil.variables_path(), backup)
                os.remove(backup)
            except Exception:
                pass
        if not (self.current and self.current["phase"] in ("playing", "review", "launching")):
            try:                    # a game that died before it could put the monitor's gamma back
                bot_dir = os.path.join(app_root(), "app", "bot")
                if bot_dir not in sys.path:
                    sys.path.insert(0, bot_dir)
                import gamma
                gamma.restore(os.path.join(data_dir(), "gamma_restore.json"))
            except Exception:
                pass

    @staticmethod
    def read_json(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    # ------------------------------------------------------------------ results
    def process_result(self, c, res):
        """Record a finished game: rating, records, tournament progress, score screen."""
        with self.lock:
            p = self.player()
            if c.get("race") in RACE_KEYS and c["race"] != p["race"]:
                self.set_race(p, c["race"])          # the race was changed during the game: it still counts for the race queued
            b = self.sim.bots.get(c["bot_id"])
            outcome = res.get("outcome", "void")
            mode = c["mode"]
            self.note_bad_map(c, res)
            now = time.time()
            score = self.build_score(c, res, p, b)
            my_race = score.get("me", {}).get("race") or c["race"]
            before = p["mmr"]
            delta = 0.0
            placement = 0
            counted = outcome in ("win", "loss")
            if counted:
                won = outcome == "win"
                if mode == "ranked" and b:
                    delta, placement = self.rate_ranked(c, res, p, b, won, my_race, now, before, score)
                    cb = getattr(self, "on_ranked_result", None)      # chat and bot friends hear about it (social_sc2.py)
                    if cb:
                        try:
                            cb(b, won)
                        except Exception:
                            pass
            event_note = None
            if mode == "event" and c.get("event_id") and counted:
                e = self.events.get(c["event_id"])
                if e and e["status"] == "running":
                    st = e["state"]
                    ev.report_player_game(st, outcome == "win", dict(map=c["map"], dur=res.get("duration", 0)))
                    ev.progress(st, self.sim)
                    self.events.save(e["id"], st)
                    if ev.finished(st) or st.get("player_place"):
                        event_note = self.finish_event(e["id"], st, p)
            self.save_player(p)
            # replay: add the result to the file name
            replay = res.get("replay")
            if replay and os.path.isfile(replay) and counted:
                tag = "WIN" if outcome == "win" else "LOSS"
                new = replay[:-len(".SC2Replay")] + f"_{tag}.SC2Replay"
                try:
                    os.replace(replay, new)
                    replay = new
                except Exception:
                    pass
            rank_after = self.sim.rank_of(p["mmr"]) if p.get("ranked") else None
            gm = bool(rank_after and is_gm(rank_after))
            score["rating"] = dict(before=round(before), after=round(p["mmr"]), delta=round(delta, 1), placement=bool(placement),
                                   placements_left=p.get("placements_left", 0), ranked=p.get("ranked", False),
                                   league=league_label(p["mmr"], gm) if p.get("ranked") else None,
                                   league_before=league_label(before) if p.get("ranked") and not placement else None,
                                   rank=rank_after)
            self.take_progress(score["rating"])
            if self.online and self.store.get("pending_result"):
                score["rating"]["pending"] = True          # the shared ladder could not be reached; it is sent again shortly
            score["event"] = event_note
            score["series"] = c.get("series")
            try:
                self.announce(c, p, outcome, delta, score, before, res)
            except Exception:
                pass
            mid = self.store.run(
                "INSERT INTO matches (ts,season,kind,event_id,opp_id,opp_name,opp_race,opp_mmr,opp_style,my_race,map,outcome,reason,"
                "mmr_before,mmr_after,delta,placement,duration,replay,stats,rated_race) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (now, season_bounds(now)[0], mode, c.get("event_id"), c["bot_id"], c["card"]["name"], c["bot_race"],
                 c["card"].get("real_mmr") or c["card"]["mmr"], b["style"] if b else "", my_race, c["map"], outcome, res.get("reason", ""),
                 before, p["mmr"], delta, placement, int(res.get("duration", 0)), replay, json.dumps(score), p["race"]))
            return mid

    def rate_ranked(self, c, res, p, b, won, my_race, now, before, score):
        """Rate a finished ranked game on the private ladder: my MMR and record, and the bot's side
        of the same game. Returns (my MMR change, 1 if it was a placement game)."""
        placement = 1 if p.get("placements_left", 0) > 0 else 0
        delta = human_delta(p["mmr"], self.est(b), won, p["s_wins"] + p["s_losses"], self.sim.season_no, bool(placement),
                            int(p.get("streak") or 0), fresh=not (p.get("peak") or 0) > 0)
        p["mmr"] = max(800.0, p["mmr"] + delta)
        # the bot's side of the same game: rating, record, practice, and its match history
        b_before = b["mmr"]
        b["mmr"] = clamp(b["mmr"] + self.sim.delta(b, before, not won), 600.0, BOT_MMR_MAX)
        b["wins" if not won else "losses"] += 1
        b["s_wins" if not won else "s_losses"] += 1
        b["streak"] = (b["streak"] - 1 if b["streak"] < 0 else -1) if won else (b["streak"] + 1 if b["streak"] > 0 else 1)
        if self.sim.is_ranked(b):
            b["peak"] = max(b["peak"], b["mmr"])
            b["season_peak"] = max(b["season_peak"], b["mmr"])
        b["last_played"] = now
        rec = b["x"].setdefault("vs", {}).setdefault(str(my_race)[0].upper(), [0, 0])
        rec[1 if won else 0] += 1
        mrec = b["x"].setdefault("maps", {}).setdefault(c["map"], [0, 0])
        mrec[1 if won else 0] += 1
        self.sim.practice(b, not won)
        self.sim.dirty.add(b["id"])
        self.sim.pending_games.append((now, 0, b["id"], 0 if won else b["id"], c["map"], int(res.get("duration", 0)),
                                       round(before, 1), round(b_before, 1), round(delta, 1), "", str(my_race), c["bot_race"],
                                       round(p["mmr"], 1), round(b["mmr"], 1)))
        self.sim.invalidate()
        self.sim.save()
        p["wins" if won else "losses"] += 1
        p["s_wins" if won else "s_losses"] += 1
        p["streak"] = (p["streak"] + 1 if p["streak"] > 0 else 1) if won else (p["streak"] - 1 if p["streak"] < 0 else -1)
        p["best_streak"] = max(p.get("best_streak", 0), p["streak"])
        if placement:
            p["placements_left"] = max(0, p["placements_left"] - 1)
            if p["placements_left"] == 0:
                p["ranked"] = True
                p["season_peak"] = p["mmr"]
        if p.get("ranked"):
            p["peak"] = max(p.get("peak", 0), p["mmr"])
            p["season_peak"] = max(p.get("season_peak", 0), p["mmr"])
        p["last_opps"] = (p.get("last_opps", []) + [b["id"]])[-10:]
        return delta, placement

    def note_bad_map(self, c, res):
        """A map this PC's StarCraft II can't load is taken out of the pool instead of failing again."""
        if res.get("outcome") == "void" and "Could not create game" in str(res.get("reason", "")):
            bad = set(self.store.get("bad_maps", []) or [])
            bad.add(c["map"])
            self.store.set("bad_maps", sorted(bad))
            c["error"] = (f"StarCraft II could not load the map {MAP_NAMES.get(c['map'], c['map'])}, so it has been taken out of your "
                          f"map pool. Search again.")

    def announce(self, c, p, outcome, delta, score, before, res):
        """One line for the linked Discord channel, if the player set one up."""
        if outcome not in ("win", "loss") or c["mode"] not in ("ranked", "event"):
            return
        rt = score["rating"]
        verb = "beat" if outcome == "win" else "lost to"
        opp = f"{c['card']['name']} ({c['bot_race'][0].upper()})"
        line = (f"**{p['name']}** ({str(c.get('race') or p.get('race') or '?')[0].upper()}) {verb} **{opp}** on "
                f"{MAP_NAMES.get(c['map'], c['map'])} in {fmt_time(res.get('duration', 0))}")
        if c["mode"] == "event":
            s = c.get("series") or {}
            line += f" · {s.get('event', 'Tournament')}, {s.get('round', '')}"
            if score.get("event"):
                line += f" · finished: **{score['event']['place']}**"
        elif rt.get("placement") and not rt.get("ranked"):
            line += f" · placement {PLACEMENTS - rt['placements_left']}/{PLACEMENTS}"
        elif rt.get("placement"):
            line += f" · placed **{rt['league']}** ({rt['after']} MMR)"
        else:
            line += f" · {'+' if delta >= 0 else ''}{round(delta)} MMR → {rt['after']} ({rt['league']})"
            if rt.get("league_before") and rt["league_before"] != rt["league"]:
                line += f" · {'promoted' if delta > 0 else 'dropped'} from {rt['league_before']}"
            streak = int(p.get("streak") or 0)
            if abs(streak) >= 3:
                line += f" · {'won' if streak > 0 else 'lost'} {abs(streak)} in a row"
        note = ""
        chk = None
        try:
            bid = score.get("learn_build")
            chk = self.learn_check(score, bid) if bid in learn.CONTENT["builds"] else None
        except Exception:
            chk = None
        if chk and chk.get("ok"):
            note = f"Build check ({chk['name']}): {chk['on_time']} of {chk['total']} steps on time."
        self.share(match_summary(line, score, p["name"], c["card"]["name"], note))

    def share(self, text):
        """Post a result to the Discord channel this player linked. The shared ladder also passes it
        on to the channels their friends linked (see OnlineLadder.share)."""
        post_webhook(self.settings().get("discord_webhook", ""), text)

    def finish_event(self, eid, st, p):
        place = st.get("player_place")
        if not place:
            return None
        e = self.events.get(eid)
        kind = {"challengers_open": "challengers"}.get(e["kind"], e["kind"])
        tro = p.setdefault("trophies", {})
        key = f"{kind}:{place}"
        if not st.get("awarded"):
            tro[key] = tro.get(key, 0) + 1
            st["awarded"] = True
            # the shelf on your profile: every trophy with its event and date, newest first
            log = p.setdefault("trophy_log", [])
            log.insert(0, dict(kind=kind, place=place, name=e["name"], ts=time.time(), season=season_bounds(time.time())[0]))
            del log[100:]
            if not ev.finished(st):
                ev.progress(st, self.sim)
            self.events.save(eid, st)
        return dict(name=e["name"], kind=kind, place=place,
                    champion=(st["entrants"][st["champion"]]["name"] if st["champion"] is not None else None))

    # ------------------------------------------------------------------ score screen
    @staticmethod
    def at(samples, t):
        best = None
        for s in samples:
            if s["t"] <= t + 5:
                best = s
            else:
                break
        return best

    @staticmethod
    def line(s):
        if not s:
            return None
        return dict(sup=s.get("sup"), cap=s.get("cap"), wrk=s.get("wrk"), inc=(s.get("inc_m", 0) + s.get("inc_g", 0)),
                    unsp=(s.get("min", 0) + s.get("gas", 0)), army=s.get("army"), built=s.get("built"), lost=s.get("lost"),
                    killed=s.get("killed"))

    def build_score(self, c, res, p, b, me_idx=0):
        dur = int(res.get("duration") or 0)
        human = res.get("human") or {}
        bot = res.get("bot") or {}
        me = dict(name=p["name"], race=c["race"], samples=human.get("samples") or [], apm=human.get("apm"),
                  build=human.get("build") or [], supply_block_s=human.get("supply_block_s"), supply_blocks=human.get("supply_blocks") or [],
                  avg_unspent=human.get("avg_unspent"))
        opp = dict(name=c["card"]["name"], race=c["bot_race"], samples=bot.get("samples") or [], apm=None, build=[],
                   supply_block_s=None, supply_blocks=[], avg_unspent=None)
        if opp["samples"] and dur > 30:
            acts = opp["samples"][-1].get("acts")
            if acts:
                opp["apm"] = round(acts / (dur / 60.0))
            un = [s["min"] + s["gas"] for s in opp["samples"] if s["t"] > 60]
            opp["avg_unspent"] = round(sum(un) / len(un)) if un else None
        source = "live"
        rp = replay_mod.parse(res["replay"]) if res.get("replay") and os.path.isfile(res["replay"]) else None
        if rp and not rp.get("error") and len(rp.get("players", [])) == 2:
            source = "replay"
            a, o = rp["players"][me_idx], rp["players"][1 - me_idx]
            dur = dur or rp["duration"]
            for side, src in ((me, a), (opp, o)):
                if src["samples"]:
                    side["samples"] = src["samples"]
                side["apm"] = src["apm"] or side["apm"]
                side["apm_by_min"] = src.get("apm_by_min")
                side["build"] = src["build"] or side["build"]
                side["supply_block_s"] = src["supply_block_s"] if side["supply_block_s"] is None else side["supply_block_s"]
                side["supply_blocks"] = side["supply_blocks"] or src["supply_blocks"]
                side["avg_unspent"] = src["avg_unspent"] if not side["avg_unspent"] else side["avg_unspent"]
                if src.get("race") in ("Terran", "Zerg", "Protoss"):
                    side["race"] = src["race"].lower()
        checkpoints = []
        for t in CHECKPOINTS:
            if t <= dur - 10:
                m_, o_ = self.line(self.at(me["samples"], t)), self.line(self.at(opp["samples"], t))
                if m_ or o_:
                    checkpoints.append(dict(t=t, me=m_, opp=o_))
        final = dict(t=dur, me=self.line(me["samples"][-1] if me["samples"] else None),
                     opp=self.line(opp["samples"][-1] if opp["samples"] else None))
        # peak army matters more than what is left standing at the end
        for side in (me, opp):
            side["peak_army"] = max((s.get("army", 0) for s in side["samples"]), default=None)
            side["peak_sup"] = max((s.get("sup", 0) for s in side["samples"]), default=None)
            side["peak_wrk"] = max((s.get("wrk", 0) for s in side["samples"]), default=None)
        fights = self.find_fights(me["samples"])
        rb = ref_bin(p["mmr"])
        ref_key = f"{rb}_{str(me['race'])[0].upper()}"
        ref_tab = self.reference.get(ref_key) or self.reference.get(rb) or {}
        ref = dict(label=f"real NA/EU {REF_LABEL[rb]} {me['race'].capitalize()} players" if ref_key in self.reference else f"real NA/EU {REF_LABEL[rb]} players",
                   rows={str(t): ref_tab.get(str(t // 60)) for t in CHECKPOINTS if ref_tab.get(str(t // 60))})
        w6 = self.at(me["samples"], 360)
        s8 = self.at(me["samples"], 480)
        bench = dict(apm=me["apm"], wrk6=w6["wrk"] if w6 and dur >= 350 else None, sup8=s8["sup"] if s8 and dur >= 470 else None,
                     unspent=me["avg_unspent"], block_s=me["supply_block_s"], idle_s=human.get("idle_production_s"),
                     peak_army=me["peak_army"], lost=(me["samples"][-1].get("lost") if me["samples"] else None),
                     killed=(me["samples"][-1].get("killed") if me["samples"] else None))
        extras = {k: human.get(k) for k in ("idle_production_s", "idle_worker_s", "mule_energy_banked_pct",
                                            "chrono_energy_banked_pct", "queen_energy_banked_pct", "inject_uptime_pct")}
        slim = lambda side: {k: side.get(k) for k in ("name", "race", "apm", "apm_by_min", "build", "supply_block_s", "supply_blocks",
                                                      "avg_unspent", "peak_army", "peak_sup", "peak_wrk")}
        graph = dict(me=[[s["t"], s.get("sup"), s.get("wrk"), s.get("army")] for s in me["samples"][::2]],
                     opp=[[s["t"], s.get("sup"), s.get("wrk"), s.get("army")] for s in opp["samples"][::2]])
        marks = dict(wrk={}, sup={})
        for smp in me["samples"]:
            for key, field, top in (("wrk", "wrk", 90), ("sup", "sup", 200)):
                for n in range(1, min(int(smp.get(field) or 0), top) + 1):
                    marks[key].setdefault(str(n), smp["t"])
        mu = learn.matchup(me.get("race"), opp.get("race"))
        return dict(duration=dur, source=source, me=slim(me), opp=slim(opp), checkpoints=checkpoints, final=final,
                    marks=marks, learn_build=self.learn_state()["picks"].get(mu),
                    fights=fights, ref=ref, bench=bench, extras=extras, graph=graph,
                    opp_info=dict(ragequit=bool(bot.get("ragequit")), left=bool(bot.get("left")), cheese=bot.get("cheese"),
                                  level=c.get("level"), style=b["style"] if b else None,
                                  style_name=roster.STYLE_NAMES.get(b["style"]) if b else None),
                    reason=res.get("reason", ""), settings=res.get("settings"))

    @staticmethod
    def find_fights(samples):
        """Fights = stretches where a lot of stuff died. Reports what each side lost."""
        if len(samples) < 3 or "lost_all" not in samples[0]:
            return []
        hot = []
        for a, b_ in zip(samples, samples[1:]):
            dl, dk = b_["lost_all"] - a["lost_all"], b_["killed_all"] - a["killed_all"]
            if dl + dk >= 250:
                hot.append([a["t"], b_["t"], dl, dk])
        fights = []
        for h in hot:
            if fights and h[0] - fights[-1][1] <= 20:
                fights[-1][1] = h[1]
                fights[-1][2] += h[2]
                fights[-1][3] += h[3]
            else:
                fights.append(list(h))
        out = []
        for t0, t1, lost, killed in fights:
            if lost + killed < 600:
                continue
            verdict = "won" if killed > 1.3 * lost + 100 else ("lost" if lost > 1.3 * killed + 100 else "even")
            out.append(dict(t=t0, end=t1, lost=int(lost), killed=int(killed), verdict=verdict))
        return out[:14]

    # ------------------------------------------------------------------ history / stats
    def matches(self, limit=30, offset=0, kind=""):
        where, args = "", []
        if kind:
            where, args = "WHERE kind=?", [kind]
        rows = self.store.q(f"SELECT id, ts, season, kind, opp_id, opp_name, opp_race, opp_mmr, my_race, map, outcome, reason, "
                            f"mmr_before, mmr_after, delta, placement, duration, replay FROM matches {where} ORDER BY ts DESC LIMIT ? OFFSET ?",
                            (*args, int(limit), int(offset)))
        for r in rows:
            r["map_name"] = MAP_NAMES.get(r["map"], r["map"])
            r["has_replay"] = bool(r["replay"]) and os.path.isfile(r["replay"])
            r["replay"] = os.path.basename(r["replay"]) if r["replay"] else None
        total = self.store.one(f"SELECT COUNT(*) c FROM matches {where}", tuple(args))["c"]
        return dict(rows=rows, total=total)

    # ------------------------------------------------------------------ learn tab
    def learn_state(self):
        st = self.store.get("learn", {}) or {}
        st.setdefault("picks", {})
        st.setdefault("best", {})
        return st

    def learn_pick(self, mu, bid):
        if not re.fullmatch(r"[tzp]v[tzp]", str(mu or "")):
            raise ValueError("Pick a matchup.")
        st = self.learn_state()
        if bid:
            b = learn.CONTENT["builds"].get(bid)
            if not b or learn.RACE_LETTER[b["race"]] != mu[0] or mu[2] not in b["vs"]:
                raise ValueError("That build isn't for this matchup.")
            st["picks"][mu] = bid
        else:
            st["picks"].pop(mu, None)
        self.store.set("learn", st)
        return self.learn_view()

    def learn_check(self, score, bid):
        me = score.get("me") or {}
        marks = score.get("marks")
        if not marks:       # games from before 1.3.0 only kept the 20-second graph
            marks = dict(wrk={}, sup={})
            for t, sup, wrk, _a in (score.get("graph") or {}).get("me") or []:
                for key, v in (("wrk", wrk), ("sup", sup)):
                    for n in range(1, int(v or 0) + 1):
                        marks[key].setdefault(str(n), t)
        return learn.check_build(bid, me, marks)

    def learn_view(self):
        p = self.player()
        st = self.learn_state()
        rows = self.store.q("SELECT id, ts, my_race, opp_race, outcome, stats FROM matches WHERE outcome IN ('win','loss') "
                            "ORDER BY ts DESC LIMIT 60")
        history = {}
        for r in rows:
            try:
                sc = json.loads(r["stats"] or "{}")
            except Exception:
                continue
            bid = sc.get("learn_build")
            if not bid or bid not in learn.CONTENT["builds"]:
                continue
            chk = self.learn_check(sc, bid)
            if not chk or not chk.get("ok"):
                continue
            h = history.setdefault(bid, dict(games=0, on_time=0, total=0, best={}, last=[]))
            h["games"] += 1
            h["on_time"] += chk["on_time"]
            h["total"] += chk["total"]
            for bn in chk["benches"]:
                if bn["t"] is not None and (bn["label"] not in h["best"] or bn["t"] < h["best"][bn["label"]]):
                    h["best"][bn["label"]] = bn["t"]
            if len(h["last"]) < 5:
                h["last"].append(dict(id=r["id"], ts=r["ts"], outcome=r["outcome"], on_time=chk["on_time"], total=chk["total"],
                                      benches=[[bn["label"], bn["t"]] for bn in chk["benches"]]))
        race = p.get("race") if p.get("race") in learn.RACE_LETTER else "terran"
        return dict(picks=st["picks"], history=history, race=race, mmr=round(p.get("mmr") or 0),
                    league=league_of(p.get("mmr") or 0)[0],
                    ref={r_: learn.ref_rows(self.reference, r_) for r_ in ("terran", "zerg", "protoss")},
                    mine=learn.my_numbers(self.stats()))

    def match(self, mid):
        r = self.store.one("SELECT * FROM matches WHERE id=?", (int(mid),))
        if not r:
            return None
        r["score"] = json.loads(r.pop("stats") or "{}")
        bid = r["score"].get("learn_build")
        r["build_check"] = self.learn_check(r["score"], bid) if bid in learn.CONTENT["builds"] else None
        r["map_name"] = MAP_NAMES.get(r["map"], r["map"])
        r["has_replay"] = bool(r["replay"]) and os.path.isfile(r["replay"])
        r["replay_file"] = os.path.basename(r["replay"]) if r["replay"] else None
        return r

    def show_replay(self, mid):
        r = self.store.one("SELECT replay FROM matches WHERE id=?", (int(mid),))
        folder = os.path.join(data_dir(), "replays")
        os.makedirs(folder, exist_ok=True)
        return winutil.open_folder(folder, r["replay"] if r and r["replay"] else "")

    def stats(self):
        rows = self.store.q("SELECT id, ts, kind, opp_race, my_race, map, outcome, mmr_after, delta, duration, placement, stats, season, "
                            "rated_race FROM matches WHERE outcome IN ('win','loss') ORDER BY ts ASC")
        p = self.player()
        legacy = p.get("legacy_race") or p["race"]
        for g in rows:
            g["rated_race"] = g.get("rated_race") or legacy        # games from before 1.7.0 counted for the old single rating

        def agg(games):
            n = len(games)
            if not n:
                return dict(games=0)
            wins = sum(1 for g in games if g["outcome"] == "win")
            out = dict(games=n, wins=wins, losses=n - wins, winrate=round(100.0 * wins / n, 1),
                       avg_len=round(sum(g["duration"] for g in games) / n))
            for key in ("apm", "wrk6", "sup8", "unspent", "block_s", "idle_s", "peak_army"):
                vals = [g["bench"].get(key) for g in games if g["bench"].get(key) is not None]
                out[key] = round(sum(vals) / len(vals), 1) if vals else None
            kd = [(g["bench"].get("killed"), g["bench"].get("lost")) for g in games if g["bench"].get("killed") is not None and g["bench"].get("lost")]
            out["trade"] = round(sum(k for k, _ in kd) / max(1, sum(l for _, l in kd)), 2) if kd else None
            return out

        for g in rows:
            try:
                g["bench"] = (json.loads(g.pop("stats") or "{}")).get("bench", {}) or {}
            except Exception:
                g["bench"] = {}

        def split(games, key, values):
            return {v: agg([g for g in games if g[key] == v]) for v in values}

        ranked = [g for g in rows if (g["kind"] == "ranked" or (g["kind"] == "friend" and g["delta"])) and g["rated_race"] == p["race"]]
        # the game that finishes placements is the first point of that season's graph
        seen = {}
        for g in ranked:
            if g["placement"]:
                seen[g["season"]] = seen.get(g["season"], 0) + 1
                if seen[g["season"]] >= PLACEMENTS:
                    g["placement"] = 0
        graph = [dict(ts=g["ts"], mmr=round(g["mmr_after"]), id=g["id"], delta=round(g["delta"], 1), win=g["outcome"] == "win",
                      placement=bool(g["placement"]), season=g["season"]) for g in ranked]
        streak_best_l = cur = 0
        for g in rows:
            cur = cur + 1 if g["outcome"] == "loss" else 0
            streak_best_l = max(streak_best_l, cur)
        key = season_bounds(time.time())[0]
        return dict(
            all=agg(rows), recent=agg(rows[-20:]), season=agg([g for g in rows if g["season"] == key]),
            ranked=agg(ranked), by_race=split(rows, "opp_race", ["terran", "zerg", "protoss"]),
            by_race_recent=split(rows[-30:], "opp_race", ["terran", "zerg", "protoss"]),
            by_map={MAP_NAMES.get(m, m): a for m, a in split(rows, "map", sorted({g["map"] for g in rows})).items()},
            by_kind=split(rows, "kind", ["ranked", "unranked", "event", "friend"]),
            graph=graph, graph_race=p["race"], best_streak=career(p)["best_streak"], worst_streak=streak_best_l,
            peak=round(p.get("peak", 0)) if p.get("ranked") or p.get("peak") else None,
            seasons=[json.loads(r["summary"]) for r in self.store.q("SELECT summary FROM seasons ORDER BY key DESC")],
            trophies=p.get("trophies", {}),
            length_buckets=[
                dict(label="under 6 min", **agg([g for g in rows if g["duration"] < 360])),
                dict(label="6-12 min", **agg([g for g in rows if 360 <= g["duration"] < 720])),
                dict(label="12-20 min", **agg([g for g in rows if 720 <= g["duration"] < 1200])),
                dict(label="20+ min", **agg([g for g in rows if g["duration"] >= 1200])),
            ],
        )

    # ------------------------------------------------------------------ friends
    # Games against real friends are played in normal StarCraft II (Battle.net customs). The app
    # reads the replays StarCraft II saves by itself and rates the ones against people on your list.
    def friends_view(self):
        with self.lock:
            p = self.player()
            rows = self.store.q("SELECT * FROM friends ORDER BY last_ts DESC, name")
            for f in rows:
                f["rating"] = round(f["rating"])
                f["league"] = league_label(f["rating"])
                f["league_key"], f["tier"] = league_of(f["rating"])
            games = self.matches(limit=30, kind="friend")["rows"]
            folder = os.path.join(winutil.sc2_user_dir(), "Accounts")
            mine = round(p["mmr"])
            return dict(friends=rows, games=games, my_rating=mine if p.get("ranked") else None, my_league=league_label(mine),
                        my_league_key=league_of(mine)[0] if p.get("ranked") else "unranked", my_tier=league_of(mine)[1],
                        folder_found=os.path.isdir(folder), scan=self.store.get("friend_scan", {}))

    def add_friend(self, name, league="unsure"):
        with self.lock:
            name = re.sub(r"[^\w\- ]", "", str(name or "")).strip()[:24]
            if not name:
                raise ValueError("Type your friend's StarCraft II name exactly as it shows in game.")
            if self.store.one("SELECT id FROM friends WHERE lower(name)=?", (name.lower(),)):
                raise ValueError(f"{name} is already on your list.")
            p = self.player()
            try:
                rating = float(clamp(float(league), 800, 7500))          # an exact MMR was typed
            except (TypeError, ValueError):
                rating = float(LEAGUE_GUESS.get(league)) if league in LEAGUE_GUESS and league != "unsure" else float(p["mmr"])
            self.store.run("INSERT INTO friends (name, rating, added) VALUES (?,?,?)", (name, rating, time.time()))
            # look through old replays again: games against this friend may already be there
            self.store.run("DELETE FROM seen_replays WHERE used=0")
        return self.scan_friend_replays(force=True)

    def remove_friend(self, fid):
        with self.lock:
            self.store.run("DELETE FROM friends WHERE id=?", (int(fid),))
            return self.friends_view()

    def scan_friend_replays(self, force=False, limit=400):
        """Find new replays against friends and rate them, oldest first. Cheap when nothing is new."""
        with self.lock:
            friends = {f["name"].lower(): f for f in self.store.q("SELECT * FROM friends")}
            now = time.time()
            if not friends or (not force and now - getattr(self, "_last_fscan", 0) < 45):
                return self.friends_view() if force else None
            self._last_fscan = now
            root = os.path.join(winutil.sc2_user_dir(), "Accounts")
            files = []
            try:
                for dp, _dn, fn in os.walk(root):
                    if os.path.basename(dp).lower() != "multiplayer":
                        continue
                    for f in fn:
                        if f.lower().endswith(".sc2replay"):
                            full = os.path.join(dp, f)
                            try:
                                files.append((os.path.getmtime(full), full))
                            except OSError:
                                pass
            except Exception:
                pass
            seen = {r["path"]: r["mtime"] for r in self.store.q("SELECT path, mtime FROM seen_replays")}
            new = sorted((m, f) for m, f in files if seen.get(f) != m)[:limit]
            added = 0
            for mtime, path in new:
                if now - mtime < 6:
                    continue                     # still being written
                used = 0
                try:
                    used = 1 if self.rate_friend_replay(path, mtime, friends) else 0
                except Exception:
                    used = 0
                added += used
                self.store.run("INSERT OR REPLACE INTO seen_replays (path, mtime, used) VALUES (?,?,?)", (path, mtime, used))
            self.store.set("friend_scan", dict(ts=now, replays=len(files), added=added, left=max(0, len([1 for m, f in files if seen.get(f) != m]) - len(new))))
            return self.friends_view()

    def rate_friend_replay(self, path, mtime, friends):
        info = replay_mod.peek(path)
        if not info or len(info["players"]) != 2 or info["duration"] < 60:
            return False
        a, b_ = info["players"]
        if not (a["human"] and b_["human"]) or {a["result"], b_["result"]} != {"win", "loss"}:
            return False
        p = self.player()
        hits = [i for i, pl in enumerate(info["players"]) if pl["name"].lower() in friends]
        if len(hits) != 1:
            return False                         # no friend in it, or two friends (you were watching)
        opp_i = hits[0]
        me_i = 1 - opp_i
        me, opp = info["players"][me_i], info["players"][opp_i]
        f = friends[opp["name"].lower()]
        won = me["result"] == "win"
        # Games played after you added the friend are ranked: they move your ladder MMR like any
        # ladder game, against the MMR this app has for them. Older replays are history only.
        rated = mtime >= f["added"] - 120
        before = float(p["mmr"])
        delta, placement = 0.0, 0
        if rated:
            placement = 1 if p.get("placements_left", 0) > 0 else 0
            delta = human_delta(before, f["rating"], won, p["s_wins"] + p["s_losses"], self.sim.season_no, bool(placement),
                                int(p.get("streak") or 0))
            p["mmr"] = max(800.0, before + delta)
            p["wins" if won else "losses"] += 1
            p["s_wins" if won else "s_losses"] += 1
            p["streak"] = (p["streak"] + 1 if p["streak"] > 0 else 1) if won else (p["streak"] - 1 if p["streak"] < 0 else -1)
            p["best_streak"] = max(p.get("best_streak", 0), p["streak"])
            if placement:
                p["placements_left"] = max(0, p["placements_left"] - 1)
                if p["placements_left"] == 0:
                    p["ranked"] = True
                    p["season_peak"] = p["mmr"]
            if p.get("ranked"):
                p["peak"] = max(p.get("peak", 0), p["mmr"])
                p["season_peak"] = max(p.get("season_peak", 0), p["mmr"])
        norm = lambda r: {"terr": "terran", "zerg": "zerg", "prot": "protoss"}.get(str(r).lower()[:4], str(r).lower())
        c = dict(race=norm(me["race"]), bot_race=norm(opp["race"]), map=info["map"], card=dict(name=opp["name"]), level=None)
        res = dict(duration=info["duration"], replay=path, human={}, bot={}, reason="")
        score = self.build_score(c, res, p, None, me_idx=me_i)
        f_before = f["rating"]
        if rated:
            f["rating"] = max(800.0, f["rating"] + K_BASE * ((0.0 if won else 1.0) - expected(f["rating"], before)))
        rank_after = self.sim.rank_of(p["mmr"]) if p.get("ranked") else None
        gm = bool(rank_after and is_gm(rank_after))
        score["rating"] = dict(before=round(before), after=round(p["mmr"]), delta=round(delta, 1), friend=True, rated=rated,
                               placement=bool(placement), placements_left=p.get("placements_left", 0), ranked=p.get("ranked", False),
                               league=league_label(p["mmr"], gm) if p.get("ranked") else None,
                               league_before=league_label(before) if p.get("ranked") and not placement else None, rank=rank_after,
                               friend_before=round(f_before), friend_after=round(f["rating"]))
        self.store.run(
            "INSERT INTO matches (ts,season,kind,event_id,opp_id,opp_name,opp_race,opp_mmr,opp_style,my_race,map,outcome,reason,"
            "mmr_before,mmr_after,delta,placement,duration,replay,stats) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (mtime, season_bounds(mtime)[0], "friend", None, -f["id"], opp["name"], c["bot_race"], f_before, "", c["race"],
             info["map"], "win" if won else "loss", "" if rated else "before you added them", before, p["mmr"], delta, placement,
             info["duration"], path, json.dumps(score)))
        f["wins" if won else "losses"] += 1          # your record against them
        self.store.run("UPDATE friends SET rating=?, wins=?, losses=?, last_ts=? WHERE id=?",
                       (f["rating"], f["wins"], f["losses"], max(mtime, f.get("last_ts") or 0), f["id"]))
        self.save_player(p)
        if rated and time.time() - mtime < 1800:
            where = (f"{'+' if delta >= 0 else ''}{round(delta)} MMR → {round(p['mmr'])} ({score['rating']['league']})" if p.get("ranked") and not placement
                     else f"placement {PLACEMENTS - p.get('placements_left', 0)}/{PLACEMENTS}")
            self.share(match_summary(f"**{p['name']}** {'beat' if won else 'lost to'} **{opp['name']}** (friend game) on {info['map']} in "
                                     f"{fmt_time(info['duration'])} · {where}", score, p["name"], opp["name"]))
        return True

    def set_friend_mmr(self, fid, mmr):
        with self.lock:
            mmr = float(clamp(float(mmr), 800, 7500))
            self.store.run("UPDATE friends SET rating=? WHERE id=?", (mmr, int(fid)))
            return self.friends_view()

    # ------------------------------------------------------------------ tournaments
    def event_brief(self):
        e = self.events.active()
        if not e:
            return None
        st = e["state"]
        pm = ev.pending_player_match(st)
        out = dict(id=e["id"], name=e["name"], kind=e["kind"], waiting=bool(pm))
        if pm:
            r, m = pm
            pi = ev.player_index(st)
            opp = st["entrants"][m["b"] if m["a"] == pi else m["a"]]
            out.update(round=st["rounds"][r], bo=st["bo"][r], opponent=opp["name"], opp_race=opp["race"], opp_mmr=opp["mmr"],
                       score=[m["wins"][0 if m["a"] == pi else 1], m["wins"][1 if m["a"] == pi else 0]])
        return out

    def event_view(self, eid):
        e = self.events.get(int(eid))
        if not e:
            return None
        st = e["state"]
        return dict(id=e["id"], name=e["name"], kind=e["kind"], status=e["status"], created=e["created"], finished=e["finished"],
                    rounds=st["rounds"], bo=st["bo"], entrants=st["entrants"], bracket=st["bracket"], champion=st["champion"],
                    player=ev.player_index(st), player_place=st.get("player_place"))

    def events_view(self):
        with self.lock:
            self.tick()
            try:
                self.circuit.tick()
            except Exception:
                pass
            p = self.player()
            return dict(active=self.event_brief(), list=self.events.list(40), ranked=bool(p.get("ranked")),
                        circuit=self.circuit.view(), trophies=p.get("trophies", {}))

    def start_event(self, kind):
        """kind: cup (a Kuro Cup around your MMR) or challengers (your weekly Challengers Open)."""
        with self.lock:
            p = self.player()
            if not p.get("onboarded"):
                raise ValueError("Set up your profile first.")
            if kind not in ("cup", "challengers"):
                raise ValueError("Unknown tournament type.")
            self.tick()
            if kind == "challengers":
                self.circuit.tick(force=True)
                e = self.circuit.open_for_player()
            else:
                pe = dict(name=p["name"], race=p["race"], mmr=p["mmr"])
                e = self.events.create_for_player(kind, pe)
            return self.event_view(e["id"])

    def leave_event(self):
        with self.lock:
            e = self.events.active()
            if not e:
                return None
            st = e["state"]
            ev.forfeit_player(st)
            ev.progress(st, self.sim)
            self.events.save(e["id"], st)
            p = self.player()
            self.finish_event(e["id"], st, p)
            self.save_player(p)
            return self.event_view(e["id"])
