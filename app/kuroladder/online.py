"""The shared ladder: one world for you and your friends, kept by a small online service.

With the shared ladder on, the bots, their games and the standings come from the service instead of
being simulated on this PC. Your own games are still played and recorded here (score screens,
replays, stats); the result is sent to the service, which moves your MMR and the bot's.

This has its own save file, separate from your private ladder, so switching back loses nothing."""

import gzip
import json
import os
import threading
import time
import urllib.error
import urllib.request

from . import roster
from .core import (GM_FLOOR, GM_SIZE, MAP_NAMES, PLACEMENTS, VERSION, data_dir, league_label, league_of, season_name)
from .game import Ladder

SERVICE = os.environ.get("KL_ONLINE_URL") or "https://kuroladder.bd-enryu.workers.dev"
MODE_FILE = "mode.json"
BOT_COLS = ["id", "name", "clan", "country", "race", "mmr", "s_wins", "s_losses", "streak", "wins", "losses", "peak",
            "season_peak", "style", "manner", "gg", "activity", "fav_map", "joined", "bg", "arc", "talk", "panic", "tilt"]
HUMAN_COLS = ["id", "name", "race", "country", "mmr", "s_wins", "s_losses", "streak", "wins", "losses", "peak",
              "season_peak", "ranked", "last_seen", "placements_left"]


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

    def __init__(self):
        self.bots = {}              # bots (positive ids) and other humans (negative ids)
        self.sessions = {}          # id -> anything, for everyone who is online
        self.live = []
        self.busy = set()
        self.dirty = set()
        self.pending_games = []
        self.season_no = 0
        self._rank_cache = None
        self.me_id = None           # my own (negative) id: I am shown as the local player instead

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
        self.bots = bots
        self._rank_cache = None

    def load_world(self, world, now=None):
        now = now or time.time()
        self.season_no = int((world.get("season") or {}).get("no") or 0)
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
        rows = self.standings(player)
        if len(rows) < GM_SIZE:
            return float(GM_FLOOR)
        return max(float(GM_FLOOR), rows[GM_SIZE - 1]["mmr"])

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
        self.sim = MirrorSim()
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
        for k in ("mmr", "peak", "season_peak", "wins", "losses", "s_wins", "s_losses", "streak", "best_streak", "placements_left"):
            if k in me:
                p[k] = me[k]
        p["ranked"] = bool(me.get("ranked"))
        self.save_player(p)

    def onboard(self, name, league, race):
        with self.lock:
            p = self.player()
            if not self.account().get("token"):
                import re
                name = re.sub(r"[^\w\- ]", "", str(name or "")).strip()[:16]
                race = race if race in ("terran", "zerg", "protoss", "random") else "terran"
                try:
                    r = self.net.call("/register", dict(name=name, race=race, league=league))
                except NetError as e:
                    raise ValueError(str(e))
                me = r["me"]
                self.store.set("net", dict(token=r["token"], id=me["id"], code=me["code"], name=me["name"]))
                self.net.token = r["token"]
                self.sim.me_id = -int(me["id"])
                p.update(name=me["name"], race=race, start_league=league, onboarded=True)
                self.save_player(p)
                self.take_me(me)
                self.sync(force=True)
                return self.player()
            if race in ("terran", "zerg", "protoss", "random"):
                p["race"] = race
            self.save_player(p)
            return p

    def update_profile(self, name=None, race=None):
        """Names are fixed on the shared ladder (everyone can see them); the race can change."""
        with self.lock:
            p = self.player()
            if race in ("terran", "zerg", "protoss", "random") and race != p["race"]:
                p["race"] = race
                self.save_player(p)
                try:
                    self.net.call("/me", dict(race=race))
                except NetError:
                    pass
            return p

    # ------------------------------------------------------------------ keeping up with the world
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
                    days_left=max(0, int((end - time.time()) // 86400)), born=None)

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
                             human=human, ranked=bool(who.get("ranked")))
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
                activity="" if human or not b else ("Plays a lot" if b["activity"] > 9 else "Plays most days" if b["activity"] > 3 else "Plays now and then"),
                fav_map="" if human or not b else MAP_NAMES.get(b["fav_map"], b["fav_map"]), met=met,
                league_name=(league_label(base["mmr"], out["league"] == "grandmaster") if ranked else "Unranked"),
                total=len(self.sim.standings()) + 1, human=human)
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
            r = self.net.call("/queue", dict(mode="ranked", exclude=list(exclude)))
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
        if mode == "event":
            raise ValueError("Tournaments are not on the shared ladder yet.")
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
        body = dict(outcome="win" if won else "loss", duration=int(res.get("duration", 0)), map=c["map"], my_race=my_race,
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
        for k in ("mmr", "peak", "season_peak", "wins", "losses", "s_wins", "s_losses", "streak", "best_streak", "placements_left"):
            if k in me:
                p[k] = me[k]
        p["ranked"] = bool(me.get("ranked"))
        self.last_roster = 0            # the standings changed: fetch them again soon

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
                gm = bool(rank and rank <= GM_SIZE and mmr >= GM_FLOOR)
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

    # ------------------------------------------------------------------ not on the shared ladder (yet)
    def scan_friend_replays(self, force=False, limit=400):
        """Replay-based friend games rate MMR on this PC only, which the shared ladder would
        overwrite. They stay a private-ladder feature until friend games go through the service."""
        return self.friends_view() if force else None

    def add_friend(self, name, league="unsure"):
        raise ValueError("On the shared ladder, add friends with their friend code.")

    def event_brief(self):
        return None

    def events_view(self):
        with self.lock:
            p = self.player()
            return dict(active=None, list=[], can_pro=False, ranked=bool(p.get("ranked")), pro=[], gm_cut=round(self.sim.gm_cut()),
                        trophies=p.get("trophies", {}), shared=True)

    def start_event(self, kind):
        raise ValueError("Tournaments are not on the shared ladder yet. Switch to your private ladder in Settings to play them.")

    def leave_event(self):
        return None
