"""What each hero did in each ten-minute window of a replay: lane creeps and neutrals killed, deaths, and where it stood
(lane / own jungle / enemy side / base), from the combat log and the once-a-second positions. Same code for bot test
games and for real ranked games, so the two can be put side by side."""
import bisect

WINDOWS = ((0, 600), (600, 1200), (1200, 1800))


def zone(x, y, radiant):
    x, y = x - 16384.0, y - 16384.0
    if (x < -5200 and y < -4700) or (x > 5200 and y > 4700):
        return "base"
    if abs(x - y) < 1100 or x < -5300 or y > 5300 or y < -5300 or x > 5300:
        return "lane"
    own = (x + y < 0) == radiant
    return "jungle" if own else "enemy"


def analyze(m):
    start = None
    for e in m.combat_log:                      # game clock 0 in ticks, from any entry that carries both
        if e.game_time_s is not None and e.tick is not None and e.game_time_s > 30:
            start = e.tick - e.game_time_s * 30.0
            break
    out = {}
    for p in m.players:
        w = [dict(lane=0, neut=0, kills=0, deaths=0, zone={}) for _ in WINDOWS]
        out[p.hero_name] = dict(team=p.team, w=w)
        if start is None:
            continue
        for tick, x, y in (p.position_log or []):
            t = (tick - start) / 30.0
            for i, (a, b) in enumerate(WINDOWS):
                if a <= t < b:
                    z = zone(x, y, p.team == 2)
                    w[i]["zone"][z] = w[i]["zone"].get(z, 0) + 1
    for e in m.combat_log:
        if str(e.log_type).endswith("DEATH") and e.game_time_s is not None:
            for i, (a, b) in enumerate(WINDOWS):
                if a <= e.game_time_s < b:
                    tn = e.target_name or ""
                    if e.target_is_hero and not e.target_is_illusion and tn in out:
                        out[tn]["w"][i]["deaths"] += 1
                    if e.attacker_is_hero and not e.attacker_is_illusion and e.attacker_name in out:
                        k = out[e.attacker_name]["w"][i]
                        if e.target_is_hero and not e.target_is_illusion:
                            k["kills"] += 1
                        elif "neutral" in tn:
                            k["neut"] += 1
                        elif "creep" in tn and e.attacker_team != e.target_team:
                            k["lane"] += 1
    for h in out.values():
        for k in h["w"]:
            tot = sum(k["zone"].values()) or 1
            k["zone"] = {z: round(100.0 * c / tot) for z, c in k["zone"].items()}
    return out
