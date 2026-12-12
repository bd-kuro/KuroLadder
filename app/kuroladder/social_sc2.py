"""The StarCraft II ladder's chat and bot friends: the lines ladder players say, and where the people come from.
Works on the private ladder and on the shared one (there it only ever talks about and with the ladder's bots; the
real people on the shared ladder are not in it, and nothing typed here leaves this PC)."""

import os
import threading
import time

from .core import data_dir, league_label
from .social import DB, SocialBase

RACE = {"terran": "Terran", "zerg": "Zerg", "protoss": "Protoss", "random": "Random"}
GENERAL = {
    "lfg": ["anyone want to practice {matchup}? I need the reps", "LF practice partner, {league} {race}", "any {opp_race} want to run a best of 5",
            "looking for someone to test a build against, {race} main", "who wants to 1v1 customs, I'll go easy (I won't)"],
    "win": ["{streak} in a row, the ladder gods smile", "finally beat a {opp_race}. it only took a cannon rush", "macro'd for once and it turns out that works",
            "won a 34 minute game on {map}. I need to lie down", "gg to whoever that {opp_race} was, real game", "{race} is fine. I'm fine. everything is fine. (+{delta})",
            "held the 12 pool, lost nothing, wrote it in my diary"],
    "loss": ["lost to a proxy on {map} AGAIN", "how do you lose with 80 supply up. ask me how.", "{opp_race} is so easy to play it's unreal",
             "floated 3k minerals and still called it imba", "that's {streak} losses. going outside. brb in 4 minutes", "cannon rushed three games in a row, what is this bracket",
             "supply blocked for a full minute and I only noticed in the replay", "who designed {map}. I just want to talk."],
    "banter": ["what's the best opener in {matchup} right now", "does anyone actually scout or do we all just vibe", "reminder: build workers. yes you.",
               "{race} players, how are placements going", "who's the {top} guy at rank 1 and does he have a job", "is {map} in the pool forever or",
               "APM is fake, decisions are real (I have neither)", "new act who dis", "anyone else's hands shake in base trades", "how many games till your league shows? I'm at {games}",
               "{region} ladder is alive tonight", "upgrades. you forgot them. go.", "watched my replay. the enemy was not cheating. I was just bad.",
               "the secret to this game is spending your money. that's it. that's the post."],
    "tilted": ["I swear every {opp_race} in this league does the same build", "uninstalling (after one more)", "why do I do this to myself",
               "if I see one more proxy on {map} I'm switching to Random", "gg no re"],
}
REPLY = [
    (r"\b(hi|hello|hey|yo|sup|whats up|what's up|glhf|gl hf)\b", ["yo", "sup {me}", "hey", "o/", "glhf", "evening"]),
    (r"\b(practice|custom|1v1|bo3|bo5|partner|anyone (want|wanna)|queue|play)\b", ["what race?", "I'm down after this game", "what league", "sure, add me", "only if you don't cheese", "{race} here, I'm in"]),
    (r"\b(gg|won|win|promot|rank(ed)? up|placed)\b", ["gz", "nice", "grats", "W", "what matchup", "screenshot or it didn't happen"]),
    (r"\b(lost|lose|losing|tilt|cheese|proxy|cannon|imba|op|broken)\b", ["unlucky", "scout next time", "we've all been there", "sounds like a you problem lol", "F", "it's always the other race's fault, I agree"]),
    (r"\b(noob|bad|trash|ez|easy)\b", ["says the {medal_me}", "1v1 me then", "big talk", "lol ok", "post your MMR"]),
    (r"\b(build|opener|open|counter|beat|against)\b.*\?|how (do|to)", ["scout and make workers", "more production", "watch your own replay first", "don't die in the first 5 minutes and you're top half", "upgrades, always"]),
    (r"\?", ["depends", "yes", "no", "ask again after my game", "nobody knows", "probably"]),
]
REPLY_DEFAULT = ["lol", "real", "true", "who asked", "based", "ok", "facts", "lmao", "this", "nah", "gg"]
WHISPER_PLAY = r"\b(play|game|q|queue|practice|custom|1v1|bo3|bo5)\b"
WHISPER = {
    "play_yes": ["queue now, maybe we hit each other", "I'm on ladder tonight, see you there", "sure, I'm queueing"],
    "play_busy": ["in a game rn, about {mins} min", "mid game, {mins} min"],
    "play_off": ["not on right now, later"],
    "greet": ["hey", "yo {me}", "sup", "glhf today"],
    "default": ["lol", "haha fair", "true", "yeah", "you laddering tonight?", "how's {role_me} treating you", "same honestly", "nice"],
    "open": ["you on? ladder is spicy tonight", "gg earlier", "saw you on the ladder, nice", "what are you opening in {matchup} these days", "that last one of mine was a disaster, don't look at my history"],
}
REQUEST_NOTE = ["gg, add me", "good game, that was close", "wp, rematch sometime?", "nice macro, add me", "that was a fun one. friends?", "respect, even though you beat me", "gg, I learned something"]
PARTY = {"join": ["here"], "busy": ["in a game, about {mins} min"], "no": ["can't right now"], "win": ["gg"], "loss": ["gg"], "found": ["gl"], "leave": ["cya"]}


class Sc2Social(SocialBase):
    GENERAL, REPLY, REPLY_DEFAULT, WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY = GENERAL, REPLY, REPLY_DEFAULT, WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY
    MAX_PARTY = 0               # one against one: no party

    def __init__(self, ladder, shared):
        self.L = ladder
        self.lock = threading.RLock()
        db = DB(os.path.join(data_dir(), "social_online.db" if shared else "social.db"), self.lock)
        db.executescript("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);")
        self._cache = (0.0, {})
        super().__init__(db)

    @property
    def bots(self):
        """The ladder's bots only (on the shared ladder the real people have negative ids and are left out)."""
        t, d = self._cache
        if time.time() - t > 2.0:
            d = {i: b for i, b in self.L.sim.bots.items() if i > 0 and not b.get("human")}
            self._cache = (time.time(), d)
        return d

    online_ids = property(lambda self: self.L.sim.sessions)
    busy_ids = property(lambda self: self.L.sim.busy)

    def kv(self, k, default=None):
        import json
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def set_kv(self, k, v):
        import json
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))
        self.db.commit()

    def is_ranked(self, b):
        return self.L.sim.is_ranked(b)

    def label(self, b):
        return league_label(b["mmr"]) if self.is_ranked(b) else "Unranked"

    def row(self, b):
        ranked = self.is_ranked(b)
        return dict(id=b["id"], name=b["name"], ranked=ranked, mmr=round(b["mmr"]) if ranked else None, medal=self.label(b), medal_key="",
                    role_name=RACE.get(b.get("race"), ""), wins=b.get("s_wins", 0), losses=b.get("s_losses", 0), streak=b.get("streak", 0),
                    region=b.get("region") or "")

    def top_name(self):
        top = [b for b in self.L.sim.standings(None)[:3] if not b.get("human")]
        return top[0]["name"] if top else "top"

    def me(self):
        p = self.L.player() or {}
        return dict(name=p.get("name") or "you", role=RACE.get(p.get("race"), "your race"),
                    label=league_label(p.get("mmr", 0)) + " player" if p.get("ranked") else "unranked guy")

    def fields(self, b):
        from .core import MAP_NAMES
        race = RACE.get(b.get("race"), "Random")
        opp = self.rng.choice([r for r in ("Terran", "Zerg", "Protoss") if r != race] or ["Zerg"])
        maps = list(MAP_NAMES.values()) if isinstance(MAP_NAMES, dict) else list(MAP_NAMES)
        return dict(race=race, opp_race=opp, matchup="%sv%s" % (race[0], opp[0]), league=self.label(b) if b else "", map=self.rng.choice(maps or ["this map"]),
                    region=b.get("region") or "NA", medal=self.label(b) if b else "", games=b.get("s_wins", 0) + b.get("s_losses", 0), role=race, pos=1, hero=race, other="EU")

    def mins_left(self, bid):
        g = self.L.sim.in_game(bid)
        return max(1, int(12 - (time.time() - (g.get("start") or time.time())) / 60)) if g else 0

    def keep_online(self, bid):
        pass

    def do(self, what, **a):
        with self.lock:
            if what == "say":
                self.say(a.get("channel") or "general", a.get("text"))
            elif what == "seen":
                self.mark_seen(a.get("channel") or "general")
            elif what == "request":
                self.request(a.get("id"))
            elif what in ("accept", "decline"):
                self.answer(a.get("id"), what == "accept")
            elif what == "remove":
                self.remove(a.get("id"))
            else:
                raise ValueError("Unknown action.")
            return self.view(a.get("channel"))

    def view(self, channel=None, after=0):
        with self.lock:
            self.tick()
            out = dict(self.friends_view(), threads=self.threads(), unread=self.unread(), online=len(self.online_ids), me=self.me()["name"])
            if channel:
                out["channel"] = channel
                out["messages"] = self.chat_view(channel, after)
            return out

    def result(self, b, won):
        """After one of your ranked games: now and then the opponent sends a friend request."""
        with self.lock:
            live = self.bots.get(b.get("id"))
            if live and self.rng.random() < 0.12:
                self.incoming(live, self._fmt(self.rng.choice(self.REQUEST_NOTE), live))
                self.db.commit()

    def bot_state(self, bid):
        with self.lock:
            return dict(friend=self.friend_state(bid), state=self.state_of(int(bid)), bot=int(bid) in self.bots)

    def friend_state(self, bid):
        row = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (int(bid),)).fetchone()
        return row["state"] if row else None
