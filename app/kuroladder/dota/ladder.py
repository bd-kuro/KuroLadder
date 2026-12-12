"""The Dota 2 ladder (solo): your profile and medal, named bot players, matchmaking, the game flow and rating.

One game: Find match picks 4 named bot teammates and 5 named bot opponents near your MMR, with their heroes.
Start writes that lineup into Open Hyper AI's Customize file, installs our pinned bot script if needed, writes the
live-stats config and opens Dota. You make the Local Host lobby. The replay Dota saves decides the result.
Saved in dota.db next to the StarCraft II ladder; nothing here touches the StarCraft II side.
"""

import json
import os
import random
import secrets
import sqlite3
import threading
import time

from ..core import data_dir
from ..roster import make_name
from . import SCRIPT_VERSION, setup, watch

HERE = os.path.dirname(os.path.abspath(__file__))
HEROES = json.load(open(os.path.join(HERE, "heroes.json"), encoding="utf-8"))
GSI_PORT = 47816
PLACEMENTS = 5
ROSTER_SIZE = 400

# Dota's medals. The first seven have 5 stars each; Immortal has none.
MEDALS = [("herald", "Herald", 0), ("guardian", "Guardian", 770), ("crusader", "Crusader", 1540), ("archon", "Archon", 2310),
          ("legend", "Legend", 3080), ("ancient", "Ancient", 3850), ("divine", "Divine", 4620), ("immortal", "Immortal", 5620)]
ROLES = {1: "Carry", 2: "Mid", 3: "Offlane", 4: "Soft support", 5: "Hard support"}
START = {"new": 900, "some": 1800, "experienced": 3000}
HABITS = ["farms the jungle all game", "dives towers too early", "buys wards every time", "flames after first blood",
          "always says glhf", "never buys a TP scroll", "rotates for every rune", "goes Roshan at the worst time",
          "chases kills into fog", "splits a lane and never groups", "silent, all business", "spams the chat wheel",
          "pings everything", "plays safe to a fault", "tilts after two deaths", "carries a smoke at all times"]
HERO_NAMES = {"skeleton_king": "Wraith King", "wisp": "Io", "nevermore": "Shadow Fiend", "zuus": "Zeus",
              "obsidian_destroyer": "Outworld Destroyer", "furion": "Nature's Prophet", "magnataur": "Magnus",
              "rattletrap": "Clockwerk", "shredder": "Timbersaw", "windrunner": "Windranger", "life_stealer": "Lifestealer",
              "queenofpain": "Queen of Pain", "vengefulspirit": "Vengeful Spirit", "doom_bringer": "Doom",
              "abyssal_underlord": "Underlord", "centaur": "Centaur Warrunner", "treant": "Treant Protector",
              "necrolyte": "Necrophos", "antimage": "Anti-Mage", "keeper_of_the_light": "Keeper of the Light",
              "drow_ranger": "Drow Ranger", "skywrath_mage": "Skywrath Mage", "nyx_assassin": "Nyx Assassin",
              "ogre_magi": "Ogre Magi", "dark_seer": "Dark Seer", "monkey_king": "Monkey King", "faceless_void": "Faceless Void",
              "phantom_assassin": "Phantom Assassin", "templar_assassin": "Templar Assassin", "storm_spirit": "Storm Spirit",
              "ember_spirit": "Ember Spirit", "earth_spirit": "Earth Spirit", "void_spirit": "Void Spirit"}


def hero_name(npc):
    if not npc:
        return "?"
    k = npc.replace("npc_dota_hero_", "")
    return HERO_NAMES.get(k) or " ".join(w.capitalize() for w in k.split("_"))


def medal_of(mmr):
    """(key, name, stars): stars 1-5, 0 for Immortal."""
    mmr = max(0, mmr or 0)
    for i in range(len(MEDALS) - 1, -1, -1):
        key, name, lo = MEDALS[i]
        if mmr >= lo:
            if key == "immortal":
                return key, name, 0
            hi = MEDALS[i + 1][2]
            return key, name, min(5, 1 + int((mmr - lo) * 5 // (hi - lo)))
    return MEDALS[0][0], MEDALS[0][1], 1


def medal_label(mmr):
    key, name, stars = medal_of(mmr)
    return name if not stars else "%s %d" % (name, stars)


def expected(a, b):
    return 1.0 / (1.0 + 10 ** ((b - a) / 1000.0))      # Dota-sized scale: 1000 MMR apart = about 91%


def lobby_difficulty(mmr):
    """Valve's bot difficulty to pick in the lobby for these opponents. Never Unfair (it gives bots bonus gold and XP)."""
    # First real game (11 Dec): on Easy, enemy cores had 2-16 last hits at 10 minutes, far below real Heralds.
    # Hard cores had 21-36 (Herald to low Archon). So Easy only for the very bottom, Hard from Crusader up.
    return "Easy" if mmr < 300 else "Medium" if mmr < 1540 else "Hard"


class DotaLadder:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "dota.db")
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS bots (id INTEGER PRIMARY KEY, name TEXT, mmr REAL, role INTEGER, pool TEXT, habit TEXT,
                                             wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS matches (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, status TEXT, outcome TEXT,
                mmr_before REAL, mmr_after REAL, delta REAL, placement INTEGER, duration REAL, hero TEXT, role INTEGER,
                lineup TEXT, result TEXT, reason TEXT);
        """)
        self.db.commit()
        if not self.db.execute("SELECT COUNT(*) FROM bots").fetchone()[0]:
            self._make_roster()
        self.current = None
        self.gsi = None
        self.dota_root = None
        self._poller = None
        self.reader_status = "checking"
        threading.Thread(target=self._check_reader, daemon=True).start()

    def _check_reader(self):
        try:
            import gem  # noqa: F401  (the replay reader; loading it once also makes the first result faster)
            self.reader_status = "ok"
        except Exception as e:
            self.reader_status = "missing: %s" % e

    # ------------------------------------------------------------------ storage
    def kv(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def set_kv(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))
        self.db.commit()

    def player(self):
        return self.kv("player", None)

    def _make_roster(self):
        rng = random.Random(570)
        used = set()
        rows = []
        for i in range(ROSTER_SIZE):
            mmr = min(6400, max(150, rng.gauss(2600, 1150)))
            role = 1 + i % 5
            name = make_name(rng, used, "gold")
            rows.append((i + 1, name, round(mmr), role, json.dumps(self._pool(rng, role)), rng.choice(HABITS)))
        self.db.executemany("INSERT INTO bots (id,name,mmr,role,pool,habit) VALUES (?,?,?,?,?,?)", rows)
        self.db.commit()

    @staticmethod
    def _pool(rng, role):
        good = [h for h, d in HEROES.items() if d["pos"][role - 1] >= 40 and not d["weak"] and h not in setup.BLOCKED_HEROES]
        rng.shuffle(good)
        return good[:4]

    # ------------------------------------------------------------------ profile
    def onboard(self, name, start):
        if start not in START:
            raise ValueError("Pick how much Dota you have played.")
        name = (str(name or "").strip() or "Player")[:24]
        p = self.player() or {}
        p.update(name=name, mmr=float(START[start]), games=0, wins=0, losses=0, placements_left=PLACEMENTS, streak=0, peak=None,
                 role=p.get("role", 2))
        self.set_kv("player", p)
        return self.view()

    def set_role(self, role):
        p = self.player()
        if not p:
            raise ValueError("Set up your Dota profile first.")
        role = int(role)
        if role not in ROLES:
            raise ValueError("Unknown role.")
        p["role"] = role
        self.set_kv("player", p)
        return self.view()

    # ------------------------------------------------------------------ Dota on this PC
    def find_dota(self):
        if not self.dota_root or not os.path.isdir(self.dota_root):
            self.dota_root = setup.find_dota(self.kv("dota_path", "") or "")
        return self.dota_root

    def dota_status(self):
        root = self.find_dota()
        if not root:
            return dict(found=False)
        p = setup.paths(root)
        return dict(found=True, path=root, script=setup.installed_version(p), script_wanted=SCRIPT_VERSION, reader=self.reader_status,
                    replays=os.path.isdir(os.path.join(p["game"], "replays")))

    # ------------------------------------------------------------------ matchmaking
    def _bots_near(self, mmr, role, n, exclude, rng):
        rows = self.db.execute("SELECT * FROM bots WHERE role=? ORDER BY ABS(mmr-?) LIMIT ?", (role, mmr, 12 + n)).fetchall()
        rows = [r for r in rows if r["id"] not in exclude]
        rng.shuffle(rows)
        rows.sort(key=lambda r: abs(r["mmr"] - mmr) // 150)
        return rows[:n]

    def find_match(self):
        with self.lock:
            p = self.player()
            if not p:
                raise ValueError("Set up your Dota profile first.")
            if self.current and self.current["phase"] in ("found", "launching", "playing"):
                return self.current_view()
            if not self.find_dota():
                raise ValueError("Dota 2 was not found on this PC.")
            rng = random.Random()
            mmr = p["mmr"]
            used, heroes = set(), set()
            team, enemy = [], []

            def pick(role, side):
                b = self._bots_near(mmr + rng.gauss(0, 120), role, 1, used, rng)[0]
                used.add(b["id"])
                pool = [h for h in json.loads(b["pool"]) if h not in heroes] or \
                       [h for h, d in HEROES.items() if d["pos"][role - 1] >= 30 and not d["weak"] and h not in heroes and h not in setup.BLOCKED_HEROES]
                hero = rng.choice(pool)
                heroes.add(hero)
                side.append(dict(id=b["id"], name=b["name"], mmr=b["mmr"], role=role, hero=hero, habit=b["habit"]))
            for role in sorted(ROLES):
                if role != p.get("role", 2):
                    pick(role, team)
            for role in sorted(ROLES):
                pick(role, enemy)
            avg_enemy = sum(b["mmr"] for b in enemy) / 5
            self.current = dict(phase="found", lineup_id="KL-" + secrets.token_hex(4), ts=time.time(), team=team, enemy=enemy,
                                my_role=p.get("role", 2), avg_team=(sum(b["mmr"] for b in team) + mmr) / 5, avg_enemy=avg_enemy,
                                difficulty=lobby_difficulty(avg_enemy), placement=p.get("placements_left", 0) > 0)
            return self.current_view()

    def cancel(self):
        with self.lock:
            c = self.current
            if c and c["phase"] == "playing":
                raise ValueError("The game is running. Finish it in Dota; leaving counts as a loss.")
            self.current = None
            return None

    def dismiss(self):
        with self.lock:
            if self.current and self.current["phase"] in ("done", "void"):
                self.current = None
            return self.current_view()

    # ------------------------------------------------------------------ starting a game
    def start_gsi(self):
        if self.gsi is None:
            token = self.kv("gsi_token") or setup.new_token()
            self.set_kv("gsi_token", token)
            self.gsi = watch.GsiServer(GSI_PORT, token).start()
        return self.gsi

    def launch(self, open_dota=True):
        with self.lock:
            c = self.current
            if not c or c["phase"] not in ("found", "launching"):
                raise ValueError("Find a match first.")
            root = self.find_dota()
            if not root:
                raise ValueError("Dota 2 was not found on this PC.")
            g = self.start_gsi()
            g.reset()
            p = setup.paths(root)
            installed = setup.install_script(p)
            setup.write_gsi_config(p, GSI_PORT, g.token)
            setup.write_lineup(p, c["lineup_id"], [b["name"] for b in c["team"]], [b["name"] for b in c["enemy"]],
                               [b["hero"] for b in c["team"]], [b["hero"] for b in c["enemy"]],
                               skill=dict([(b["hero"], b["mmr"]) for b in c["team"] + c["enemy"]],
                                          radiant=c["avg_team"], dire=c["avg_enemy"]))
            c["match"] = watch.Match(c["lineup_id"], "radiant", os.path.join(p["game"], "replays"), started_after=time.time() - 5,
                                     expected_heroes={"radiant": [b["hero"] for b in c["team"]], "dire": [b["hero"] for b in c["enemy"]]},
                                     gsi=g)
            c["phase"], c["launched"], c["installed"] = "launching", time.time(), installed
            if open_dota:
                try:
                    os.startfile(setup.launch_url())       # Windows: Steam starts Dota with live stats on
                except Exception:
                    pass
            self._start_poller()
            return self.current_view()

    def _start_poller(self):
        if self._poller and self._poller.is_alive():
            return

        def loop():
            while True:
                time.sleep(2)
                try:
                    with self.lock:
                        c = self.current
                        if not c or c["phase"] not in ("launching", "playing"):
                            return
                        self.poll()
                except Exception:
                    pass
        self._poller = threading.Thread(target=loop, daemon=True)
        self._poller.start()

    def poll(self):
        with self.lock:
            c = self.current
            if not c or c["phase"] not in ("launching", "playing"):
                return
            m = c["match"]
            st = m.step()
            if st == "running" or (self.gsi and self.gsi.seen_running):
                c["phase"] = "playing"
            if st in ("done", "void", "abandoned"):
                c["result_id"] = self._record(c, m)
                c["phase"] = "done" if st in ("done", "abandoned") else "void"
                c["reason"] = m.reason

    # ------------------------------------------------------------------ results
    def _my_stats(self, players, c):
        planned = {b["hero"] for b in c["team"]}
        rad = [x for x in players if x.get("team") == "radiant"]
        mine = [x for x in rad if x.get("name")] or [x for x in rad if x.get("hero") not in planned]
        return mine[0] if mine else {}

    def _record(self, c, m):
        p = self.player()
        r = m.result()
        status = r["status"]
        won = r["won"] if status == "done" else (False if status == "abandoned" else None)
        me = self._my_stats(r["players"], c)
        before = p["mmr"]
        delta = 0.0
        placement = p.get("placements_left", 0) > 0
        if won is not None:
            games = p.get("games", 0)
            k = 180 if placement else 50 if games < 20 else 30
            delta = round(k * ((1.0 if won else 0.0) - expected(c["avg_team"], c["avg_enemy"])), 1)
            p["mmr"] = max(0.0, before + delta)
            p["games"] = games + 1
            p["wins" if won else "losses"] = p.get("wins" if won else "losses", 0) + 1
            p["streak"] = (max(0, p.get("streak", 0)) + 1) if won else (min(0, p.get("streak", 0)) - 1)
            if placement:
                p["placements_left"] = p["placements_left"] - 1
            if not p.get("placements_left"):
                p["peak"] = max(p.get("peak") or 0, p["mmr"])
            self.set_kv("player", p)
            for b in c["team"] + c["enemy"]:
                b_won = won if b in c["team"] else not won
                self.db.execute("UPDATE bots SET wins=wins+?, losses=losses+? WHERE id=?", (int(b_won), int(not b_won), b["id"]))
        outcome = "void" if won is None else ("win" if won else "loss")
        lineup = {k: c[k] for k in ("lineup_id", "team", "enemy", "my_role", "avg_team", "avg_enemy", "difficulty")}
        cur = self.db.execute("INSERT INTO matches (ts,status,outcome,mmr_before,mmr_after,delta,placement,duration,hero,role,lineup,result,reason) "
                              "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              (time.time(), status, outcome, before, p["mmr"], delta, int(placement), r.get("duration_s"),
                               me.get("hero") or (r.get("me") or {}).get("hero"), c["my_role"], json.dumps(lineup),
                               json.dumps(dict(players=r["players"], me=r.get("me"), replay=r.get("replay"), dota_version=r.get("dota_version"))),
                               r.get("reason") or ""))
        self.db.commit()
        return cur.lastrowid

    # ------------------------------------------------------------------ views
    def profile_view(self):
        p = self.player()
        if not p:
            return dict(onboarded=False)
        ranked = not p.get("placements_left")
        key, name, stars = medal_of(p["mmr"])
        return dict(onboarded=True, name=p["name"], ranked=ranked, mmr=round(p["mmr"]) if ranked else None,
                    medal=key if ranked else "uncalibrated", medal_name=medal_label(p["mmr"]) if ranked else "Uncalibrated",
                    stars=stars if ranked else 0, placements_left=p.get("placements_left", 0), placements_total=PLACEMENTS,
                    wins=p.get("wins", 0), losses=p.get("losses", 0), streak=p.get("streak", 0),
                    peak=round(p["peak"]) if p.get("peak") else None, role=p.get("role", 2), role_name=ROLES[p.get("role", 2)])

    def _side_view(self, side):
        return [dict(id=b["id"], name=b["name"], medal=medal_label(b["mmr"]), medal_key=medal_of(b["mmr"])[0], role=b["role"],
                     role_name=ROLES[b["role"]], hero=b["hero"], hero_name=hero_name(b["hero"]), habit=b["habit"]) for b in side]

    def current_view(self):
        c = self.current
        if not c:
            return None
        out = dict(phase=c["phase"], lineup_id=c["lineup_id"], team=self._side_view(c["team"]), enemy=self._side_view(c["enemy"]),
                   my_role=c["my_role"], my_role_name=ROLES[c["my_role"]], difficulty=c["difficulty"], placement=c["placement"],
                   avg_enemy=medal_label(c["avg_enemy"]), result_id=c.get("result_id"), reason=c.get("reason", ""),
                   installed=c.get("installed"))
        if self.gsi and c["phase"] in ("launching", "playing"):
            with self.gsi.lock:
                out["live"] = dict(state=self.gsi.state, me=dict(self.gsi.player), seen=self.gsi.last_at > 0,
                                   clock=((self.gsi.last or {}).get("map") or {}).get("clock_time"))
        return out

    def matches(self, limit=30):
        rows = self.db.execute("SELECT id,ts,status,outcome,delta,placement,duration,hero,role,mmr_after FROM matches ORDER BY id DESC LIMIT ?",
                               (limit,)).fetchall()
        return [dict(r, hero_name=hero_name(r["hero"]), role_name=ROLES.get(r["role"], "")) for r in rows]

    def match(self, mid):
        r = self.db.execute("SELECT * FROM matches WHERE id=?", (int(mid),)).fetchone()
        if not r:
            return None
        lineup, res = json.loads(r["lineup"]), json.loads(r["result"])
        names = {}
        for b in lineup["team"]:
            names[("radiant", b["hero"])] = (b["name"], medal_label(b["mmr"]))
        for b in lineup["enemy"]:
            names[("dire", b["hero"])] = (b["name"], medal_label(b["mmr"]))
        p = self.player() or {}
        players = []
        for x in res.get("players") or []:
            nm, md = names.get((x.get("team"), x.get("hero")), (None, None))
            mine = x.get("hero") == r["hero"] and x.get("team") == "radiant"
            players.append(dict(x, hero_name=hero_name(x.get("hero")), player=(p.get("name") if mine else nm) or x.get("name") or "Bot",
                                medal=md, me=mine))
        return dict(id=r["id"], ts=r["ts"], status=r["status"], outcome=r["outcome"], delta=r["delta"], placement=bool(r["placement"]),
                    mmr_before=r["mmr_before"], mmr_after=r["mmr_after"], duration=r["duration"], hero=r["hero"], hero_name=hero_name(r["hero"]),
                    role_name=ROLES.get(r["role"], ""), reason=r["reason"], players=players, difficulty=lineup.get("difficulty"),
                    replay=res.get("replay"), medal_after=medal_label(r["mmr_after"]))

    def view(self):
        return dict(profile=self.profile_view(), dota=self.dota_status(), current=self.current_view(), recent=self.matches(10),
                    roles=ROLES, start_options=[["new", "Brand new to Dota"], ["some", "Played a little"], ["experienced", "Played a lot"]])
