"""Watching one Dota game: the live-stats feed (Game State Integration) and the console log.

A game counts only when both say the same team won. Anything else ends as a void with a reason.
"""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import SCRIPT_VERSION

TAG = "[KUROLADDER] "
LOAD_GRACE_S = 90          # after the game clock starts, both teams' scripts must have said LOADED
AGREE_WAIT_S = 120         # after one source has a winner, how long to wait for the other
SILENT_S = 120             # no live stats for this long during a game = Dota closed or crashed

RUNNING = {"DOTA_GAMERULES_STATE_PRE_GAME", "DOTA_GAMERULES_STATE_GAME_IN_PROGRESS"}


# --------------------------------------------------------------------------- live stats
class GsiServer:
    """Listens on 127.0.0.1 for Dota's POSTs. Keeps the latest state and a few facts about the game."""

    def __init__(self, port, token):
        self.port, self.token = port, token
        self.lock = threading.Lock()
        self.reset()
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                self.send_response(200)
                self.end_headers()
                outer.feed(body)

            def log_message(self, *a):
                pass
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.thread = None

    def reset(self):
        with self.lock:
            self.last = None
            self.last_at = 0.0
            self.version = None
            self.match_id = None
            self.state = None
            self.win_team = None
            self.player = {}
            self.seen_running = False

    def feed(self, body, now=None):
        try:
            d = json.loads(body)
        except Exception:
            return False
        if self.token and ((d.get("auth") or {}).get("token") != self.token):
            return False
        now = time.time() if now is None else now
        with self.lock:
            self.last, self.last_at = d, now
            pr, m, pl = d.get("provider") or {}, d.get("map") or {}, d.get("player") or {}
            self.version = pr.get("version", self.version)
            self.match_id = m.get("matchid", self.match_id)
            self.state = m.get("game_state", self.state)
            if self.state in RUNNING:
                self.seen_running = True
            wt = m.get("win_team")
            if wt and wt != "none":
                self.win_team = wt
            if pl:
                self.player = {k: pl.get(k) for k in ("name", "team_name", "kills", "deaths", "assists", "last_hits", "denies",
                                                      "gold", "gpm", "xpm", "net_worth", "hero_damage") if k in pl}
                h = d.get("hero") or {}
                if h.get("name"):
                    self.player["hero"] = h.get("name")
                if h.get("level") is not None:
                    self.player["level"] = h.get("level")
        return True

    def start(self):
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


# --------------------------------------------------------------------------- console log
class LogTail:
    """Reads new [KUROLADDER] lines from Dota's console log, starting where the file ended when the game was set up."""

    def __init__(self, path):
        self.path = path
        self.pos = os.path.getsize(path) if os.path.isfile(path) else 0
        self.buf = ""

    def poll(self):
        out = []
        if not os.path.isfile(self.path):
            return out
        size = os.path.getsize(self.path)
        if size < self.pos:                    # the log was cleared: read from the start
            self.pos = 0
        if size == self.pos:
            return out
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            chunk = f.read(size - self.pos)
        self.pos = size
        self.buf += chunk.decode("utf-8", "replace")
        lines = self.buf.split("\n")
        self.buf = lines.pop()
        for line in lines:
            i = line.find(TAG)
            if i < 0:
                continue
            rest = line[i + len(TAG):].strip()
            kind, _, js = rest.partition(" ")
            try:
                out.append((kind, json.loads(js)))
            except Exception:
                out.append((kind, {"raw": js[:300]}))
        return out


# --------------------------------------------------------------------------- one game
REPLAY_IDLE_S = 30         # replay stopped growing this long = the game is over (or Dota closed)
ABANDON_S = 240            # replay stopped growing this long without a result = abandoned


class Match:
    """Decides how a game ended. status: waiting, running, done, void, abandoned.

    The replay Dota saves for every Local Host lobby is the authority: it holds the winner and every hero's stats.
    The bots' heroes in it must be the ones KuroLadder picked (that is how we know our bots played).
    Live stats and the console log are extra checks: when they report a winner, it must agree with the replay.
    """

    def __init__(self, lineup_id, human_team="radiant", replay_dir=None, started_after=0.0, expected_heroes=None,
                 gsi=None, log=None, reader=None):
        from . import replay_result
        self.lineup_id, self.human_team = lineup_id, human_team
        self.replay_dir, self.started_after = replay_dir, started_after
        self.expected = expected_heroes or {}          # {"radiant": [...], "dire": [...]}: bot heroes KuroLadder chose
        self.gsi, self.log = gsi, log
        self.reader = reader or replay_result.read
        self.loaded, self.ends, self.beats, self.problems = {}, {}, [], []
        self.status, self.reason, self.winner = "waiting", "", None
        self.replay, self.replay_size, self.replay_grew_at = None, -1, None
        self.parsed = None

    def _note(self, msg):
        if msg not in self.problems:
            self.problems.append(msg)

    def _void(self, reason):
        self.status, self.reason = "void", reason
        return self.status

    def console_winner(self):
        for team, e in self.ends.items():
            if e.get("lost") is True:
                return "dire" if team == "radiant" else "radiant"
        return None

    def gsi_winner(self):
        if not self.gsi:
            return None
        with self.gsi.lock:
            w = self.gsi.win_team
        return {"radiant": "radiant", "dire": "dire", "DOTA_GC_TEAM_GOOD_GUYS": "radiant", "DOTA_GC_TEAM_BAD_GUYS": "dire"}.get(w)

    def step(self, now=None):
        import time as _t
        now = _t.time() if now is None else now
        if self.status in ("done", "void", "abandoned"):
            return self.status
        if self.log:
            for kind, d in self.log.poll():
                team = d.get("team")
                if kind == "LOADED" and team:
                    self.loaded[team] = d
                    if d.get("lineup_id") not in (None, self.lineup_id):
                        self._note("lineup %s loaded, expected %s" % (d.get("lineup_id"), self.lineup_id))
                elif kind == "END" and team:
                    self.ends[team] = d
                elif kind == "BEAT":
                    self.beats.append(d)
        post_game = False
        if self.gsi:
            with self.gsi.lock:
                post_game = self.gsi.state == "DOTA_GAMERULES_STATE_POST_GAME"
        if self.replay_dir:
            from . import replay_result
            path = replay_result.newest_replay(self.replay_dir, self.started_after)
            if path:
                size = os.path.getsize(path)
                if path != self.replay or size != self.replay_size:
                    self.replay, self.replay_size, self.replay_grew_at = path, size, now
                    self.status = "running"
                idle = now - (self.replay_grew_at or now)
                if post_game or idle >= REPLAY_IDLE_S:
                    r = self.reader(path)
                    self.parsed = r
                    if r.get("finished"):
                        return self._decide(r)
                    if idle >= ABANDON_S:
                        self.status, self.reason = "abandoned", "The game stopped without a result (Dota closed or the game was left)."
                        return self.status
        return self.status

    def _decide(self, r):
        rw = "radiant" if r["radiant_win"] else "dire"
        heroes = {"radiant": [p["hero"] for p in r["players"] if p["team"] == "radiant"],
                  "dire": [p["hero"] for p in r["players"] if p["team"] == "dire"]}
        for team, want in self.expected.items():
            missing = [h for h in want if h and h != "Random" and h not in heroes.get(team, [])]
            # one miss is allowed: the human may take a hero KuroLadder planned for a bot, and that bot picks another
            if len(missing) > 1 or (missing and len(want) <= 2):
                nice = missing[0].replace("npc_dota_hero_", "").replace("_", " ").title()
                return self._void("Wrong bots played: %s was missing from the %s team, so KuroLadder's lineup didn't load. "
                                  "Check the lobby: Server Location Local Host, both teams Local Dev Script." % (nice, team.capitalize()))
        for name, w in (("live stats", self.gsi_winner()), ("console", self.console_winner())):
            if w and w != rw:
                return self._void("The results disagree (replay says %s won, %s says %s)." % (rw, name, w))
        bad = [p for p in self.problems if p.startswith("lineup")]
        if bad:
            return self._void("Wrong bots loaded (" + bad[0] + ").")
        self.winner, self.status = rw, "done"
        return self.status

    def result(self):
        r = self.parsed or {}
        me = {}
        if self.gsi:
            with self.gsi.lock:
                me = dict(self.gsi.player)
                ver = self.gsi.version
        else:
            ver = None
        won = None if self.winner is None else (self.winner == self.human_team)
        return dict(status=self.status, reason=self.reason, winner=self.winner, won=won, me=me,
                    players=r.get("players") or [], duration_s=r.get("duration_s"), replay=self.replay,
                    dota_version=ver, problems=list(self.problems))
