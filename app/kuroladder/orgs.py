"""StarCraft II organizations. Eight orgs sign the circuit's players: two pros each on the main roster (the sixteen of
the Pro League) and two each in the academy (the best of the Challengers). They scout you too: once Challengers is
open to you an academy sends a trial offer, and if you make the Pro League the main roster calls you up.

A contract is a tag, a place on the roster page and teammates who know you. It never changes a rating or a bracket.
Everything here is kept by the app on this PC (also on the shared ladder: other people do not see your org)."""

import random
import time

ORGS = [("Aurora Protocol", "AUR"), ("Null Sector", "NUL"), ("Glasshouse", "GLS"), ("Tidal", "TDL"), ("Ember Line", "EMB"), ("Quiet Riot", "QRT"),
        ("Polar Nine", "PL9"), ("Second Sun", "2SN")]
SEATS = 2
OFFER_DAYS = 6


class Orgs:
    def __init__(self, ladder):
        self.L = ladder
        self.rng = random.Random()

    def state(self):
        s = self.L.store.get("orgs") or {}
        s.setdefault("main", {n: [] for n, _ in ORGS})
        s.setdefault("academy", {n: [] for n, _ in ORGS})
        s.setdefault("me", None)                 # dict(org, tier, since)
        s.setdefault("offer", None)              # dict(org, tier, ts, until, text)
        s.setdefault("asked", {})                # tier -> when they last asked
        return s

    def _bots(self):
        return {b["id"]: b for b in self.L.sim.bots.values() if b["id"] > 0 and not b.get("human")}

    def _fill(self, rosters, wanted, keep_me):
        """Keep whoever is still wanted, release the rest, sign the unsigned into free seats (weakest org first)."""
        wanted_set = set(wanted)
        for org in rosters:
            rosters[org] = [i for i in rosters[org] if i in wanted_set or (i == 0 and keep_me)]
        signed = {i for r in rosters.values() for i in r}
        free = [i for i in wanted if i not in signed]
        for i in free:
            org = min(rosters, key=lambda o: (len(rosters[o]), o))
            if len(rosters[org]) < SEATS:
                rosters[org].append(i)

    def tick(self):
        L, s = self.L, self.state()
        bots = self._bots()
        circ = L.circuit
        pros = [i for i in circ.t1() if i in bots]
        if not pros:                                     # the circuit has not started: the orgs sign the top of the ladder
            ranked = [b for b in L.sim.standings(None) if b["id"] in bots]
            pros = [b["id"] for b in ranked[:16]]
        pro_set = set(pros)
        try:
            key = (L.act_info(time.time()) or {}).get("key")
            rows = circ.standings(("challengers", "challengers_open"), key) if key else []
            chall = [r["pid"] for r in rows if r.get("pid") in bots and r["pid"] not in pro_set][:16]
        except Exception:
            chall = []
        if len(chall) < 16:                              # the rest of the academy seats go to the best non-pros on the ladder
            have = set(chall) | pro_set
            chall += [b["id"] for b in L.sim.standings(None) if b["id"] in bots and b["id"] not in have][:16 - len(chall)]
        me = s["me"]
        self._fill(s["main"], pros, bool(me and me["tier"] == "t1"))
        self._fill(s["academy"], chall, bool(me and me["tier"] == "t2"))
        # scouting
        now, tier = time.time(), circ.tier()
        if s["offer"] and s["offer"]["until"] < now:
            s["offer"] = None
        want = "t1" if tier == "t1" else "t2" if tier == "t2" else None
        if want and not s["offer"] and not (me and me["tier"] == want) and now - s["asked"].get(want, 0) > 14 * 86400:
            org = me["org"] if me and want == "t1" else self.rng.choice(ORGS)[0]
            text = ("%s are calling you up: you made the Pro League, and they want you on the main roster." % org) if want == "t1" else \
                   ("%s's academy has been watching your ladder games. Challengers is open to you now, and they want you on a trial." % org)
            s["offer"] = dict(org=org, tier=want, ts=now, until=now + OFFER_DAYS * 86400, text=text)
            s["asked"][want] = now
            try:
                circ._inbox(text + " Answer on the Orgs page.", now)
            except Exception:
                pass
        if me and me["tier"] == "t1" and tier != "t1":   # dropped out of the Pro League: back to the academy
            s["main"][me["org"]] = [i for i in s["main"][me["org"]] if i != 0]
            me["tier"] = "t2"
            s["academy"][me["org"]] = (s["academy"][me["org"]] + [0])[-SEATS - 1:]
        self.L.store.set("orgs", s)
        return s

    def answer(self, accept):
        with self.L.lock:
            s = self.tick()
            o = s["offer"]
            if not o:
                raise ValueError("There is no offer to answer.")
            if accept:
                self._drop(s)
                rost = s["main" if o["tier"] == "t1" else "academy"][o["org"]]
                if len(rost) >= SEATS:
                    rost.pop()                           # someone makes room
                rost.append(0)
                s["me"] = dict(org=o["org"], tier=o["tier"], since=time.time())
            s["offer"] = None
            self.L.store.set("orgs", s)
            return self.view()

    def _drop(self, s):
        for kind in ("main", "academy"):
            for org in s[kind]:
                s[kind][org] = [i for i in s[kind][org] if i != 0]
        s["me"] = None

    def leave(self):
        with self.L.lock:
            s = self.state()
            self._drop(s)
            self.L.store.set("orgs", s)
            return self.view()

    def tag(self):
        """Your org's tag, if you are signed (shown on your profile)."""
        me = self.state()["me"]
        return dict(ORGS).get(me["org"]) if me else None

    def view(self):
        from .core import league_label
        with self.L.lock:
            s = self.tick()
            bots, p = self._bots(), self.L.player()
            tags = dict(ORGS)

            def who(i):
                if i == 0:
                    return dict(id=0, name=p["name"], race=p.get("race"), league="you", me=True)
                b = bots.get(i)
                return dict(id=i, name=b["name"], race=b.get("race"), league=league_label(b["mmr"]) if self.L.sim.is_ranked(b) else "Unranked") if b else None
            orgs = [dict(name=n, tag=tags[n], main=[w for w in map(who, s["main"][n]) if w], academy=[w for w in map(who, s["academy"][n]) if w]) for n, _ in ORGS]
            me = s["me"]
            return dict(orgs=orgs, offer=s["offer"], me=dict(me, tag=tags[me["org"]]) if me else None, tier=self.L.circuit.tier(),
                        circuit_started=bool(self.L.circuit.t1()))
