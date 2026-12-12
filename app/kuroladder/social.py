"""Chat, friends, whispers and party, for whichever game's ladder. Everyone else is one of that ladder's bots: what
they say is picked from written lines by their mood, record and habit. It is scripted chatter, not a language model,
it is kept on this PC only, and nothing is sent anywhere.

Channels: "general", "party", and "w:<bot id>" for a whisper thread."""

import random
import re
import sqlite3
import time

class _Rows:
    """What a query gave back, already read (so nothing is left open on the connection)."""

    def __init__(self, cur):
        self.rows = cur.fetchall() if cur.description else []
        self.lastrowid = cur.lastrowid

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class DB:
    """One SQLite connection shared by the app's request threads and the ladder's own clock: one call at a time."""

    def __init__(self, path, lock):
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.lock = lock

    def execute(self, sql, args=()):
        with self.lock:
            return _Rows(self.con.execute(sql, args))

    def executemany(self, sql, rows):
        with self.lock:
            self.con.executemany(sql, rows)

    def executescript(self, sql):
        with self.lock:
            self.con.executescript(sql)

    def commit(self):
        with self.lock:
            self.con.commit()

    def close(self):
        with self.lock:
            self.con.close()


KEEP = 400                    # messages kept per channel
MAX_PARTY = 4


class SocialBase:
    """Game-independent part. A game gives: bots (dict by id), online_ids, busy_ids, is_ranked(b), mins_left(id),
    row(b), fields(b), me(), top_name(), kv/set_kv, keep_online(id), and its own lines (GENERAL, REPLY, ...)."""
    MAX_PARTY = MAX_PARTY

    def __init__(self, db):
        self.db = db
        self.rng = random.Random()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS chat (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, channel TEXT, sender INTEGER, name TEXT, text TEXT);
            CREATE INDEX IF NOT EXISTS chat_ch ON chat (channel, id);
            CREATE TABLE IF NOT EXISTS friends (bot_id INTEGER PRIMARY KEY, state TEXT, ts REAL, note TEXT);
        """)
        self.db.commit()
        self.queue = []            # [due, channel, bot_id, text]: things bots are about to say
        self.party = [i for i in (self.kv("party") or []) if i in self.bots]
        self.last = time.time()
        self.next_general = 0.0

    # ------------------------------------------------------------------ helpers
    def _fmt(self, text, b=None, **kw):
        b = b or {}
        me = self.me()
        rec = (b.get("recent") or [[0, 0, 0, "", 0]])[0]
        d = dict(me=me["name"], delta=abs(round(rec[2])) or 25, streak=abs(b.get("streak", 0)) or 2, deaths=self.rng.randint(5, 9),
                 games=b.get("wins", 0) + b.get("losses", 0), top=self.top_name(), medal_me=me["label"], role_me=me["role"], mins=5)
        d.update(self.fields(b))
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
        return [self.bots[i] for i in self.online_ids if i in self.bots]

    def _mins_left(self, bid):
        return self.mins_left(bid)

    def state_of(self, bid):
        return "party" if bid in self.party else "game" if bid in self.busy_ids else "online" if bid in self.online_ids else "offline"

    # ------------------------------------------------------------------ the clock
    def general_line(self, b):
        streak, rec = b.get("streak", 0), b.get("recent") or []
        if rec and time.time() - rec[0][0] < 1200 and self.rng.random() < 0.6:
            kind = "win" if rec[0][1] else "loss"
        elif not rec and abs(streak) >= 2 and self.rng.random() < 0.35:
            kind = "win" if streak > 0 else "loss"
        elif streak <= -3 and self.rng.random() < 0.5:
            kind = "tilted"
        else:
            kind = self.rng.choice(["banter", "banter", "banter", "lfg"])
        return self._fmt(self.rng.choice(self.GENERAL[kind]), b)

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
            b = self.bots.get(bid)
            if b:
                self.post(channel, bid, b["name"], text)
        for row in self.db.execute("SELECT bot_id, state, ts FROM friends").fetchall():
            b = self.bots.get(row["bot_id"])
            if not b:
                continue
            if row["state"] == "outgoing" and now - row["ts"] > 15 + (b["id"] * 37) % 150:          # they answer your request
                if (b["id"] * 13) % 10 < 9:
                    self.db.execute("UPDATE friends SET state='friend', ts=? WHERE bot_id=?", (now, b["id"]))
                    self.post("w:%d" % b["id"], b["id"], b["name"], self._fmt(r.choice(["added", "hey, thanks for the add", "yo", "sup, down to queue sometime"]), b))
                else:
                    self.db.execute("DELETE FROM friends WHERE bot_id=?", (b["id"],))
            elif row["state"] == "friend" and b["id"] in self.online_ids and b["id"] not in self.party and r.random() < gap / 5400.0:
                self.post("w:%d" % b["id"], b["id"], b["name"], self._fmt(r.choice(self.WHISPER["open"]), b))  # a friend says something now and then
        # party members drift off after a long time with no game
        idle = now - (self.kv("party_touch") or now)
        if self.party and idle > 3600 and r.random() < gap / 900.0:
            bid = r.choice(self.party)
            self.post("party", bid, self.bots[bid]["name"], r.choice(self.PARTY["leave"]))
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
            self.post(channel, 0, self.me()["name"], text)
            online = self._online()
            lines = next((ls for pat, ls in self.REPLY if re.search(pat, low)), self.REPLY_DEFAULT)
            for i in range(min(len(online), r.choice([1, 1, 2, 2, 3]))):
                b = r.choice(online)
                self.later(r.uniform(2.5, 9) + i * r.uniform(2, 6), "general", b["id"], self._fmt(r.choice(lines), b))
        elif channel == "party":
            if not self.party:
                raise ValueError("You're not in a party.")
            self.post(channel, 0, self.me()["name"], text)
            b = self.bots[r.choice(self.party)]
            lines = next((ls for pat, ls in self.REPLY[:1] + self.REPLY[2:4] if re.search(pat, low)), self.WHISPER["default"])
            self.later(r.uniform(2, 7), "party", b["id"], self._fmt(r.choice(lines), b))
        elif channel.startswith("w:"):
            bid = int(channel[2:])
            b = self.bots.get(bid)
            row = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (bid,)).fetchone()
            if not b or not row or row["state"] != "friend":
                raise ValueError("You can only whisper friends.")
            self.post(channel, 0, self.me()["name"], text)
            st = self.state_of(bid)
            if st == "offline":
                pass                                    # they see it when they are on; no answer now
            elif re.search(self.WHISPER_PLAY, low):
                kind = "play_busy" if st == "game" else "play_yes"
                self.later(r.uniform(2, 8), channel, bid, self._fmt(r.choice(self.WHISPER[kind]), b, mins=self._mins_left(bid)))
            else:
                kind = "greet" if re.search(self.REPLY[0][0], low) else "default"
                self.later(r.uniform(2, 9), channel, bid, self._fmt(r.choice(self.WHISPER[kind]), b))
        else:
            raise ValueError("Unknown channel.")
        self.db.commit()

    def chat_view(self, channel, after=0):
        rows = self.db.execute("SELECT id, ts, sender, name, text FROM chat WHERE channel=? AND id>? ORDER BY id DESC LIMIT 120", (channel, int(after or 0))).fetchall()
        return [dict(r) for r in reversed(rows)]

    def threads(self):
        """Whisper threads, newest first, with how many lines came in since you last looked."""
        seen = self.kv("chat_seen") or {}
        out = []
        for row in self.db.execute("SELECT channel, MAX(id) last, MAX(ts) ts FROM chat WHERE channel LIKE 'w:%' GROUP BY channel ORDER BY last DESC").fetchall():
            bid = int(row["channel"][2:])
            b = self.bots.get(bid)
            if b:
                unread = self.db.execute("SELECT COUNT(*) FROM chat WHERE channel=? AND id>? AND sender!=0", (row["channel"], seen.get(row["channel"], 0))).fetchone()[0]
                out.append(dict(channel=row["channel"], id=bid, name=b["name"], ts=row["ts"], unread=unread, state=self.state_of(bid)))
        return out

    def mark_seen(self, channel):
        row = self.db.execute("SELECT MAX(id) FROM chat WHERE channel=?", (channel,)).fetchone()
        seen = self.kv("chat_seen") or {}
        seen[channel] = row[0] or 0
        self.set_kv("chat_seen", seen)

    def unread(self):
        seen = self.kv("chat_seen") or {}
        n = sum(t["unread"] for t in self.threads())
        n += self.db.execute("SELECT COUNT(*) FROM friends WHERE state='incoming'").fetchone()[0]
        if self.party:
            n += self.db.execute("SELECT COUNT(*) FROM chat WHERE channel='party' AND id>? AND sender!=0", (seen.get("party", 0),)).fetchone()[0]
        return n

    # ------------------------------------------------------------------ friends
    def request(self, bid):
        b = self.bots.get(int(bid))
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
        b = self.bots.get(bid)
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
        out = dict(friends=[], incoming=[], outgoing=[], party=[], max_party=self.MAX_PARTY)
        order = {"party": 0, "online": 1, "game": 2, "offline": 3}
        for row in rows:
            b = self.bots.get(row["bot_id"])
            if not b:
                continue
            item = dict(self.row(b), state=self.state_of(b["id"]), note=row["note"], since=row["ts"], mins=self._mins_left(b["id"]))
            out[{"friend": "friends", "incoming": "incoming", "outgoing": "outgoing"}[row["state"]]].append(item)
        out["friends"].sort(key=lambda x: (order[x["state"]], x["name"].lower()))
        out["party"] = [dict(self.row(self.bots[i]), state="party") for i in self.party]
        return out

    # ------------------------------------------------------------------ party
    def _save_party(self):
        self.set_kv("party", self.party)
        self.set_kv("party_touch", time.time())

    def _leave(self, bid):
        if bid in self.party:
            self.party.remove(bid)
            self._save_party()

    def invite(self, bid):
        bid = int(bid)
        b = self.bots.get(bid)
        row = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (bid,)).fetchone()
        if not b or not row or row["state"] != "friend":
            raise ValueError("You can only invite friends.")
        if bid in self.party:
            return
        if len(self.party) >= self.MAX_PARTY:
            raise ValueError("Your party is full.")
        st, ch = self.state_of(bid), "w:%d" % bid
        if st == "offline":
            raise ValueError("%s is offline." % b["name"])
        if st == "game":
            self.post(ch, bid, b["name"], self._fmt(self.rng.choice(self.PARTY["busy"]), b, mins=self._mins_left(bid)))
        elif (bid * 7 + int(time.time() // 3600)) % 12 == 0:
            self.post(ch, bid, b["name"], self.rng.choice(self.PARTY["no"]))
        else:
            self.party.append(bid)
            self._save_party()
            self.keep_online(bid)                      # they stay on while in your party
            self.post("party", bid, b["name"], self._fmt(self.rng.choice(self.PARTY["join"]), b))
        self.db.commit()

    def kick(self, bid):
        self._leave(int(bid))

    def hold(self):
        """Bots that must not queue for ladder games: they are waiting in your party."""
        return list(self.party)

    # ------------------------------------------------------------------ around your games
    def on_found(self):
        if self.party:
            self.set_kv("party_touch", time.time())
            b = self.bots[self.rng.choice(self.party)]
            self.later(self.rng.uniform(1, 5), "party", b["id"], self.rng.choice(self.PARTY["found"]))

    def after_match(self, team, enemy, won, me, hero=""):
        """Party talk, and now and then someone from the game sends a friend request. team/enemy: lists of bot ids."""
        r = self.rng
        for bid in self.party:
            if r.random() < 0.7:
                self.later(r.uniform(3, 15), "party", bid, self._fmt(r.choice(self.PARTY["win" if won else "loss"]), self.bots[bid], hero=hero))
        self.set_kv("party_touch", time.time())
        good = (me or {}).get("k", 0) + (me or {}).get("a", 0) >= 2 * max(1, (me or {}).get("d", 1))
        pool = [(i, 0.22 if won and good else 0.08) for i in team if i not in self.party] + [(i, 0.07 if good else 0.02) for i in enemy]
        for bid, chance in pool:
            live = self.bots.get(bid)
            if live and r.random() < chance:
                self.incoming(live, self._fmt(r.choice(self.REQUEST_NOTE), live, hero=hero))
                break
        self.db.commit()
