"""The shared ladder: one world for you and your friends, kept by a small online service.

With the shared ladder on, the bots, their games and the standings come from the service instead of
being simulated on this PC. Your own games are still played and recorded here (score screens,
replays, stats); the result is sent to the service, which moves your MMR and the bot's.

This has its own save file, separate from your private ladder, so switching back loses nothing."""

import gzip
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request

from . import events as ev
from . import replay as replay_mod
from . import roster
from . import winutil
from .core import (GM_SIZE, merge_players, RACE_KEYS, career, ensure_races, set_active_race, sync_active, is_gm, set_lines, lines as league_lines, START_MMR, MAP_NAMES, MAPS, PLACEMENTS, VERSION, data_dir, fmt_time, league_label, league_of, season_bounds,
                   season_name, REGIONS, hard_act, progress_view)
from .game import Ladder, match_summary, post_webhook
from .sim import Sim

SERVICE = os.environ.get("KL_ONLINE_URL") or "https://kuroladder.bd-enryu.workers.dev"
MODE_FILE = "mode.json"
BOT_COLS = ["id", "name", "clan", "country", "race", "mmr", "s_wins", "s_losses", "streak", "wins", "losses", "peak",
            "season_peak", "style", "manner", "gg", "activity", "fav_map", "joined", "bg", "arc", "talk", "panic", "tilt", "region"]
HUMAN_COLS = ["id", "name", "race", "country", "mmr", "s_wins", "s_losses", "streak", "wins", "losses", "peak",
              "season_peak", "ranked", "last_seen", "placements_left", "region"]
RACE_COLS = ["id", "race", "mmr", "s_wins", "s_losses", "streak", "wins", "losses", "peak", "season_peak", "ranked", "placements_left"]
RATING_FIELDS = ("mmr", "peak", "season_peak", "wins", "losses", "s_wins", "s_losses", "streak", "best_streak", "placements_left")


def take_rating(p, me):
    """Copy the service's ratings into the local player record. Services from 1.7.0 on send one rating
    per race; the active race's goes to the top level. Older services send a single rating."""
    races = me.get("races")
    if isinstance(races, dict) and races:
        ensure_races(p)
        for race, e in races.items():
            if race in RACE_KEYS and isinstance(e, dict):
                p["races"][race] = {k: (bool(e.get(k)) if k == "ranked" else e.get(k, 0)) for k in RATING_FIELDS + ("ranked",)}
        cur = p["races"].get(p["race"])
        if cur:
            p.update(cur)
        return p
    for k in RATING_FIELDS:
        if k in me:
            p[k] = me[k]
    p["ranked"] = bool(me.get("ranked"))
    return p


def online_wanted() -> bool:
    try:
        with open(os.path.join(data_dir(), MODE_FILE), "r", encoding="utf-8") as f:
            return bool(json.load(f).get("online"))
    except Exception:
        return False


def set_online_wanted(on: bool):
    with open(os.path.join(data_dir(), MODE_FILE), "w", encoding="utf-8") as f:
        json.dump(dict(online=bool(on)), f)


class NetError(Exception):
    """The service could not be reached, or said no. .status is the HTTP code (0 = no connection)."""

    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


class Net:
    def __init__(self, token=None):
        self.token = token
        self.ok = False
        self.error = "Not connected yet."
        self.last_ok = 0.0

    def call(self, path, body=None, timeout=12):
        headers = {"User-Agent": "KuroLadder/" + VERSION, "Accept-Encoding": "gzip"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(SERVICE + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            self.ok, self.error, self.last_ok = True, None, time.time()
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                raw = e.read()
                if e.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                msg = json.loads(raw.decode("utf-8")).get("error") or f"HTTP {e.code}"
            except Exception:
                msg = f"The shared ladder answered with an error ({e.code})."
            if e.code >= 500:
                self.ok, self.error = False, msg
            raise NetError(msg, e.code)
        except NetError:
            raise
        except Exception as e:
            self.ok, self.error = False, "Cannot reach the shared ladder. Check your internet connection."
            raise NetError(self.error, 0) from e


class MirrorSim:
    """Stands where the local simulation stands, but only mirrors what the service says.
    Same names as sim.Sim for everything the pages read."""

    effective = Sim.effective
    win_prob = Sim.win_prob
    duration = Sim.duration
    race_for = Sim.race_for

    def play(self, a, b, ts, game_map=None, record=False, rated=False):
        """Decide one tournament game between two bots (never rated: the service owns ratings)."""
        game_map = game_map or self.rng.choice(MAPS)
        ra, rb = self.race_for(a), self.race_for(b)
        p = self.win_prob(a, b, ra, rb, game_map)
        a_won = self.rng.random() < p
        w, l = (a, b) if a_won else (b, a)
        dur, note = self.duration(a, b)
        return w, l, dict(map=game_map, dur=dur, note=note, p=p, races=(ra, rb))

    def __init__(self, rng=None):
        import random
        self.rng = rng or random.Random()
        self.bots = {}              # bots (positive ids) and other humans (negative ids)
        self.sessions = {}          # id -> anything, for everyone who is online
        self.live = []
        self.busy = set()
        self.dirty = set()
        self.pending_games = []
        self.season_no = 0
        self._rank_cache = None
        self.me_id = None           # my own (negative) id: I am shown as the local player instead
        self.extra = []             # other humans' second, third ... ranked race: one more ladder row each

    @staticmethod
    def is_ranked(b):
        if b.get("human"):
            return bool(b.get("ranked"))
        return b["s_wins"] + b["s_losses"] >= PLACEMENTS

    def load_roster(self, data, friends=()):
        friends = set(friends)
        old = self.bots
        bots = {}
        for row in data.get("bots") or []:
            b = dict(zip(BOT_COLS, row))
            prev = old.get(b["id"]) or {}
            b.update(skill=prev.get("skill", b["mmr"]), form=0.0, trend=0.0, tz=0, night=0.0, off_t=0.0, off_z=0.0, off_p=0.0,
                     bad_map="", last_played=0.0, retired=0, x=dict(bg=b.get("bg"), arc=b.get("arc") or None))
            bots[b["id"]] = b
        for row in data.get("humans") or []:
            h = dict(zip(HUMAN_COLS, row))
            if h["id"] == self.me_id:
                continue
            h.update(human=True, ranked=bool(h["ranked"]), clan="", style="standard", manner="neutral", gg="normal", activity=1.0,
                     fav_map="", joined="", skill=h["mmr"], form=0.0, tilt=0.3, talk=0.0, panic=0.3, friend=-h["id"] in friends,
                     x={})
            bots[h["id"]] = h
        # per-race ratings (services from 1.7.0 on): a human has a ladder row for each race they are ranked with
        by_id = {}
        for row in data.get("races") or []:
            r = dict(zip(RACE_COLS, row))
            by_id.setdefault(r["id"], []).append(r)
        extra = []
        for hid, rs in by_id.items():
            h = bots.get(hid)
            ranked = sorted((r for r in rs if r["ranked"]), key=lambda r: -r["mmr"])
            if not h or not h.get("human") or not ranked:
                continue
            for i, r in enumerate(ranked):
                row = h if i == 0 else dict(h)
                row.update(race=r["race"], mmr=r["mmr"], s_wins=r["s_wins"], s_losses=r["s_losses"], streak=r["streak"], ranked=True,
                           skill=r["mmr"])
                if i:
                    extra.append(row)
        self.bots = bots
        self.extra = extra
        self._rank_cache = None

    def load_world(self, world, now=None):
        now = now or time.time()
        self.season_no = int((world.get("season") or {}).get("no") or 0)
        set_lines(world.get("lines"))
        sessions = {}
        live = []
        for g in world.get("live") or []:
            live.append(dict(a=g["a"], b=g["b"], ra=g.get("ra") or "", rb=g.get("rb") or "", map=g.get("map") or "", start=g.get("start") or now))
            sessions[g["a"]] = sessions[g["b"]] = now
        for h in world.get("humans") or []:
            hid = -int(h["id"])
            if hid == self.me_id:
                continue
            sessions[hid] = now
            s = h.get("status") or {}
            if s.get("s") == "playing" and s.get("opp_id"):
                live.append(dict(a=hid, b=int(s["opp_id"]), ra=s.get("race") or h.get("race") or "", rb=s.get("opp_race") or "",
                                 map=s.get("map") or "", start=s.get("since") or now))
        self.sessions = sessions
        self.live = [g for g in live if g["a"] in self.bots and g["b"] in self.bots]
        self.busy = {g["a"] for g in self.live} | {g["b"] for g in self.live}
        self.online_count = int(world.get("online") or 0) + len(world.get("humans") or [])
        self.in_game_count = int(world.get("in_game") or 0)

    def standings(self, player=None):
        if self._rank_cache is None:
            self._rank_cache = sorted([b for b in self.bots.values() if self.is_ranked(b)] + list(self.extra), key=lambda b: -b["mmr"])
        return merge_players(self._rank_cache, player)

    def unranked(self):
        return [b for b in self.bots.values() if not self.is_ranked(b)]

    def invalidate(self):
        self._rank_cache = None

    def gm_cut(self, player=None):
        rows = self.standings(player)
        ln = league_lines()
        n = ln["gm_n"]
        if n >= GM_SIZE and len(rows) >= n:
            return rows[n - 1]["mmr"]
        return float(ln["lines"][5])          # Grandmaster has room: reaching Masters is enough

    def rank_of(self, mmr):
        rows = self.standings(None)
        lo, hi = 0, len(rows)
        while lo < hi:
            mid = (lo + hi) // 2
            if rows[mid]["mmr"] > mmr:
                lo = mid + 1
            else:
                hi = mid
        return lo + 1

    def online(self):
        return [self.bots[i] for i in self.sessions if i in self.bots]

    def in_game(self, bid):
        for g in self.live:
            if g["a"] == bid or g["b"] == bid:
                return g
        return None

    # the local simulation's chores: nothing to do here
    def save(self):
        self.dirty = set()
        self.pending_games = []

    def advance(self, now=None, on_month=None):
        return 0

    def practice(self, b, won):
        return None


class OnlineLadder(Ladder):
    online = True

    # ------------------------------------------------------------------ setup
    def setup_world(self):
        self.sim = MirrorSim(self.rng)
        self.pro_cache = (0.0, None)
        acct = self.store.get("net") or {}
        self.net = Net(acct.get("token"))
        self.sim.me_id = -int(acct["id"]) if acct.get("id") else None
        self.world = {}
        self.net_friends = []
        self.last_ping = 0.0
        self.last_roster = 0.0
        self.sync_lock = threading.Lock()
        self.fresh = False

    def account(self):
        return self.store.get("net") or {}

    def take_me(self, me):
        """The service's copy of my record is the truth for everything rating-related."""
        if not me:
            return
        p = self.player()
        take_rating(p, me)
        self.take_extras(p, me)
        self.save_player(p)
        mine = p.get("region")
        if me.get("region") and mine in REGIONS and me["region"] != mine:
            try:      # picked while on the private ladder: tell the shared ladder
                self.net.call("/me", dict(region=mine))
            except NetError:
                pass

    def onboard(self, name, league, race, region=None):
        with self.lock:
            p = self.player()
            if region in REGIONS:
                p["region"] = region
                self.save_player(p)
            if not self.account().get("token"):
                import re
                name = re.sub(r"[^\w\- ]", "", str(name or "")).strip()[:16]
                race = race if race in ("terran", "zerg", "protoss", "random") else "terran"
                try:
                    r = self.net.call("/register", dict(name=name, race=race, league=league, region=p.get("region") or "NA"))
                except NetError as e:
                    raise ValueError(str(e))
                me = r["me"]
                self.store.set("net", dict(token=r["token"], id=me["id"], code=me["code"], name=me["name"], joined=time.time()))
                self.net.token = r["token"]
                self.sim.me_id = -int(me["id"])
                p.update(name=me["name"], race=race, start_league=league, onboarded=True)
                self.save_player(p)
                self.take_me(me)
                self.sync(force=True)
                return self.player()
            if race in RACE_KEYS and race != p["race"]:
                self.set_race(p, race)
                try:
                    self.net.call("/me", dict(race=race))
                except NetError:
                    pass
            self.save_player(p)
            return p

    def share(self, text):
        """Your own channel, and (unless you turned it off) the channels your friends linked."""
        super().share(text)
        if not self.settings().get("share_results", True):
            return

        def send():
            try:
                self.net.call("/relay", dict(summary=text))
            except Exception:
                pass
        threading.Thread(target=send, daemon=True).start()

    def sync_webhook(self):
        """Tell the shared ladder which Discord channel is yours, so friends' results can be posted
        there. Sent when it changes (and once each time the app starts)."""
        url = self.settings().get("discord_webhook", "") or ""
        if url == getattr(self, "hook_sent", None):
            return
        try:
            self.net.call("/me", dict(webhook=url))
            self.hook_sent = url
        except NetError:
            pass

    def set_race(self, p, race):
        """Play as another race. The service is told too (it shows your race beside your name), in the
        background so finding a game does not wait on it."""
        if race in RACE_KEYS and race != p.get("race"):
            super().set_race(p, race)

            def tell():
                try:
                    self.net.call("/me", dict(race=race))
                    self.last_roster = 0
                except Exception:
                    pass
            threading.Thread(target=tell, daemon=True).start()
        return p

    def update_profile(self, name=None, race=None, region=None):
        """Names are fixed on the shared ladder (everyone can see them); race and region can change."""
        with self.lock:
            p = self.player()
            change = {}
            if race in RACE_KEYS and race != p["race"]:
                self.set_race(p, race)
                change["race"] = race
            if region in REGIONS and region != p.get("region"):
                p["region"] = change["region"] = region
            if change:
                self.save_player(p)
                try:
                    self.net.call("/me", dict(change, race=p["race"]))
                    self.last_roster = 0
                except NetError:
                    pass
            return p

    # ------------------------------------------------------------------ keeping up with the world
    def live_view(self, limit=12):
        """Games being played right now: your friends' games first, then the best of the rest."""
        games = super().live_view(limit)
        now = time.time()
        mine = []
        for f in getattr(self, "net_friends", None) or []:
            st = f.get("status") or {}
            if st.get("s") != "playing" or not f.get("online"):
                continue
            mine.append(dict(a=f["name"], a_id=-int(f["id"]), b=st.get("opp") or "?", b_id=st.get("opp_id") or 0,
                             a_race=st.get("race") or f.get("race") or "random", b_race=st.get("opp_race") or "random",
                             map=MAP_NAMES.get(st.get("map"), st.get("map") or ""), elapsed=max(0, int(now - (st.get("since") or now))),
                             top=0, friend=True))
        return (mine + games)[:max(limit, len(mine))]

    def my_status(self):
        c = self.current
        if c and c["phase"] in ("launching", "playing"):
            return dict(s="playing", opp=c["card"]["name"], opp_id=c["bot_id"], opp_race=c["bot_race"], race=c["race"],
                        map=c["map"], since=c.get("launched") or c.get("created"), mode=c["mode"])
        if c and c["phase"] == "found":
            return dict(s="found", opp=c["card"]["name"])
        return dict(s="idle")

    def sync(self, force=False):
        """Fetch the world (twice a minute) and the full roster (every minute and a half)."""
        if not self.sync_lock.acquire(blocking=False):
            return
        try:
            now = time.time()
            token = self.account().get("token")
            if force or now - self.last_ping > 28:
                self.last_ping = now
                try:
                    if token:
                        r = self.net.call("/ping", dict(status=self.my_status()))
                        world, friends = r.get("world") or {}, r.get("friends") or []
                        with self.lock:
                            self.net_friends = friends
                            if not self.store.get("pending_result"):
                                self.take_me(r.get("me"))
                        self.sync_webhook()
                    else:
                        world = self.net.call("/world") or {}
                    with self.lock:
                        self.world = world or {}
                        if self.sim.bots:
                            self.sim.load_world(self.world)
                except NetError as e:
                    if e.status == 401 and token:
                        self.net.error = "This PC's shared ladder account was not recognised."
            if force or now - self.last_roster > 90 or not self.sim.bots:
                self.last_roster = now
                try:
                    data = self.net.call("/roster", timeout=25)
                    with self.lock:
                        self.sim.load_roster(data, friends={f["id"] for f in self.net_friends})
                        self.sim.load_world(self.world or {})
                except NetError:
                    pass
            self.retry_pending()
        finally:
            self.sync_lock.release()

    def tick(self, force=False):
        """Network work never happens on a page request: the background thread does it, and a
        forced tick (start-up) hands it to a thread of its own."""
        if force:
            threading.Thread(target=self.sync, kwargs=dict(force=True), daemon=True).start()
        elif threading.current_thread().name == "kl-bg":
            self.sync()
        return 0

    def on_month(self, old_key, new_key, ts):
        return None

    def season_view(self):
        s = (self.world or {}).get("season") or {}
        key = s.get("key") or time.strftime("%Y-%m", time.gmtime())
        end = s.get("ends") or time.time()
        return dict(key=key, number=int(s.get("no") or 0), name=season_name(key, int(s.get("no") or 0)), start=None, end=end,
                    days_left=max(0, int((end - time.time()) // 86400)), born=None,
                    next_hard=hard_act(int(s.get("no") or 0) + 1))

    def world_counts(self):
        ranked_n = len(self.sim.standings())
        n_bots = sum(1 for b in self.sim.bots.values())
        return dict(online=getattr(self.sim, "online_count", 0), in_game=getattr(self.sim, "in_game_count", 0),
                    ranked_count=ranked_n, unranked_count=n_bots - ranked_n,
                    games_today=int((self.world or {}).get("games_day") or 0), games_total=None)

    def online_view(self):
        a = self.account()
        age = time.time() - self.net.last_ok if self.net.last_ok else None
        return dict(on=True, ok=bool(self.net.ok and self.sim.bots), error=self.net.error, code=a.get("code"), name=a.get("name"),
                    registered=bool(a.get("token")), humans=sum(1 for b in self.sim.bots.values() if b.get("human")) + (1 if a.get("token") else 0),
                    age=round(age) if age is not None else None, pending=bool(self.store.get("pending_result")))

    # ------------------------------------------------------------------ pages
    def feed(self, limit=14):
        out = []
        with self.lock:
            for g in (self.world or {}).get("feed") or []:
                a_won = g["winner"] == g["a"]
                w_id, l_id = (g["a"], g["b"]) if a_won else (g["b"], g["a"])
                me = self.sim.me_id
                out.append(dict(ts=g["ts"], winner=g["a_name"] if a_won else g["b_name"], winner_id=0 if w_id == me else w_id,
                                loser=g["b_name"] if a_won else g["a_name"], loser_id=0 if l_id == me else l_id,
                                w_race=(g["a_race"] if a_won else g["b_race"]) or "", l_race=(g["b_race"] if a_won else g["a_race"]) or "",
                                map=MAP_NAMES.get(g["map"], g["map"]), dur=g["dur"], note=g.get("note") or "",
                                top=g["a"] < 0 or g["b"] < 0, near=False))
        return out[:limit]

    def profile_view(self, pid, page=0, per=25):
        pid = int(pid)
        if pid == 0 or pid == self.sim.me_id:
            with self.lock:
                out = self.my_profile(page, per)
                out["code"] = self.account().get("code")
                return out
        try:
            data = self.net.call(f"/profile?id={pid}")
        except NetError as e:
            if e.status == 404:
                return None
            raise ValueError(str(e))
        who, games = data["who"], data["games"]
        with self.lock:
            b = self.sim.bots.get(pid)
            human = bool(data.get("human"))
            retired = (not human) and int(who.get("state") or 0) != 0
            base = b or dict(id=pid, name=who["name"], clan=who.get("clan", ""), country=who.get("country", ""), race=who["race"],
                             mmr=who.get("mmr") or 0, s_wins=who["s_wins"], s_losses=who["s_losses"], streak=who["streak"],
                             human=human, ranked=bool(who.get("ranked")), region=who.get("region"))
            ranked = self.sim.is_ranked(base) and not retired
            rank = self.sim.rank_of(base["mmr"]) if ranked else None
            out = self.row(base, rank)
            met = self.store.one("SELECT COUNT(*) c FROM matches WHERE opp_id=? AND outcome IN ('win','loss')", (pid,))["c"]
            rec = who.get("rec") or {}
            out.update(
                peak=round(who["peak"]) if who.get("peak") else None, season_peak=round(who["season_peak"]) if ranked and who.get("season_peak") else None,
                career_wins=who["wins"], career_losses=who["losses"], vs=rec.get("vs", {}),
                maps={MAP_NAMES.get(k, k): v for k, v in (rec.get("maps") or {}).items()},
                joined=who.get("joined", ""), retired=retired,
                background=("A real player" + (" and your friend" if base.get("friend") else "")) if human else roster.BACKGROUND_BLURB.get(who.get("bg"), ""),
                arc=who.get("arc") or None,
                activity="" if human or not b else ("Trying to go pro: plays for hours every day" if b["activity"] >= 25 else "Takes it seriously: plays a lot" if b["activity"] >= 8
                                                         else "Plays most days" if b["activity"] >= 4 else "Plays now and then"),
                fav_map="" if human or not b else MAP_NAMES.get(b["fav_map"], b["fav_map"]), met=met,
                league_name=(league_label(base["mmr"], out["league"] == "grandmaster") if ranked else "Unranked"),
                total=len(self.sim.standings()) + 1, human=human, trophies=(rec.get("trophies") or {}) if human else {},
                progress=progress_view(rec.get("prog")) if human else None,
                avatar_url=self.avatar_url(pid, who.get("avatar")) if human else None)
            if human:
                # another player's tier is their own app's: the server keeps it for the act
                key = ((self.world or {}).get("season") or {}).get("key")
                out["pro"] = ((((rec.get("prog") or {}).get("pro") or {}).get(key) or {}).get("tier") == "t1")
            if human and isinstance(who.get("races"), dict):
                rows = []
                for race in RACE_KEYS:
                    e = who["races"].get(race)
                    if not e or not (e.get("wins", 0) + e.get("losses", 0) or e.get("ranked")):
                        continue
                    row = dict(race=race, played=True, active=race == who.get("race"), ranked=bool(e.get("ranked")),
                               placements_left=e.get("placements_left", PLACEMENTS), wins=e.get("wins", 0), losses=e.get("losses", 0),
                               s_wins=e.get("s_wins", 0), s_losses=e.get("s_losses", 0), streak=e.get("streak", 0))
                    if e.get("ranked"):
                        rk = self.sim.rank_of(e["mmr"])
                        g = is_gm(rk)
                        row.update(mmr=round(e["mmr"]), peak=round(e.get("peak") or e["mmr"]), rank=rk, league=league_of(e["mmr"], g)[0],
                                   tier=league_of(e["mmr"], g)[1], league_name=league_label(e["mmr"], g))
                    rows.append(row)
                out["races"] = rows
            if human:
                st = who.get("status") or {}
                if st.get("s") == "playing" and time.time() - (who.get("last_seen") or 0) < 200:
                    out["live"] = dict(opp=st.get("opp", "?"), opp_id=st.get("opp_id"), map=MAP_NAMES.get(st.get("map"), st.get("map") or ""),
                                       elapsed=max(0, int(time.time() - (st.get("since") or time.time()))))
            else:
                live = self.sim.in_game(pid)
                if live:
                    other = live["b"] if live["a"] == pid else live["a"]
                    out["live"] = dict(opp=self.name_of(other), opp_id=other, map=MAP_NAMES.get(live["map"], live["map"]),
                                       elapsed=max(0, int(time.time() - live["start"])))
            if met and not human:
                out.update(style=who["style"], style_name=roster.STYLE_NAMES[who["style"]], style_blurb=roster.STYLE_BLURB[who["style"]],
                           manner=roster.MANNER_BLURB[who["manner"]],
                           quits=("Leaves early when behind" if who["gg"] in ("early", "ragequit") else
                                  "Makes you finish the game" if who["gg"] == "never" else "Says gg when it's over"))
            me = self.sim.me_id
            hist, graph = [], []
            for g in games:
                mine_a = g["a"] == pid
                other = g["b"] if mine_a else g["a"]
                before = g["a_mmr"] if mine_a else g["b_mmr"]
                after = g["a_after"] if mine_a else g["b_after"]
                hist.append(dict(ts=g["ts"], opp=g["b_name"] if mine_a else g["a_name"], opp_id=0 if other == me else other,
                                 opp_race=(g["b_race"] if mine_a else g["a_race"]) or "", my_race=(g["a_race"] if mine_a else g["b_race"]) or "",
                                 opp_mmr=round(g["b_mmr"] if mine_a else g["a_mmr"]), won=g["winner"] == pid,
                                 delta=round(after - before, 1) if after is not None and before is not None else None,
                                 map=MAP_NAMES.get(g["map"], g["map"]), dur=g["dur"], note=g.get("note") or ""))
                if after is not None:
                    graph.append(dict(ts=g["ts"], mmr=round(after)))
            start = max(0, int(page)) * per
            out["history"] = hist[start:start + per]
            out["history_total"] = len(hist)
            out["page"] = page
            graph.reverse()
            out["graph"] = graph if ranked else []
            h2h = self.store.q("SELECT id, ts, outcome, delta, map, duration, kind FROM matches WHERE opp_id=? ORDER BY ts DESC LIMIT 20", (pid,))
            for m in h2h:
                m["map_name"] = MAP_NAMES.get(m["map"], m["map"])
            out["h2h"] = h2h
            out["h2h_wins"] = sum(1 for m in h2h if m["outcome"] == "win")
            out["h2h_losses"] = sum(1 for m in h2h if m["outcome"] == "loss")
            return out

    # ------------------------------------------------------------------ playing
    def pick_opponent(self, p, exclude=()):
        """Ask the service for an opponent. It holds that bot for us so nobody else gets it."""
        if getattr(self, "_test_pick", False):
            # a setup check must not take a bot away from the ladder: anyone from the mirror will do
            pool = self.bot_pool()
            if not pool:
                raise ValueError("The shared ladder has not loaded yet. Try again in a moment.")
            return self.rng.choice(pool)
        if not self.account().get("token"):
            raise ValueError("Set up your shared ladder profile first.")
        try:
            r = self.net.call("/queue", dict(mode="ranked", exclude=list(exclude), race=p.get("race")))
        except NetError as e:
            raise ValueError(str(e))
        bot = r["bot"]
        b = self.sim.bots.get(bot["id"]) or dict(zip(BOT_COLS, [bot.get(c) for c in BOT_COLS]))
        for k in ("mmr", "s_wins", "s_losses", "streak", "wins", "losses", "style", "manner", "gg", "talk", "panic", "tilt", "race", "name",
                  "clan", "country"):
            if bot.get(k) is not None:
                b[k] = bot[k]
        b.setdefault("x", {})
        b["skill"] = float(bot.get("est") or b["mmr"])       # what est() leans on while the bot is still provisional
        b["est_exact"] = float(bot["est"]) if bot.get("est") is not None else None
        b.setdefault("form", 0.0)
        self.sim.bots[b["id"]] = b
        self.queued = dict(bot_id=b["id"], level=int(r["level"]), bot_race=r["bot_race"])
        return b

    def bot_pool(self):
        return [b for b in self.sim.bots.values() if not b.get("human")]

    def game_level(self, b):
        q = getattr(self, "queued", None)
        if q and q["bot_id"] == b["id"]:
            return q["level"]
        return super().game_level(b)

    def roll_race(self, b):
        q = getattr(self, "queued", None)
        if q and q["bot_id"] == b["id"]:
            return q["bot_race"]
        return super().roll_race(b)

    def find_match(self, mode="ranked", race=None, opts=None):
        if opts and opts.get("bot_id") and int(opts["bot_id"]) < 0:
            raise ValueError("That is a real player. Ranked games against friends are coming to the shared ladder.")
        self.queued = None
        self._test_pick = mode == "test"
        try:
            out = super().find_match(mode, race, opts)
        finally:
            self._test_pick = False
        self.last_ping = 0
        return out

    def cancel(self):
        with self.lock:
            was = self.current and self.current["phase"] == "found" and self.current["mode"] == "ranked"
        out = super().cancel()
        if was:
            try:
                self.net.call("/cancel", {})
            except NetError:
                pass
        return out

    def rate_ranked(self, c, res, p, b, won, my_race, now, before, score):
        """Send the result to the service; it moves my MMR and the bot's. If it cannot be reached
        the result is kept and sent again for the next hour and a half (the bot stays reserved)."""
        placement = 1 if p.get("placements_left", 0) > 0 else 0
        body = dict(outcome="win" if won else "loss", duration=int(res.get("duration", 0)), map=c["map"], my_race=my_race, race=p["race"],
                    note="rage quit" if (res.get("bot") or {}).get("ragequit") else "",
                    stats=dict(apm=(score.get("me") or {}).get("apm"), opp_apm=(score.get("opp") or {}).get("apm")))
        try:
            r = self.send_result(body)
        except NetError as e:
            self.store.set("pending_result", dict(body=body, since=now, token=c["token"], error=str(e)))
            return 0.0, placement
        if not r.get("counted"):
            return 0.0, 0
        self.apply_result(p, r)
        return float(r["delta"]), (1 if r.get("placement") else 0)

    def send_result(self, body):
        last = None
        for wait in (0, 2):
            if wait:
                time.sleep(wait)
            try:
                return self.net.call("/result", body, timeout=8)
            except NetError as e:
                last = e
                if e.status and e.status < 500:
                    raise
        raise last

    def apply_result(self, p, r):
        me = r.get("me") or {}
        if r.get("race") in RACE_KEYS and r["race"] != p["race"] and isinstance(me.get("races"), dict):
            self.set_race(p, r["race"])         # a friend game rated for another race: show that race's result
        take_rating(p, me)
        self.take_extras(p, me)
        self._progress = r.get("progress")
        self.last_roster = 0            # the standings changed: fetch them again soon

    @staticmethod
    def take_extras(p, me):
        """Progress (XP, achievements, title) and the profile picture's version live on the service."""
        rec = me.get("rec")
        if isinstance(rec, dict) and "prog" in rec:
            p["prog"] = rec["prog"]
        if "avatar" in me:
            p["avatar"] = int(me.get("avatar") or 0)

    def avatar_url(self, pid, ver):
        if not ver:
            return None
        if pid is None:
            pid = -int(self.account().get("id") or 0)
        return f"{SERVICE}/avatar?id={int(pid)}&v={int(ver)}" if pid else None

    def catalog(self):
        """The achievement list (names, descriptions, titles). Fetched once a day and kept."""
        have = self.store.get("catalog") or {}
        if have.get("data") and time.time() - have.get("at", 0) < 86400:
            return have["data"]
        try:
            data = self.net.call("/catalog")
        except NetError:
            return have.get("data") or dict(achievements=[])
        self.store.set("catalog", dict(at=time.time(), data=data))
        return data

    def set_title(self, ach_id):
        try:
            r = self.net.call("/me", dict(title=str(ach_id or "")))
        except NetError as e:
            raise ValueError(str(e))
        with self.lock:
            self.take_me(r.get("me"))
        return self.player_view()

    def set_avatar(self, mime=None, data=None, clear=False):
        try:
            r = self.net.call("/avatar", dict(clear=True) if clear else dict(mime=str(mime or ""), data=str(data or "")), timeout=30)
        except NetError as e:
            raise ValueError(str(e))
        with self.lock:
            self.take_me(r.get("me"))
        return self.player_view()

    def retry_pending(self):
        pend = self.store.get("pending_result")
        if not pend:
            return
        if time.time() - pend["since"] > 5400:
            self.store.set("pending_result", None)
            return
        try:
            r = self.net.call("/result", pend["body"], timeout=15)
        except NetError as e:
            if e.status == 409:                     # the service no longer has that game
                self.store.set("pending_result", None)
            return
        with self.lock:
            self.store.set("pending_result", None)
            if r.get("counted"):
                p = self.player()
                self.apply_result(p, r)
                self.save_player(p)
                row = self.store.one("SELECT id, stats FROM matches ORDER BY id DESC LIMIT 1")
                if row:
                    try:
                        st = json.loads(row["stats"] or "{}")
                        st.setdefault("rating", {}).update(before=round(r["before"]), after=round(r["after"]), delta=round(r["delta"], 1),
                                                           pending=False)
                        self.store.run("UPDATE matches SET mmr_before=?, mmr_after=?, delta=?, stats=? WHERE id=?",
                                       (r["before"], r["after"], r["delta"], json.dumps(st), row["id"]))
                    except Exception:
                        pass

    # ------------------------------------------------------------------ friends on the shared ladder
    def net_friends_view(self):
        with self.lock:
            out = []
            for f in self.net_friends:
                b = self.sim.bots.get(-int(f["id"]))
                ranked = bool(f.get("ranked"))
                mmr = f.get("mmr")
                rank = self.sim.rank_of(mmr) if ranked and mmr else None
                gm = bool(rank and is_gm(rank))
                st = f.get("status") or {}
                out.append(dict(id=-int(f["id"]), name=f["name"], race=f["race"], code=f["code"], ranked=ranked, mmr=mmr, rank=rank,
                                league=league_of(mmr, gm)[0] if ranked else "unranked", tier=league_of(mmr, gm)[1] if ranked else 0,
                                league_name=league_label(mmr, gm) if ranked else "Unranked",
                                wins=f["s_wins"], losses=f["s_losses"], streak=f["streak"], online=bool(f.get("online")),
                                state=st.get("s") if f.get("online") else "offline", opp=st.get("opp"), opp_id=st.get("opp_id"),
                                map=MAP_NAMES.get(st.get("map"), st.get("map") or ""), since=st.get("since"), known=bool(b)))
            out.sort(key=lambda f: (not f["online"], -(f["mmr"] or 0), f["name"].lower()))
            return dict(code=self.account().get("code"), friends=out, registered=bool(self.account().get("token")))

    def net_friend(self, code, remove=False):
        try:
            r = self.net.call("/friend", dict(code=str(code or "").strip(), remove=bool(remove)))
        except NetError as e:
            raise ValueError(str(e))
        self.last_ping = 0
        self.last_roster = 0
        self.sync(force=True)
        return r

    # ------------------------------------------------------------------ ranked games against friends
    def my_toons(self):
        """Account handles StarCraft II uses for this PC's replay folders (e.g. 1-S2-1-1234567)."""
        out = set()
        root = os.path.join(winutil.sc2_user_dir(), "Accounts")
        try:
            for acct in os.listdir(root):
                sub = os.path.join(root, acct)
                if os.path.isdir(sub):
                    out.update(d for d in os.listdir(sub) if "-S2-" in d)
        except Exception:
            pass
        return out

    def scan_friend_replays(self, force=False, limit=60):
        """A custom game against a friend counts for both of you. Each app finds the replay in its
        own StarCraft II folder and reports it; the service rates it once both reports are in."""
        acct = self.account()
        if not acct.get("token"):
            return self.friends_view() if force else None
        now = time.time()
        if not force and now - getattr(self, "_last_fscan", 0) < 45:
            return None
        self._last_fscan = now
        since = max(float(acct.get("joined") or self.player().get("created") or 0), now - 48 * 3600)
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
                            m = os.path.getmtime(full)
                            if m >= since:
                                files.append((m, full))
                        except OSError:
                            pass
        except Exception:
            pass
        seen = {r["path"]: r["mtime"] for r in self.store.q("SELECT path, mtime FROM seen_replays")}
        waiting = self.store.get("fg_wait") or []
        toons = self.my_toons()
        my_name = (self.player().get("name") or "").lower()
        for mtime, path in sorted((m, f) for m, f in files if seen.get(f) != m)[:limit]:
            if now - mtime < 6:
                continue                     # still being written
            item = None
            try:
                item = self.read_friend_replay(path, mtime, toons, my_name)
            except Exception:
                item = None
            self.store.run("INSERT OR REPLACE INTO seen_replays (path, mtime, used) VALUES (?,?,?)", (path, mtime, 1 if item else 0))
            if item:
                waiting.append(item)
        keep = []
        for item in waiting:
            if now - item["mtime"] > 48 * 3600:
                continue
            try:
                r = self.net.call("/friend_game", item["body"], timeout=10)
            except NetError:
                keep.append(item)
                continue
            if r.get("status") in ("waiting", "not_friends"):
                keep.append(item)
            elif r.get("status") == "rated" and not item.get("recorded"):
                try:
                    self.record_friend_game(item, r)
                except Exception:
                    pass
        self.store.set("fg_wait", keep)
        self.store.set("friend_scan", dict(ts=now, replays=len(files), waiting=len(keep)))
        return self.friends_view() if force else None

    def read_friend_replay(self, path, mtime, toons, my_name):
        """A replay of a finished 1v1 between two people, one of whom is me -> what to report. Else None."""
        info = replay_mod.peek(path)
        if not info or len(info["players"]) != 2 or info["duration"] < 60 or not info.get("seed"):
            return None
        a, b = info["players"]
        if not (a["human"] and b["human"]) or {a["result"], b["result"]} != {"win", "loss"}:
            return None
        folder = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(path))))     # .../<handle>/Replays/Multiplayer/x
        mine = [i for i, pl in enumerate(info["players"]) if pl["toon"] and (pl["toon"] == folder or pl["toon"] in toons)]
        if len(mine) != 1:
            mine = [i for i, pl in enumerate(info["players"]) if pl["name"].lower() == my_name]
        if len(mine) != 1:
            return None
        me_i = mine[0]
        me, opp = info["players"][me_i], info["players"][1 - me_i]
        norm = lambda r: {"terr": "terran", "zerg": "zerg", "prot": "protoss"}.get(str(r).lower()[:4], str(r).lower())
        ident = "|".join([str(info["seed"])] + sorted(pl["toon"] or pl["name"].lower() for pl in info["players"]))
        body = dict(key=hashlib.sha256(ident.encode("utf-8")).hexdigest()[:40], outcome=me["result"], duration=info["duration"],
                    map=info["map"], my_race=norm(me["race"]), opp_race=norm(opp["race"]), opp_name=opp["name"])
        # a friend game counts for the race played, or for Random when you play as Random
        body["race"] = "random" if self.player().get("race") == "random" else body["my_race"]
        return dict(path=path, mtime=mtime, me_i=me_i, body=body, opp_name=opp["name"], map=info["map"], duration=info["duration"])

    def record_friend_game(self, item, r):
        """The service rated a friend game: put it in my match history with a score screen."""
        with self.lock:
            p = self.player()
            before = float(r.get("before") or p["mmr"])
            self.apply_result(p, r)
            self.save_player(p)
            opp = r.get("opp") or {}
            won = bool(r.get("won"))
            c = dict(race=item["body"]["my_race"], bot_race=item["body"]["opp_race"], map=item["map"],
                     card=dict(name=opp.get("name") or item["opp_name"]), level=None)
            res = dict(duration=item["duration"], replay=item["path"], human={}, bot={}, reason="")
            try:
                score = self.build_score(c, res, p, None, me_idx=item["me_i"])
            except Exception:
                score = {}
            rank_after = self.sim.rank_of(p["mmr"]) if p.get("ranked") else None
            gm = bool(rank_after and is_gm(rank_after))
            delta = float(r.get("delta") or 0)
            placement = 1 if r.get("placement") else 0
            score["rating"] = dict(before=round(before), after=round(p["mmr"]), delta=round(delta, 1), friend=True, rated=True,
                                   placement=bool(placement), placements_left=p.get("placements_left", 0), ranked=p.get("ranked", False),
                                   league=league_label(p["mmr"], gm) if p.get("ranked") else None,
                                   league_before=league_label(before) if p.get("ranked") and not placement else None, rank=rank_after,
                                   friend_before=round(opp.get("before") or 0), friend_after=round(opp.get("after") or 0))
            self.take_progress(score["rating"])
            self.store.run(
                "INSERT INTO matches (ts,season,kind,event_id,opp_id,opp_name,opp_race,opp_mmr,opp_style,my_race,map,outcome,reason,"
                "mmr_before,mmr_after,delta,placement,duration,replay,stats) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (item["mtime"], season_bounds(item["mtime"])[0], "friend", None, int(opp.get("id") or 0), c["card"]["name"], c["bot_race"],
                 opp.get("before"), "", c["race"], item["map"], "win" if won else "loss", "", before, p["mmr"], delta, placement,
                 item["duration"], item["path"], json.dumps(score)))
            self.last_roster = 0
            if time.time() - item["mtime"] < 3600:
                where = (f"{'+' if delta >= 0 else ''}{round(delta)} MMR → {round(p['mmr'])} ({score['rating']['league']})"
                         if p.get("ranked") and not placement else f"placement {PLACEMENTS - p.get('placements_left', 0)}/{PLACEMENTS}")
                self.share(match_summary(f"**{p['name']}** {'beat' if won else 'lost to'} **{c['card']['name']}** (friend game) on "
                                         f"{item['map']} in {fmt_time(item['duration'])} · {where}", score, p["name"], c["card"]["name"]))

    def friends_view(self):
        out = super().friends_view()
        out["waiting"] = [dict(opp=i["opp_name"], map=i["map"], ts=i["mtime"]) for i in (self.store.get("fg_wait") or [])]
        return out

    def add_friend(self, name, league="unsure"):
        raise ValueError("On the shared ladder, add friends with their friend code.")

    # ------------------------------------------------------------------ tournaments and the pro circuit
    def pro_data(self):
        at, data = self.pro_cache
        if data is None or time.time() - at > 300:
            try:
                data = self.net.call("/pro", timeout=10)
                self.pro_cache = (time.time(), data)
            except NetError:
                data = data or dict(season="", events=[], standings=[])
        return data

    def events_view(self):
        out = super().events_view()
        out["shared"] = True
        return out

    def act_info(self, now=None):
        """The shared ladder's act (the service decides when acts turn over). None until it has been reached."""
        s = (self.world or {}).get("season") or {}
        key = s.get("key")
        if not key:
            return None
        y, m = (int(x) for x in key.split("-"))
        start = time.mktime((y, m, 1, 0, 0, 0, 0, 0, -1))
        end = s.get("ends") or season_bounds(start + 86400)[2]
        return dict(key=key, start=start, end=end, no=int(s.get("no") or 0))

    def report_pro_tier(self, tier):
        """Tell the service my pro circuit tier for this act, once each time it changes."""
        info = self.act_info()
        if not info:
            return
        mark = f"{info['key']}:{tier or ''}"
        if self.store.get("pro_tier_sent") == mark:
            return
        try:
            r = self.net.call("/me", dict(pro_tier=tier or ""), timeout=8)
            self.store.set("pro_tier_sent", mark)
            self.take_me((r or {}).get("me"))
        except NetError:
            pass

    def event_view(self, eid):
        eid = int(eid)
        if eid >= 0:
            return super().event_view(eid)
        for e in self.pro_data().get("events") or []:
            if int(e["id"]) == -eid:
                st = e["state"]
                return dict(id=eid, name=e["name"], kind="pro", status="finished", created=e["ts"], finished=e["ts"], rounds=st["rounds"],
                            bo=st["bo"], entrants=st["entrants"], bracket=st["bracket"], champion=st["champion"], player=None,
                            player_place=None)
        return None

    def finish_event(self, eid, st, p):
        """Tell the service where I finished, so the trophy shows on my profile for everyone and a
        Pro Cup Open counts toward the shared pro standings."""
        fresh = not st.get("awarded")
        out = super().finish_event(eid, st, p)
        if out and fresh:
            e = self.events.get(eid) or {}
            kind = {"pro_player": "pro", "challengers_open": "challengers"}.get(e.get("kind"), e.get("kind"))
            try:
                tr = self.net.call("/trophy", dict(kind=kind, place=out["place"], event=out["name"]), timeout=8)
                self.take_me((tr or {}).get("me"))
                # the caller saves p after this: keep the titles and achievements the service just sent
                p["prog"] = self.player().get("prog")
                self.pro_cache = (0.0, None)
            except NetError:
                pass
        return out
