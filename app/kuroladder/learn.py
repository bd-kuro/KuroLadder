"""Learn tab: serves the guides, grades your games against the build you're practising, and compares
your numbers with real players at each league."""

import json

from .core import LEAGUES
from .learn_content import all_content

CONTENT = all_content()
RACE_LETTER = {"terran": "t", "zerg": "z", "protoss": "p"}
REF_BINS = [("bronze", "BS", "Bronze–Silver"), ("gold", "Gold", "Gold"), ("platinum", "Plat", "Platinum"),
            ("diamond", "LowDia", "Diamond 3–2"), ("diamond", "HiDia", "Diamond 1"), ("masters", "Masters", "Masters"),
            ("grandmaster", "GM", "Grandmaster")]
MIN_SAMPLE = 30        # fewer real games than this for one race: use the all-race numbers instead
TOLERANCE = 2          # supply either side of the target that still counts as on time
TIME_TOLERANCE = 15    # seconds, for steps PiG gives as a clock time


def builds_for(race, opp=None):
    r = RACE_LETTER.get(race or "", "")
    out = []
    for bid, b in CONTENT["builds"].items():
        if b["race"] == race and (opp is None or RACE_LETTER.get(opp, "?") in b["vs"]):
            out.append(dict(id=bid, name=b["name"], vs=b["vs"], stage=b["stage"]))
    return out


def matchup(my_race, opp_race):
    return f"{RACE_LETTER.get(my_race, '?')}v{RACE_LETTER.get(opp_race, '?')}"


def check_build(bid, me, marks=None):
    """Grade a game's opening against a build. `me` is the score screen's side for you (it holds the
    build order read from the replay); `marks` say when you first reached each worker and supply count."""
    b = CONTENT["builds"].get(bid)
    if not b:
        return None
    built = [x for x in (me.get("build") or []) if x[3] == "s"]
    if not built:
        return dict(id=bid, name=b["name"], items=[], benches=[], ok=False,
                    error="This game has no build order to check (no replay was read for it).")
    used = set()
    items, last_t = [], -1
    for row in b["check"]:
        name, sup, label = row[0], row[1], row[2]
        t_target = row[3] if len(row) > 3 else None
        hit = None
        for i, x in enumerate(built):
            if i not in used and x[1] == name and x[0] <= 900:
                hit = i
                break
        if hit is None:
            items.append(dict(label=label, status="missing", target=sup, target_t=t_target))
            continue
        used.add(hit)
        t, _n, have = built[hit][0], built[hit][1], built[hit][2]
        st = "ok"
        diff = None
        if sup is not None:
            diff = have - sup
            st = "late" if diff > TOLERANCE else "early" if diff < -TOLERANCE else "ok"
        elif t_target is not None:
            diff = t - t_target
            st = "late" if diff > TIME_TOLERANCE else "early" if diff < -TIME_TOLERANCE else "ok"
        out_of_order = t < last_t
        last_t = max(last_t, t)
        items.append(dict(label=label, status=st, target=sup, target_t=t_target, supply=have, t=t, diff=diff,
                          order=not out_of_order))
    benches = []
    marks = marks or {}
    for bench in b.get("bench") or []:
        key = {"workers": "wrk", "supply": "sup"}.get(bench.get("kind"))
        if key:
            benches.append(dict(label=bench["label"], t=(marks.get(key) or {}).get(str(bench["n"])), ref=bench.get("ref"),
                                note=bench.get("note")))
    graded = [i for i in items if i["status"] != "missing"]
    on_time = sum(1 for i in items if i["status"] == "ok" and i.get("order", True))
    blocks = [blk for blk in (me.get("supply_blocks") or []) if (blk[0] if isinstance(blk, (list, tuple)) else 0) < 420]
    return dict(id=bid, name=b["name"], items=items, benches=benches, ok=True, on_time=on_time, total=len(items),
                found=len(graded), early_blocks=len(blocks),
                early_block_s=round(sum((blk[1] if isinstance(blk, (list, tuple)) and len(blk) > 1 else 0) for blk in blocks)))


def ref_rows(reference, race):
    """Median numbers of real players per league (from the reference tables bundled with the app).
    Uses the race's own table when it has enough games behind it, otherwise every race together."""
    letter = (race or "t")[0].upper()
    rows = []
    for league, key, label in REF_BINS:
        own = reference.get(f"{key}_{letter}") or {}
        n_own = (own.get("6") or {}).get("n") or 0
        tab, same_race = (own, True) if n_own >= MIN_SAMPLE else (reference.get(key) or {}, False)
        t6, t8 = tab.get("6") or {}, tab.get("8") or {}
        rows.append(dict(league=league, label=label, wrk6=t6.get("wrk"), sup8=t8.get("sup"), unsp6=t6.get("unsp"),
                         n=t6.get("n"), same_race=same_race))
    return rows


def my_numbers(stats):
    """Your recent averages from the Stats page, in the same shape as the reference rows."""
    rec = (stats or {}).get("recent") or (stats or {}).get("all") or {}
    return dict(games=rec.get("games") or 0, wrk6=rec.get("wrk6"), sup8=rec.get("sup8"), unspent=rec.get("unspent"),
                block_s=rec.get("block_s"))


def league_index(league):
    order = [l[0] for l in LEAGUES] + ["grandmaster"]
    try:
        return order.index(league)
    except ValueError:
        return 0
