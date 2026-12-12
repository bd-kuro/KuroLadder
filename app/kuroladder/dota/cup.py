"""Dota cups: an eight-team knockout you enter with a team (you, your party, and ladder players near your level
to fill it). Your own matches are real games, one game per round; the other matches are decided from the teams'
hidden skill, like every other bot game. Cup games do not move anyone's MMR."""

import json
import random
import time

from . import sim as dsim

ROUNDS = ["Quarterfinal", "Semifinal", "Final"]
PLACES = ["Top 8", "Top 4", "Finalist", "Champion"]
ADJ = ["Iron", "Pale", "Burning", "Silent", "Crimson", "Hollow", "Gilded", "Feral", "Midnight", "Broken", "Ashen", "Wild", "Northern", "Lucky", "Sleepless", "Velvet"]
NOUN = ["Lotus", "Couriers", "Wards", "Roshan Club", "Fountain", "Smoke", "Outpost", "Ancients", "Creep Wave", "Rapier", "Tormentors", "Buyback", "Runes", "Aegis", "Lanterns", "Stack"]


class Cups:
    def __init__(self, ladder):
        self.L = ladder
        ladder.db.executescript("CREATE TABLE IF NOT EXISTS cups (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, place INTEGER, data TEXT);")

    # ------------------------------------------------------------------ state
    def current(self):
        return self.L.kv("cup")

    def _save(self, cup):
        self.L.set_kv("cup", cup)

    def _team_skill(self, team):
        bots = self.L.sim.bots
        vals = [self.L.sim.play_skill(bots[i]) for i in team["bots"] if i in bots]
        if team.get("mine"):
            vals.append((self.L.player() or {}).get("mmr", dsim.START_MMR))
        return sum(vals) / max(1, len(vals))

    def enter(self):
        L = self.L
        with L.lock:
            p = L.player()
            if not p:
                raise ValueError("Set up your Dota profile first.")
            if self.current():
                raise ValueError("You're already in a cup.")
            if L.current and L.current["phase"] in ("found", "launching", "playing"):
                raise ValueError("Finish or cancel your current match first.")
            rng = random.Random()
            party = [i for i in L.social.hold() if i in L.sim.bots]
            centre = (p["mmr"] + sum(L.sim.bots[i]["mmr"] for i in party)) / (1 + len(party))
            used = set(party)

            def five(first_role_free=None, have=()):
                out = list(have)
                roles = [r for r in range(1, 6) if r != first_role_free]
                for role in roles[len(have):] if first_role_free else roles:
                    b = L._bots_near(centre + rng.gauss(0, 150), role, 1, used, rng)[0]
                    used.add(b["id"])
                    out.append(b["id"])
                return out
            mine = five(p.get("role", 2), party)
            names, teams = set(), [dict(name=(p["name"] + "'s team"), bots=mine, mine=True)]
            while len(teams) < 8:
                name = "%s %s" % (rng.choice(ADJ), rng.choice(NOUN))
                if name not in names:
                    names.add(name)
                    teams.append(dict(name=name, bots=five()))
            order = list(range(8))
            rng.shuffle(order)
            cup = dict(ts=time.time(), teams=teams, rounds=[[[order[i], order[i + 1], None] for i in range(0, 8, 2)]], round=0, done=False, place=None)
            self._save(cup)
            return self.view()

    def my_match(self, cup):
        for m in cup["rounds"][cup["round"]]:
            if 0 in m[:2] and m[2] is None:
                return m
        return None

    def play(self):
        """Find the match for your next cup game: your team against the team you drew."""
        L = self.L
        with L.lock:
            cup = self.current()
            if not cup or cup["done"]:
                raise ValueError("Enter a cup first.")
            m = self.my_match(cup)
            if not m:
                raise ValueError("No cup game is waiting.")
            opp = m[1] if m[0] == 0 else m[0]
            return L.find_match(fixed=dict(team=cup["teams"][0]["bots"], enemy=cup["teams"][opp]["bots"],
                                           cup=dict(round=cup["round"], round_name=ROUNDS[cup["round"]], opp=cup["teams"][opp]["name"])))

    def on_result(self, won):
        """Your cup game is over: finish the rest of the round, and either move on or go out."""
        cup = self.current()
        if not cup or cup["done"]:
            return
        rng = random.Random()
        rnd = cup["rounds"][cup["round"]]
        for m in rnd:
            if m[2] is None:
                if 0 in m[:2]:
                    m[2] = 0 if won else (m[1] if m[0] == 0 else m[0])
                else:
                    a, b = self._team_skill(cup["teams"][m[0]]), self._team_skill(cup["teams"][m[1]])
                    m[2] = m[0] if rng.random() < dsim.expected(a, b) else m[1]
        winners = [m[2] for m in rnd]
        if not won:
            cup.update(done=True, place=cup["round"])
            while len(winners) > 1:                      # the cup goes on without you
                nxt = []
                for i in range(0, len(winners), 2):
                    a, b = self._team_skill(cup["teams"][winners[i]]), self._team_skill(cup["teams"][winners[i + 1]])
                    nxt.append([winners[i], winners[i + 1], winners[i] if rng.random() < dsim.expected(a, b) else winners[i + 1]])
                cup["rounds"].append(nxt)
                winners = [m[2] for m in nxt]
        elif len(winners) == 1:
            cup.update(done=True, place=3)
        else:
            cup["rounds"].append([[winners[i], winners[i + 1], None] for i in range(0, len(winners), 2)])
            cup["round"] += 1
        if cup["done"]:
            cup["champion"] = winners[0]
            self.L.db.execute("INSERT INTO cups (ts, place, data) VALUES (?,?,?)", (time.time(), cup["place"], json.dumps(cup)))
            self.L.db.commit()
        self._save(cup)

    def leave(self):
        """Clear a finished cup (or give up one you are in: that counts as going out in this round)."""
        with self.L.lock:
            cup = self.current()
            if cup and not cup["done"]:
                self.on_result(False)
            self.L.set_kv("cup", None)
            return self.view()

    # ------------------------------------------------------------------ views
    def _bracket(self, cup):
        L = self.L
        from .ladder import medal_label

        def team(i):
            t = cup["teams"][i]
            bots = [L.sim.bots[b] for b in t["bots"] if b in L.sim.bots]
            return dict(i=i, name=t["name"], mine=bool(t.get("mine")), players=[dict(id=b["id"], name=b["name"], medal=medal_label(b["mmr"]) if L.sim.is_ranked(b) else "Uncalibrated") for b in bots])
        return dict(ts=cup["ts"], done=cup["done"], place=PLACES[cup["place"]] if cup["place"] is not None else None, round=cup["round"],
                    champion=cup["teams"][cup["champion"]]["name"] if cup.get("champion") is not None else None,
                    teams=[team(i) for i in range(8)],
                    rounds=[dict(name=ROUNDS[n], matches=[dict(a=m[0], b=m[1], winner=m[2]) for m in rnd]) for n, rnd in enumerate(cup["rounds"])])

    def view(self):
        L = self.L
        with L.lock:
            cup = self.current()
            hist = L.db.execute("SELECT id, ts, place FROM cups ORDER BY id DESC LIMIT 30").fetchall()
            out = dict(cup=self._bracket(cup) if cup else None, waiting=bool(cup and not cup["done"] and self.my_match(cup)),
                       history=[dict(id=h["id"], ts=h["ts"], place=PLACES[h["place"]]) for h in hist],
                       trophies=sum(1 for h in hist if h["place"] == 3), party=len(L.social.party), onboarded=bool(L.player()))
            return out
