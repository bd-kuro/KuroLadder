"""Chat, friends, whispers and party for the Dota ladder. All of it is on this PC (dota.db) and all the other
people are the ladder's bots: what they say is picked from written lines by their mood, record and habit. It is
scripted chatter, not a language model, and nothing is sent anywhere.

Channels: "general", "party", and "w:<bot id>" for a whisper thread."""

import json
import random
import re
import time

KEEP = 400                    # messages kept per channel
MAX_PARTY = 4

GENERAL = {
    "lfg": ["LF1M {role} for ranked, be chill", "need a pos {pos} who can actually play pos {pos}", "any {role} want to queue? {medal} here",
            "duo? i play {role}, mostly {hero}", "LFP. I ward. I stack. I do not flame. Much.", "looking for a carry who farms faster than my grandma",
            "3 stack needs 2, no mic no problem, no brain is a problem"],
    "win": ["{hero} is free MMR right now, don't tell anyone", "EZ +{delta}. {hero} diff.", "finally out of the trench. for today.",
            "that's {streak} in a row. I am him.", "carried a 0-9 mid and still won. put that on my tombstone", "calibration went great, thanks for asking",
            "gg wp to the enemy {hero}, that was a real game", "won a 62 minute game with one rax left. my hands are shaking"],
    "loss": ["how is my mid {deaths} deaths at 10 minutes. HOW.", "-{delta} because someone wanted to jungle from level 1", "this game is dead (queueing again)",
             "lost to a {hero} who never left the fountain area of MY base", "team had 0 wards all game. zero. I checked the replay.",
             "that's {streak} losses. taking a walk. brb in 4 minutes.", "who balanced this patch. show yourself.", "my carry bought two battlefuries. two.",
             "report system does nothing, change my mind", "I'm not tilted. you're tilted."],
    "banter": ["is it true everyone started at the same MMR? who's on top right now", "anyone else's placements a coin flip", "new ladder who dis",
               "{region} servers are fine, {other} players are just built different (worse)", "reminder to buy a TP scroll. yes you.",
               "roshan at 4 minutes with a full team wipe, classic", "what's the best hero to climb with rn", "does anyone actually read the patch notes",
               "pos 5 players are the only reason any of you have MMR", "queue times are fast tonight", "how many games till your medal shows? I'm at {games}",
               "is {hero} bugged or am I just bad", "smoke at 12 min wins games. nobody listens.", "I have 300 hours in demo mode and it shows (it doesn't)",
               "mute all at minute zero, climb 500 MMR. trust.", "who's the {top} guy at rank 1? does he sleep"],
    "tilted": ["I swear every support in this bracket is allergic to wards", "uninstalling. (after one more)", "why do I do this to myself",
               "if you pick {hero} into me again I'm coming to your house", "four cores and a dream"],
}
REPLY = [
    (r"\b(hi|hello|hey|yo|sup|whats up|what's up)\b", ["yo", "sup {me}", "hey", "o/", "sup", "evening"]),
    (r"\b(lf|lfg|lfp|party|duo|stack|anyone (want|wanna)|queue|q up)\b", ["what role?", "inv me after this game", "i'm down, add me", "what medal", "I can pos {pos}", "only if you buy wards"]),
    (r"\b(gg|won|win|climb|rank(ed)? up|placed)\b", ["gz", "nice", "grats", "W", "boosted (jk)", "what hero"]),
    (r"\b(lost|lose|losing|tilt|trash|throw|feeder|feed)\b", ["unlucky", "we've all been there", "next one", "mute and move on", "sounds like a you problem lol", "F"]),
    (r"\b(noob|bad|dogwater|garbage|ez|easy)\b", ["says the {medal_me}", "1v1 mid then", "big talk", "lol ok", "post your winrate"]),
    (r"\b(best|good|strong|op|broken|meta)\b.*\?|what (hero|should)", ["{hero} if you can last hit", "just spam one hero", "anything with a stun", "{hero}. not even close.", "whatever you have fun on, MMR is fake"]),
    (r"\?", ["depends", "yes", "no", "ask again after my game", "nobody knows", "probably"]),
]
REPLY_DEFAULT = ["lol", "real", "true", "who asked", "based", "ok", "facts", "lmao", "this", "nah"]
WHISPER_PLAY = r"\b(play|game|q|queue|party|duo|inv|invite|stack|join)\b"
WHISPER = {
    "play_yes": ["sure, inv me", "yeah send the invite", "down. inv", "ok one sec, invite me"],
    "play_busy": ["in a game rn, give me about {mins} min", "mid game, {mins} min", "can't, about {mins} min left on this one"],
    "play_off": ["not on right now, later", "afk, try me in a bit"],
    "greet": ["hey", "yo {me}", "sup", "what's up"],
    "default": ["lol", "haha fair", "true", "yeah", "you queueing tonight?", "how are placements going", "same honestly", "nice"],
    "open": ["up for a game?", "you on? need a {role_me}", "gg earlier", "saw you on the ladder, nice", "queue with me later, I'm tired of randoms",
             "that last one of mine was a disaster, don't look at my history"],
}
REQUEST_NOTE = ["gg, add me", "good game, you actually played your role", "wp, queue again sometime?", "you were the only one who bought wards", "nice {hero}, add me",
                "that was a fun one. friends?", "respect, even though you beat us"]
PARTY = {
    "join": ["here", "ready", "let's go", "o/", "ok I'm in, don't feed"], "busy": ["in a game, about {mins} min", "{mins} more min on this game, inv after"],
    "no": ["not tonight, sorry", "can't right now"], "win": ["gg wp", "EZ", "good stuff, again?", "nice {hero}", "we're cooking", "one more"],
    "loss": ["gg, unlucky", "my bad on that last fight", "we go again", "that draft was doomed", "next one's ours"],
    "found": ["ready", "gl hf", "don't die before the horn", "I call bounty runes"], "leave": ["gotta go, gg", "last one for me, cya", "off for the night"],
}
ROLE_NAMES = {1: "carry", 2: "mid", 3: "offlane", 4: "soft support", 5: "hard support"}


class Social:
    def __init__(self, ladder):
        self.L = ladder
        self.db = ladder.db
        self.rng = random.Random()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS chat (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, channel TEXT, sender INTEGER, name TEXT, text TEXT);
            CREATE INDEX IF NOT EXISTS chat_ch ON chat (channel, id);
            CREATE TABLE IF NOT EXISTS friends (bot_id INTEGER PRIMARY KEY, state TEXT, ts REAL, note TEXT);
        """)
        self.db.commit()
        self.queue = []            # [due, channel, bot_id, text]: things bots are about to say
        self.party = [i for i in (ladder.kv("party") or []) if i in ladder.sim.bots]
        self.last = time.time()
        self.next_general = 0.0

    # ------------------------------------------------------------------ helpers
    @property
    def sim(self):
        return self.L.sim

    def _me(self):
        return (self.L.player() or {}).get("name") or "you"

    def _fmt(self, text, b=None, **kw):
        from .ladder import hero_name, medal_label
        p = self.L.player() or {}
        b = b or {}
        rec = (b.get("recent") or [[0, 0, 0, "", 0]])[0]
        top = self.sim.standings()[:1]
        d = dict(me=self._me(), role=ROLE_NAMES.get(b.get("role"), "core"), pos=b.get("role", 1), hero=hero_name(self.rng.choice(b["pool"])) if b.get("pool") else "Pudge",
                 medal=medal_label(b.get("mmr", 0)) if b and self.sim.is_ranked(b) else "uncalibrated", delta=abs(round(rec[2])) or 25,
                 streak=abs(b.get("streak", 0)) or 2, deaths=self.rng.randint(5, 9), games=b.get("wins", 0) + b.get("losses", 0), region=b.get("region", "NA"),
                 other=self.rng.choice([r for r in ("NA", "EU", "CN", "KR") if r != b.get("region")]), top=top[0]["name"] if top else "top",
                 medal_me=medal_label(p.get("mmr", 0)) if p and not p.get("placements_left") else "uncalibrated guy", role_me=ROLE_NAMES.get(p.get("role", 2)), mins=5)
        d.update(kw)
        try:
            return text.format(**d)
        except Exception:
            return text

    def post(self, channel, sender, name, text, ts=None):
        self.db.execute("INSERT INTO chat (ts,channel,sender,name,text) VALUES (?,?,?,?,?)", (ts or time.time(), channel, sender, name, text[:300]))

    def _trim(self, channel):
        row = self.db.execute("SELECT id FROM chat WHERE channel=? ORDER BY id DESC LIMIT 1 OFFSET ?", (channel, KEEP)).fetchone()
        if row:
            self.db.execute("DELETE FROM chat WHERE channel=? AND id<=?", (channel, row[0]))

    def later(self, delay, channel, bot_id, text):
        self.queue.append([time.time() + delay, channel, bot_id, text])

    def _online(self):
        return [self.sim.bots[i] for i in self.sim.sessions if i in self.sim.bots]

    def _mins_left(self, bid):
        for g in self.sim.live:
            if bid in g["r"] or bid in g["d"]:
                return max(1, int((g["end"] - time.time()) / 60) + 1)
        return 0

    def state_of(self, bid):
        return "party" if bid in self.party else "game" if bid in self.sim.busy else "online" if bid in self.sim.sessions else "offline"

    # ------------------------------------------------------------------ the clock
    def general_line(self, b):
        streak, rec = b.get("streak", 0), b.get("recent") or []
        if rec and time.time() - rec[0][0] < 1200 and self.rng.random() < 0.6:
            kind = "win" if rec[0][1] else "loss"
        elif streak <= -3 and self.rng.random() < 0.5:
            kind = "tilted"
        else:
            kind = self.rng.choice(["banter", "banter", "banter", "lfg"])
        return self._fmt(self.rng.choice(GENERAL[kind]), b)

    def tick(self, now=None):
        """Called with the ladder's lock held, every half minute or so (and when a chat page asks)."""
        now = now or time.time()
        gap, self.last = now - self.last, now
        r = self.rng
        online = self._online()
        # general chat: busier when more people are on; never back-fills hours of chat after the app was closed
        if online and now >= self.next_general:
            n = 1 if gap < 120 else 6
            if not self.db.execute("SELECT 1 FROM chat WHERE channel='general' LIMIT 1").fetchone():
                n = 18                                  # the first time: a room that is already talking
            for i in range(n):
                b = r.choice(online)
                self.post("general", b["id"], b["name"], self.general_line(b), now - (n - 1 - i) * r.uniform(20, 70))
            self.next_general = now + r.uniform(12, 50) * max(0.5, 600.0 / (len(online) + 200))
            self._trim("general")
        # things bots were about to say
        due = [q for q in self.queue if q[0] <= now]
        self.queue = [q for q in self.queue if q[0] > now]
        for _, channel, bid, text in due:
            b = self.sim.bots.get(bid)
            if b:
                self.post(channel, bid, b["name"], text)
        for row in self.db.execute("SELECT bot_id, state, ts FROM friends").fetchall():
            b = self.sim.bots.get(row["bot_id"])
            if not b:
                continue
            if row["state"] == "outgoing" and now - row["ts"] > 15 + (b["id"] * 37) % 150:          # they answer your request
                if (b["id"] * 13) % 10 < 9:
                    self.db.execute("UPDATE friends SET state='friend', ts=? WHERE bot_id=?", (now, b["id"]))
                    self.post("w:%d" % b["id"], b["id"], b["name"], self._fmt(r.choice(["added", "hey, thanks for the add", "yo", "sup, down to queue sometime"]), b))
                else:
                    self.db.execute("DELETE FROM friends WHERE bot_id=?", (b["id"],))
            elif row["state"] == "friend" and b["id"] in self.sim.sessions and b["id"] not in self.party and r.random() < gap / 5400.0:
                self.post("w:%d" % b["id"], b["id"], b["name"], self._fmt(r.choice(WHISPER["open"]), b))  # a friend says something now and then
        # party members drift off after a long time with no game
        idle = now - (self.L.kv("party_touch") or now)
        if self.party and idle > 3600 and r.random() < gap / 900.0:
            bid = r.choice(self.party)
            self.post("party", bid, self.sim.bots[bid]["name"], r.choice(PARTY["leave"]))
            self._leave(bid)
        if due or gap > 0:
            self.db.commit()

    # ------------------------------------------------------------------ chat
    def say(self, channel, text):
        text = " ".join(str(text or "").split())[:300]
        if not text:
            raise ValueError("Type something first.")
        r, low = self.rng, text.lower()
        if channel == "general":
            self.post(channel, 0, self._me(), text)
            online = self._online()
            lines = next((ls for pat, ls in REPLY if re.search(pat, low)), REPLY_DEFAULT)
            for i in range(min(len(online), r.choice([1, 1, 2, 2, 3]))):
                b = r.choice(online)
                self.later(r.uniform(2.5, 9) + i * r.uniform(2, 6), "general", b["id"], self._fmt(r.choice(lines), b))
        elif channel == "party":
            if not self.party:
                raise ValueError("You're not in a party.")
            self.post(channel, 0, self._me(), text)
            b = self.sim.bots[r.choice(self.party)]
            lines = next((ls for pat, ls in REPLY[:1] + REPLY[2:4] if re.search(pat, low)), WHISPER["default"])
            self.later(r.uniform(2, 7), "party", b["id"], self._fmt(r.choice(lines), b))
        elif channel.startswith("w:"):
            bid = int(channel[2:])
            b = self.sim.bots.get(bid)
            row = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (bid,)).fetchone()
            if not b or not row or row["state"] != "friend":
                raise ValueError("You can only whisper friends.")
            self.post(channel, 0, self._me(), text)
            st = self.state_of(bid)
            if st == "offline":
                pass                                    # they see it when they are on; no answer now
            elif re.search(WHISPER_PLAY, low):
                kind = "play_busy" if st == "game" else "play_yes"
                self.later(r.uniform(2, 8), channel, bid, self._fmt(r.choice(WHISPER[kind]), b, mins=self._mins_left(bid)))
            else:
                kind = "greet" if re.search(REPLY[0][0], low) else "default"
                self.later(r.uniform(2, 9), channel, bid, self._fmt(r.choice(WHISPER[kind]), b))
        else:
            raise ValueError("Unknown channel.")
        self.db.commit()

    def chat_view(self, channel, after=0):
        rows = self.db.execute("SELECT id, ts, sender, name, text FROM chat WHERE channel=? AND id>? ORDER BY id DESC LIMIT 120", (channel, int(after or 0))).fetchall()
        return [dict(r) for r in reversed(rows)]

    def threads(self):
        """Whisper threads, newest first, with how many lines came in since you last looked."""
        seen = self.L.kv("chat_seen") or {}
        out = []
        for row in self.db.execute("SELECT channel, MAX(id) last, MAX(ts) ts FROM chat WHERE channel LIKE 'w:%' GROUP BY channel ORDER BY last DESC").fetchall():
            bid = int(row["channel"][2:])
            b = self.sim.bots.get(bid)
            if b:
                unread = self.db.execute("SELECT COUNT(*) FROM chat WHERE channel=? AND id>? AND sender!=0", (row["channel"], seen.get(row["channel"], 0))).fetchone()[0]
                out.append(dict(channel=row["channel"], id=bid, name=b["name"], ts=row["ts"], unread=unread, state=self.state_of(bid)))
        return out

    def mark_seen(self, channel):
        row = self.db.execute("SELECT MAX(id) FROM chat WHERE channel=?", (channel,)).fetchone()
        seen = self.L.kv("chat_seen") or {}
        seen[channel] = row[0] or 0
        self.L.set_kv("chat_seen", seen)

    def unread(self):
        seen = self.L.kv("chat_seen") or {}
        n = sum(t["unread"] for t in self.threads())
        n += self.db.execute("SELECT COUNT(*) FROM friends WHERE state='incoming'").fetchone()[0]
        if self.party:
            n += self.db.execute("SELECT COUNT(*) FROM chat WHERE channel='party' AND id>? AND sender!=0", (seen.get("party", 0),)).fetchone()[0]
        return n

    # ------------------------------------------------------------------ friends
    def request(self, bid):
        b = self.sim.bots.get(int(bid))
        if not b:
            raise ValueError("Player not found.")
        row = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (b["id"],)).fetchone()
        if row and row["state"] == "incoming":
            return self.answer(b["id"], True)
        if not row:
            self.db.execute("INSERT INTO friends VALUES (?,?,?,?)", (b["id"], "outgoing", time.time(), ""))
            self.db.commit()

    def answer(self, bid, accept):
        bid = int(bid)
        b = self.sim.bots.get(bid)
        if accept and b:
            self.db.execute("UPDATE friends SET state='friend', ts=? WHERE bot_id=? AND state='incoming'", (time.time(), bid))
            self.later(self.rng.uniform(3, 10), "w:%d" % bid, bid, self._fmt(self.rng.choice(["o/", "nice, queue sometime", "added, gl in your games", "yo"]), b))
        else:
            self.db.execute("DELETE FROM friends WHERE bot_id=? AND state='incoming'", (bid,))
        self.db.commit()

    def remove(self, bid):
        self._leave(int(bid))
        self.db.execute("DELETE FROM friends WHERE bot_id=?", (int(bid),))
        self.db.commit()

    def incoming(self, b, note):
        if not self.db.execute("SELECT 1 FROM friends WHERE bot_id=?", (b["id"],)).fetchone():
            self.db.execute("INSERT INTO friends VALUES (?,?,?,?)", (b["id"], "incoming", time.time(), note))

    def friends_view(self):
        rows = self.db.execute("SELECT * FROM friends ORDER BY ts DESC").fetchall()
        out = dict(friends=[], incoming=[], outgoing=[], party=[], max_party=MAX_PARTY)
        order = {"party": 0, "online": 1, "game": 2, "offline": 3}
        for row in rows:
            b = self.sim.bots.get(row["bot_id"])
            if not b:
                continue
            item = dict(self.L._row(b), state=self.state_of(b["id"]), note=row["note"], since=row["ts"], mins=self._mins_left(b["id"]))
            out[{"friend": "friends", "incoming": "incoming", "outgoing": "outgoing"}[row["state"]]].append(item)
        out["friends"].sort(key=lambda x: (order[x["state"]], x["name"].lower()))
        out["party"] = [dict(self.L._row(self.sim.bots[i]), state="party") for i in self.party]
        return out

    # ------------------------------------------------------------------ party
    def _save_party(self):
        self.L.set_kv("party", self.party)
        self.L.set_kv("party_touch", time.time())

    def _leave(self, bid):
        if bid in self.party:
            self.party.remove(bid)
            self._save_party()

    def invite(self, bid):
        bid = int(bid)
        b = self.sim.bots.get(bid)
        row = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (bid,)).fetchone()
        if not b or not row or row["state"] != "friend":
            raise ValueError("You can only invite friends.")
        if bid in self.party:
            return
        if len(self.party) >= MAX_PARTY:
            raise ValueError("Your party is full.")
        st, ch = self.state_of(bid), "w:%d" % bid
        if st == "offline":
            raise ValueError("%s is offline." % b["name"])
        if st == "game":
            self.post(ch, bid, b["name"], self._fmt(self.rng.choice(PARTY["busy"]), b, mins=self._mins_left(bid)))
        elif (bid * 7 + int(time.time() // 3600)) % 12 == 0:
            self.post(ch, bid, b["name"], self.rng.choice(PARTY["no"]))
        else:
            self.party.append(bid)
            self._save_party()
            self.sim.sessions[bid] = max(self.sim.sessions.get(bid, 0), time.time() + 3 * 3600)      # they stay on while in your party
            self.sim.ready.pop(bid, None)
            self.post("party", bid, b["name"], self._fmt(self.rng.choice(PARTY["join"]), b))
        self.db.commit()

    def kick(self, bid):
        self._leave(int(bid))

    def hold(self):
        """Bots that must not queue for ladder games: they are waiting in your party."""
        return list(self.party)

    # ------------------------------------------------------------------ around your games
    def on_found(self):
        if self.party:
            self.L.set_kv("party_touch", time.time())
            b = self.sim.bots[self.rng.choice(self.party)]
            self.later(self.rng.uniform(1, 5), "party", b["id"], self.rng.choice(PARTY["found"]))

    def after_match(self, c, won, me):
        """Party talk, and now and then someone from the game sends a friend request."""
        from .ladder import hero_name
        r = self.rng
        hero = hero_name((me or {}).get("hero") or "")
        for bid in self.party:
            if r.random() < 0.7:
                self.later(r.uniform(3, 15), "party", bid, self._fmt(r.choice(PARTY["win" if won else "loss"]), self.sim.bots[bid], hero=hero))
        self.L.set_kv("party_touch", time.time())
        good = (me or {}).get("k", 0) + (me or {}).get("a", 0) >= 2 * max(1, (me or {}).get("d", 1))
        pool = [(b, 0.22 if won and good else 0.08) for b in c["team"] if b["id"] not in self.party] + [(b, 0.07 if good else 0.02) for b in c["enemy"]]
        for b, chance in pool:
            live = self.sim.bots.get(b["id"])
            if live and r.random() < chance:
                self.incoming(live, self._fmt(r.choice(REQUEST_NOTE), live, hero=hero))
                break
        self.db.commit()
