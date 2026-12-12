"""Learn for Dota: a short course for someone new, with real numbers from ranked games at each medal
(dota/reference.json, read from replays) and how your own games compare."""

import json
import os

REF = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference.json"), encoding="utf-8"))
ORDER = ["herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal"]
NAMES = dict(herald="Herald", guardian="Guardian", crusader="Crusader", archon="Archon", legend="Legend", ancient="Ancient", divine="Divine", immortal="Immortal")
METRICS = [("lh10", "Last hits at 10:00", 1), ("gpm", "Gold per minute", 1), ("d_per10", "Deaths per 10 minutes", -1), ("k", "Kills", 1), ("a", "Assists", 1)]

LESSONS = [
    dict(id="goal", title="What you are trying to do",
         text=["Destroy the enemy Ancient, the big building in their base. Everything else is a way to get there: gold and experience make your hero stronger, towers and barracks are the doors you have to break.",
               "A game has three rough stages. Laning (0 to about 10 minutes): stay in your lane and collect gold. Mid game: your team starts taking towers and fighting over the map. Late game: one good fight decides who takes barracks and the Ancient.",
               "If you come from League: there is no jungler and no recall. You walk or carry a Town Portal Scroll, you can deny your own creeps, and dying costs you gold. Buyback (paying gold to respawn at once) is the late-game ace."]),
    dict(id="roles", title="The five positions",
         text=["Position 1, Carry: weak early, takes the safe lane and the most farm, wins the late game. Position 2, Mid: alone in the middle lane, levels fastest, makes plays from 6 to 20 minutes. Position 3, Offlane: the hard lane; durable, starts fights.",
               "Position 4, Soft support: roams, sets up kills, buys utility. Position 5, Hard support: stays with the carry early, buys wards, has the least gold on the team by design.",
               "You like mechanical heroes who can win the game alone: that is position 1 or 2. Position 2 is the closest thing to a League solo lane with kill pressure; position 1 is closer to a farming jungler who takes over late."]),
    dict(id="lasthit", title="Last hits are the whole early game", metric="lh10",
         text=["You only get gold for a creep if your hit is the one that kills it. In the first ten minutes this is most of your income, and it is the clearest difference between medals.",
               "Do not auto-attack the wave. Stand near the creeps, watch their health bars, and attack once when a creep is low enough to die to your hit. Hitting your own creeps when they are under half health (denying) takes gold and experience away from your lane opponent.",
               "Practice: Demo Hero (Heroes, pick a hero, Demo Hero) has a last-hit trainer. Ten minutes of that before playing is worth more than a game."]),
    dict(id="deaths", title="Dying is the most expensive thing you do", metric="d_per10",
         text=["A death gives the enemy gold and experience, costs you gold, and takes you off the map while your lane's creeps die without you. Players at every medal die about as often; the better ones make their deaths buy something.",
               "Three habits cut deaths fast. Carry a Town Portal Scroll at all times. Look at the minimap every few seconds: if you cannot see the enemy heroes, assume they are walking toward you. Do not chase a low-health hero into fog or past a tower."]),
    dict(id="farm", title="Farming after the lanes break up", metric="gpm",
         text=["After about ten minutes, good cores never stand still: clear the creep wave, walk into the nearest jungle camp, come back for the next wave. Waves arrive every 30 seconds, so there is always something to hit.",
               "Higher medals do not fight more than lower ones. They farm more between the fights. If nothing is happening on the map, you should be hitting creeps."]),
    dict(id="objectives", title="Turn fights into buildings",
         text=["Winning a fight is not the goal; what you take while the enemy is dead is. Two or more enemies dead: push the nearest tower. Four or five dead after 20 minutes: take Roshan or barracks.",
               "When your team is behind, do not fight five against five in the open. Defend under your towers, farm what is safe, and wait for a mistake."]),
    dict(id="vision", title="Wards and the minimap",
         text=["Observer Wards show an area for six minutes; Sentry Wards reveal invisible things and enemy wards. Supports buy them, but everyone should use the vision: a ward is only as good as the people looking at the minimap.",
               "As a core, the cheapest vision is counting. Five enemies exist. If you can see three and you are alone in a side lane, the other two are coming for you."]),
    dict(id="items", title="Items without memorizing the shop",
         text=["Use the in-game guide on the left of the shop: it lists what to buy in order and is fine for your first fifty games. Always finish boots early and always carry a Town Portal Scroll.",
               "Black King Bar (magic immunity for a few seconds) is the answer to most 'I got stunned and died' games on a core. If the enemy has three or more stuns or silences, it is your next big item."]),
]


def _pos(role):
    return str(role if role in (1, 2, 3, 4, 5) else 2)


def benchmarks(role):
    """One row per medal for this position: the numbers the lessons and the stats page show."""
    out = []
    for m in ORDER:
        d = REF["medals"].get(m)
        if d:
            out.append(dict(medal=m, name=NAMES[m], games=REF["games"].get(m, 0), duration=d["duration"], **d["pos"][_pos(role)]))
    return out


def view(stats, profile):
    """stats: DotaLadder.stats_view(); profile: profile_view()."""
    role = profile.get("role", 2) if profile.get("onboarded") else 2
    rows = benchmarks(role)
    a, games = stats.get("avg") or {}, stats.get("games", 0)
    if not games:
        a = {}
    mine = dict(lh10=a.get("lh10"), gpm=a.get("gpm"), k=a.get("k"), a=a.get("a"),
                d_per10=round(a["d"] * 600.0 / a["dur"], 2) if games and a.get("dur") else None)
    compare, focus = [], None
    for key, label, better in METRICS:
        v = mine.get(key)
        row = dict(key=key, label=label, you=v, medals=[dict(name=r["name"], v=r.get(key)) for r in rows], higher_is_better=better > 0)
        if v is not None and rows:
            # the medal whose typical player you are closest to on this number
            row["like"] = min(rows, key=lambda r: abs((r.get(key) or 0) - v))["name"]
        compare.append(row)
    if games and rows:
        base = rows[0]
        gaps = []
        if mine["lh10"] is not None and base.get("lh10"):
            gaps.append(((base["lh10"] - mine["lh10"]) / base["lh10"], "lasthit",
                         "Your last hits at 10:00 average %s; a typical %s in your position has %s. This is the fastest thing to fix." % (mine["lh10"], base["name"], base["lh10"])))
        if mine["d_per10"] is not None and base.get("d_per10"):
            gaps.append(((mine["d_per10"] - base["d_per10"]) / base["d_per10"], "deaths",
                         "You die %s times per 10 minutes; a typical %s dies %s." % (mine["d_per10"], base["name"], base["d_per10"])))
        if mine["gpm"] is not None and base.get("gpm"):
            gaps.append(((base["gpm"] - mine["gpm"]) / base["gpm"], "farm",
                         "Your gold per minute is %s; a typical %s in your position makes %s." % (mine["gpm"], base["name"], base["gpm"])))
        gaps = [g for g in gaps if g[0] > 0.05]
        if gaps:
            g = max(gaps)
            focus = dict(lesson=g[1], text=g[2])
    return dict(lessons=LESSONS, compare=compare, focus=focus, games=games, role=role, source=REF["source"], sample=REF["games"])
