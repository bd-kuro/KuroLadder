"""
KuroBot - a practice bot that plays a random race at a chosen rank level.

Levels (set in level.txt): gold, plat, diamond, masters, pro.
Each level changes how fast the bot macros, how many workers/bases it takes,
when it attacks, and how much it micros. Races follow standard ladder styles:
  Terran  - HeroMarine's B2GM 3-1-1 marine-tank timing into a 3rd CC
  Zerg    - hatch-gas-pool into roach/ravager/ling, hydras later
  Protoss - gate-nexus-core into stalker/immortal/colossus, chargelots later
"""

import os
import random
import time
import traceback

from sc2.bot_ai import BotAI
from sc2.data import Race, Result
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.buff_id import BuffId
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.ids.upgrade_id import UpgradeId as U
from sc2.position import Point2
from sc2.unit import Unit

# ---------------------------------------------------------------------------
# Rank levels. Calibrated against 29 real bronze-gold opponents from PiG's B2GM replays
# (median: 44 workers at 5:50, 106 supply at 8:00; Zerg 5:07 / 108). Gold sits near that
# median, plat a bit above it.
# ---------------------------------------------------------------------------
LEVELS = {
    "gold": dict(
        attention=0.62,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=4.0,   # seconds between macro checks (higher = sloppier)
        army_interval=1.5,    # seconds between army decisions
        game_step=8,
        skip_prod=0.35,       # chance to "forget" unit production on a macro check
        supply_buffer=1,      # how early it makes supply (low = gets supply blocked)
        max_workers=44,
        max_bases=3,
        third_base_time=dict(Z=200, P=400, T=360),  # 3rd base timing (s); bronze-gold medians: Z 3:10, P 6:43, T 8:13
        attack_supply=35,     # army supply needed to move out
        micro=0,              # 0 a-move, 1 stim/siege, 2 focus/bile/retreat, 3 kiting/blink
        upgrade_level=1,
        inject_rate=0.4,     # zerg: share of injects it remembers
        prod_mult=0.6,        # how much production it builds per base
        tank_cap=3,
    ),
    "plat": dict(
        attention=0.75,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=3.0,
        army_interval=1.0,
        game_step=8,
        skip_prod=0.25,
        supply_buffer=2,
        max_workers=50,
        max_bases=3,
        third_base_time=dict(Z=200, P=360, T=320),
        attack_supply=45,
        micro=1,
        upgrade_level=1,
        inject_rate=0.55,
        prod_mult=0.8,
        tank_cap=4,
    ),
    "diamond": dict(
        attention=0.86,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=1.2,
        army_interval=0.5,
        game_step=6,
        skip_prod=0.07,
        supply_buffer=4,
        max_workers=66,
        max_bases=4,
        third_base_time=dict(Z=200, P=320, T=295),
        attack_supply=60,
        micro=2,
        upgrade_level=2,
        inject_rate=0.85,
        prod_mult=1.0,
        tank_cap=6,
    ),
    "masters": dict(
        attention=0.95,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=0.5,
        army_interval=0.25,
        game_step=4,
        skip_prod=0.0,
        supply_buffer=6,
        max_workers=80,       # 4200 MMR Terran reference: 66 SCVs at 7:22, peaked ~88-100
        max_bases=5,
        third_base_time=dict(Z=200, P=300, T=280),
        attack_supply=75,
        micro=3,
        upgrade_level=3,
        inject_rate=1.0,
        prod_mult=1.25,
        tank_cap=8,
    ),
    # Pro/GM: built from 203 pro games on spawningtool (2025-26). Medians: 3rd base Z 3:18,
    # P 4:42, T 5:26; 66 workers ~8:00; average unspent ~350; stim done 6:50, warpgate 4:12,
    # blink 6:38, ling speed 4:03, +1 ranged (Z) 9:09.
    "pro": dict(
        attention=1.0,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=0.25,
        army_interval=0.15,
        game_step=2,
        skip_prod=0.0,
        supply_buffer=8,
        max_workers=80,
        max_bases=6,
        third_base_time=dict(Z=190, P=280, T=267),
        attack_supply=90,
        micro=3,
        upgrade_level=3,
        inject_rate=1.0,
        prod_mult=1.4,
        tank_cap=10,
    ),
}

# ---------------------------------------------------------------------------
# MMR-based levels. Anchors below are interpolated for any MMR (e.g. "1800").
# Checked against 504 rated ladder games from spawningtool (1500-6500 MMR, 300-MMR bins):
# avg unspent 3:00-8:00 falls from ~730 (1800) to ~330 (6000+); workers at 8:00 rise
# from ~36 to ~60; median 3rd base moves from ~7:00 (1800) to ~4:20 (3900+).
# ---------------------------------------------------------------------------
MMR_ANCHORS = [
    (1500, dict(macro_interval=6.0, army_interval=2.5, game_step=8, skip_prod=0.55, supply_buffer=0,
                max_workers=36, max_bases=2, third_base_time=dict(Z=300, P=480, T=540), attack_supply=30,
                micro=0, upgrade_level=0, inject_rate=0.2, prod_mult=0.5, tank_cap=2, attention=0.5)),
    (2400, LEVELS["gold"]),
    (2900, LEVELS["plat"]),
    (3600, LEVELS["diamond"]),
    (4800, LEVELS["masters"]),
    (6500, LEVELS["pro"]),
]
STEP_KEYS = {"micro", "upgrade_level", "game_step", "max_bases"}


# Real 1v1 ladder players by MMR and game minute (619 player-games after removing games vs AI,
# customs, team games, duplicates; max 3 games per player). Replay uploaders skew above the average
# player at their MMR, so the bots aim LOW: supply = 25th percentile, production buildings = 60th
# percentile, workers = 30th percentile, float (unspent) = median.
SUPPLY_CURVES = {
    1500: [(3, 18.7), (4, 22.1), (5, 27.2), (6, 33.1), (7, 39.1), (8, 45.0), (9, 51.9), (10, 53.5), (11, 55.2), (12, 59.5), (13, 60.4), (14, 60.4)],
    1900: [(3, 22), (4, 26), (5, 32), (6, 39), (7, 46), (8, 53), (9, 61), (10, 63), (11, 65), (12, 70), (13, 71), (14, 71)],
    2550: [(3, 25), (4, 29), (5, 34), (6, 39), (7, 46), (8, 53), (9, 61), (10, 63), (11, 74), (12, 81), (13, 90), (14, 95)],
    3050: [(3, 28), (4, 34), (5, 43), (6, 52), (7, 60), (8, 68), (9, 77), (10, 85), (11, 95), (12, 102), (13, 109), (14, 112)],
    3600: [(3, 28), (4, 35), (5, 44), (6, 54), (7, 66), (8, 79), (9, 92), (10, 99), (11, 103), (12, 109), (13, 112), (14, 113)],
    4200: [(3, 28), (4, 35), (5, 44), (6, 54), (7, 66), (8, 79), (9, 92), (10, 99), (11, 110), (12, 122), (13, 130), (14, 136)],
    4900: [(3, 28), (4, 35), (5, 44), (6, 56), (7, 67), (8, 79), (9, 92), (10, 99), (11, 114), (12, 128), (13, 134), (14, 136)],
    5800: [(3, 28), (4, 35), (5, 48), (6, 65), (7, 80), (8, 97), (9, 112), (10, 127), (11, 141), (12, 146), (13, 151), (14, 151)],
    6500: [(3, 29.7), (4, 37.1), (5, 50.9), (6, 68.9), (7, 84.8), (8, 102.8), (9, 118.7), (10, 134.6), (11, 149.5), (12, 154.8), (13, 160.1), (14, 160.1)],
}
PROD_CURVES = {
    1500: [(3, 2.0), (4, 2.3), (5, 2.8), (6, 3.1), (7, 3.4), (8, 3.7), (9, 4.0), (10, 4.5), (11, 4.8), (12, 5.4), (13, 5.4), (14, 5.4)],
    1900: [(3, 2.3), (4, 2.7), (5, 3.3), (6, 3.7), (7, 4.0), (8, 4.3), (9, 4.7), (10, 5.3), (11, 5.7), (12, 6.3), (13, 6.3), (14, 6.3)],
    2550: [(3, 2.3), (4, 2.7), (5, 3.3), (6, 3.7), (7, 4.3), (8, 4.7), (9, 5.3), (10, 5.7), (11, 6.3), (12, 7.3), (13, 8.7), (14, 9.7)],
    3050: [(3, 2.3), (4, 2.7), (5, 3.3), (6, 4.0), (7, 4.7), (8, 5.3), (9, 6.0), (10, 6.7), (11, 7.3), (12, 7.7), (13, 8.7), (14, 9.7)],
    3600: [(3, 2.3), (4, 3.0), (5, 4.0), (6, 4.7), (7, 5.3), (8, 6.0), (9, 6.7), (10, 7.3), (11, 8.0), (12, 8.7), (13, 9.3), (14, 9.7)],
    4200: [(3, 2.3), (4, 3.0), (5, 4.0), (6, 4.7), (7, 5.3), (8, 6.0), (9, 6.7), (10, 7.3), (11, 8.0), (12, 8.7), (13, 9.3), (14, 9.7)],
    4900: [(3, 2.3), (4, 3.0), (5, 4.0), (6, 4.7), (7, 5.3), (8, 6.0), (9, 6.7), (10, 7.3), (11, 8.3), (12, 9.3), (13, 10.3), (14, 10.7)],
    5800: [(3, 2.3), (4, 3.0), (5, 4.0), (6, 5.0), (7, 6.3), (8, 7.0), (9, 8.0), (10, 9.0), (11, 10.3), (12, 10.7), (13, 11.0), (14, 11.0)],
    6500: [(3, 2.4), (4, 3.2), (5, 4.2), (6, 5.3), (7, 6.7), (8, 7.4), (9, 8.5), (10, 9.5), (11, 10.9), (12, 11.3), (13, 11.7), (14, 11.7)],
}
WORKER_CURVES = {
    1500: [(3, 18), (4, 19), (5, 21), (6, 22), (7, 24), (8, 28), (9, 31), (10, 32), (11, 32), (12, 34), (13, 37), (14, 39)],
    1900: [(3, 20), (4, 21), (5, 23), (6, 24), (7, 27), (8, 31), (9, 34), (10, 36), (11, 36), (12, 38), (13, 41), (14, 43)],
    2550: [(3, 20), (4, 21), (5, 23), (6, 26), (7, 29), (8, 31), (9, 34), (10, 38), (11, 42), (12, 47), (13, 48), (14, 49)],
    3050: [(3, 22), (4, 24), (5, 28), (6, 32), (7, 37), (8, 41), (9, 44), (10, 46), (11, 47), (12, 49), (13, 49), (14, 50)],
    3600: [(3, 22), (4, 26), (5, 30), (6, 36), (7, 40), (8, 45), (9, 49), (10, 53), (11, 56), (12, 58), (13, 59), (14, 59)],
    4200: [(3, 22), (4, 26), (5, 30), (6, 36), (7, 40), (8, 45), (9, 49), (10, 53), (11, 56), (12, 59), (13, 61), (14, 62)],
    4900: [(3, 22), (4, 26), (5, 30), (6, 36), (7, 40), (8, 45), (9, 49), (10, 53), (11, 60), (12, 65), (13, 66), (14, 66)],
    5800: [(3, 22), (4, 26), (5, 33), (6, 41), (7, 49), (8, 55), (9, 63), (10, 67), (11, 70), (12, 70), (13, 70), (14, 70)],
    6500: [(3, 24), (4, 28), (5, 36), (6, 44), (7, 53), (8, 59), (9, 68), (10, 72), (11, 76), (12, 76), (13, 76), (14, 76)],
}
FLOAT_CURVES = {
    1500: [(3, 349), (4, 442), (5, 606), (6, 839), (7, 1099), (8, 1374), (9, 1569), (10, 1811), (11, 2088), (12, 2219), (13, 2769), (14, 3199)],
    1900: [(3, 317), (4, 402), (5, 551), (6, 763), (7, 999), (8, 1249), (9, 1426), (10, 1646), (11, 1898), (12, 2017), (13, 2517), (14, 2908)],
    2550: [(3, 317), (4, 402), (5, 535), (6, 665), (7, 849), (8, 989), (9, 1113), (10, 1147), (11, 1202), (12, 1325), (13, 1632), (14, 1918)],
    3050: [(3, 301), (4, 368), (5, 493), (6, 611), (7, 763), (8, 915), (9, 1090), (10, 1147), (11, 1202), (12, 1325), (13, 1632), (14, 1918)],
    3600: [(3, 249), (4, 313), (5, 422), (6, 579), (7, 729), (8, 878), (9, 964), (10, 1102), (11, 1202), (12, 1325), (13, 1632), (14, 1918)],
    4200: [(3, 249), (4, 288), (5, 372), (6, 457), (7, 572), (8, 684), (9, 838), (10, 1002), (11, 1168), (12, 1325), (13, 1455), (14, 1461)],
    4900: [(3, 243), (4, 282), (5, 355), (6, 449), (7, 546), (8, 677), (9, 803), (10, 989), (11, 1022), (12, 1090), (13, 1135), (14, 1265)],
    5800: [(3, 207), (4, 268), (5, 355), (6, 419), (7, 482), (8, 569), (9, 668), (10, 791), (11, 1013), (12, 1090), (13, 1135), (14, 1265)],
    6500: [(3, 186), (4, 241), (5, 320), (6, 377), (7, 434), (8, 512), (9, 601), (10, 712), (11, 912), (12, 981), (13, 1022), (14, 1138)],
}


def curve_at(table, mmr: float, t: float, grow: float = 5.0) -> float:
    """Value of a per-minute curve at this MMR and game time (interpolated; grows slowly past 14:00)."""
    minute = max(3.0, t / 60)
    keys = sorted(table)
    mmr = max(keys[0], min(keys[-1], mmr))

    def at(pts):
        if minute <= pts[0][0]:
            return pts[0][1]
        for (m0, v0), (m1, v1) in zip(pts, pts[1:]):
            if m0 <= minute <= m1:
                return v0 + (v1 - v0) * (minute - m0) / (m1 - m0)
        return pts[-1][1] + grow * (minute - pts[-1][0])

    for k0, k1 in zip(keys, keys[1:]):
        if k0 <= mmr <= k1:
            f = (mmr - k0) / (k1 - k0) if k1 > k0 else 0
            return at(table[k0]) * (1 - f) + at(table[k1]) * f
    return at(table[keys[-1]])


def supply_target(mmr: float, t: float) -> float:
    if t < 180:
        return 200
    return min(200, curve_at(SUPPLY_CURVES, mmr, t, grow=5))


def league_for(mmr: int) -> str:
    """Approximate league for a given MMR (varies by region and season)."""
    for top, name in [(1700, "Bronze"), (2300, "Silver"), (2800, "Gold"), (3300, "Platinum"),
                      (4400, "Diamond"), (5300, "Masters")]:
        if mmr < top:
            return name
    return "Grandmaster"


def make_level(mmr: float) -> dict:
    mmr = max(MMR_ANCHORS[0][0], min(MMR_ANCHORS[-1][0], mmr))
    for (m0, c0), (m1, c1) in zip(MMR_ANCHORS, MMR_ANCHORS[1:]):
        if m0 <= mmr <= m1:
            t = (mmr - m0) / (m1 - m0) if m1 > m0 else 0
            out = {}
            for k, v0 in c0.items():
                v1 = c1[k]
                if isinstance(v0, dict):
                    out[k] = {r: v0[r] + (v1[r] - v0[r]) * t for r in v0}
                elif k in STEP_KEYS:
                    out[k] = v0 if t < 0.5 else v1
                else:
                    val = v0 + (v1 - v0) * t
                    out[k] = int(round(val)) if isinstance(v0, int) and isinstance(v1, int) else val
            return out
    return dict(MMR_ANCHORS[-1][1])


NAMED_MMR = {"gold": 2400, "plat": 2900, "diamond": 3600, "masters": 4800, "pro": 6500}


def add_decision_tiers(cfg: dict, mmr: float) -> dict:
    """Decision-making that switches on with MMR - this is what separates the top bots."""
    cfg = dict(cfg)
    cfg["mmr"] = mmr
    cfg["scout"] = mmr >= 4200          # scouts at ~2:30 and ~5:30 (and every 2 min from 5400)
    cfg["react"] = mmr >= 4200          # static defense / detection / anti-air / anti-rush when it sees it
    cfg["regroup"] = mmr >= 4500        # gathers the army before engaging instead of trickling in
    cfg["multiprong"] = mmr >= 4800     # splits off a harass squad while the main army attacks
    cfg["deny"] = mmr >= 5400           # hunts new enemy bases even when not attacking
    cfg["rescout_every"] = 120 if mmr >= 5400 else 0
    # How bad a fight has to look before it pulls back (lower = smarter about fights)
    cfg["fight_ratio"] = 1.6 if mmr < 4200 else (1.4 if mmr < 4800 else (1.25 if mmr < 5700 else 1.15))
    cfg["harass_size"] = 6 if mmr < 5400 else 8
    # How long it takes this player to notice something and change what the army is doing (seconds),
    # and how far off its read of a fight can be. A gold player does not turn the whole army around
    # the instant something shows up, and does not size up a fight exactly; a pro nearly does.
    pts = [(1500, 9.0, 0.45), (2400, 6.5, 0.35), (2900, 4.5, 0.28), (3600, 2.5, 0.18), (4800, 1.0, 0.08), (6500, 0.3, 0.03)]
    m = max(pts[0][0], min(pts[-1][0], mmr))
    for (m0, d0, j0), (m1, d1, j1) in zip(pts, pts[1:]):
        if m0 <= m <= m1:
            f = (m - m0) / (m1 - m0)
            cfg["decide"], cfg["misjudge"] = d0 + (d1 - d0) * f, j0 + (j1 - j0) * f
            break
    # Workers can't grow faster than real players at this MMR (rated replays, workers at 8:00:
    # ~39 below 2800, ~48 plat, ~54 diamond, ~56 at 4800+; pros faster). Workers per minute after 12:
    rate_table = [(1500, 3.4), (2400, 3.8), (3000, 4.8), (3600, 5.4), (4800, 5.9), (6500, 7.0)]
    rate = rate_table[-1][1]
    for (m0, r0), (m1, r1) in zip(rate_table, rate_table[1:]):
        if m0 <= mmr <= m1:
            rate = r0 + (r1 - r0) * (mmr - m0) / (m1 - m0)
            break
    if mmr < rate_table[0][0]:
        rate = rate_table[0][1]
    cfg["worker_rate"] = rate
    # Cheese openers. PiG's B2GM: below diamond most opponents have bad/one-base openings and
    # proxies, cannon rushes, 12 pools and 1-base all-ins show up constantly; rarer higher up.
    cfg["cheese_chance"] = (0.20 if mmr < 2300 else 0.16 if mmr < 2800 else 0.13 if mmr < 3300
                            else 0.08 if mmr < 4400 else 0.04 if mmr < 5300 else 0.02)
    return cfg


AIR_THREATS = {
    T.STARGATE, T.SPIRE, T.ORACLE, T.VOIDRAY, T.PHOENIX, T.TEMPEST, T.CARRIER, T.BANSHEE,
    T.LIBERATOR, T.BATTLECRUISER, T.MUTALISK, T.CORRUPTOR, T.BROODLORD,
}
CLOAK_THREATS = {T.DARKSHRINE, T.DARKTEMPLAR, T.LURKERDENMP, T.LURKERMP, T.LURKERMPBURROWED, T.BANSHEE}
TOWNHALLS = {T.COMMANDCENTER, T.ORBITALCOMMAND, T.PLANETARYFORTRESS, T.COMMANDCENTERFLYING,
             T.ORBITALCOMMANDFLYING, T.HATCHERY, T.LAIR, T.HIVE, T.NEXUS}
# Terran lift-off: ground type -> (flying type, lift ability, land ability)
LIFTABLE = {
    T.BARRACKS: (T.BARRACKSFLYING, A.LIFT_BARRACKS, A.LAND_BARRACKS),
    T.FACTORY: (T.FACTORYFLYING, A.LIFT_FACTORY, A.LAND_FACTORY),
    T.STARPORT: (T.STARPORTFLYING, A.LIFT_STARPORT, A.LAND_STARPORT),
    T.COMMANDCENTER: (T.COMMANDCENTERFLYING, A.LIFT_COMMANDCENTER, A.LAND_COMMANDCENTER),
    T.ORBITALCOMMAND: (T.ORBITALCOMMANDFLYING, A.LIFT_ORBITALCOMMAND, A.LAND_ORBITALCOMMAND),
}
FLYING_TO_GROUND = {v[0]: k for k, v in LIFTABLE.items()}
HARASS_TYPES = {T.MARINE, T.HELLION, T.ZERGLING, T.ROACH, T.ADEPT, T.STALKER, T.ZEALOT}

WORKERS = {T.SCV, T.PROBE, T.DRONE, T.MULE}
NON_ARMY = WORKERS | {
    T.OVERLORD, T.OVERLORDCOCOON, T.OVERSEER, T.LARVA, T.EGG, T.QUEEN,
    T.MEDIVAC, T.OBSERVER, T.BANELINGCOCOON, T.RAVAGERCOCOON,
    T.TRANSPORTOVERLORDCOCOON, T.OVERLORDTRANSPORT,
}
SUPPORT = {T.MEDIVAC, T.OBSERVER, T.OVERSEER}
IGNORE_ENEMY = {T.LARVA, T.EGG, T.ADEPTPHASESHIFT, T.OVERLORD, T.OVERLORDCOCOON}


# ---------------------------------------------------------------------------
# Personalities. A profile (dict) makes two bots at the same MMR play and talk differently:
#   style   standard | macro | allin | turtle | harass | cheese | timing
#   manner  friendly | neutral | quiet | salty | toxic | meme | tryhard   (how it chats)
#   talk    0..1  how much it types
#   panic   0..1  how badly it overreacts to drops / harassment
#   tilt    0..1  how much losing a fight wrecks its macro afterwards
#   gg      normal | early | never | ragequit
#   lines   optional {event: [text, ...]} to override the built-in chat lines
# ---------------------------------------------------------------------------
STYLES = ("standard", "macro", "allin", "turtle", "harass", "cheese", "timing")

CHAT = {
    "greet": {
        "friendly": ["glhf", "gl hf!", "hey gl hf", "glhf :)", "good luck have fun", "hi glhf", "gl hf have a good one"],
        "neutral": ["glhf", "gl hf", "gl", "hf", "glhf"],
        "quiet": ["gl"],
        "salty": ["gl", "glhf i guess", "hf"],
        "toxic": ["gl u will need it", "hf losing", "glhf", "this will be quick"],
        "meme": ["glhf dont cheese pls", "gl hf may the best apm win", "hello fellow gamer", "glhf no rush 20 min", "gl hf i havent slept"],
        "tryhard": ["glhf", "gl hf", "gl"],
    },
    "greet_reply": {
        "friendly": ["u2!", "you too :)", "glhf u2", "thx u2"],
        "neutral": ["u2", "glhf", "hf"],
        "quiet": ["u2"],
        "salty": ["u2", "ya"],
        "toxic": ["sure", "u2 i guess"],
        "meme": ["u2 comrade", "ty ty u2", "glhf to you too sir"],
        "tryhard": ["u2", "glhf"],
    },
    "cheesed": {
        "friendly": ["oh no", "ah a rush haha", "not ready for this lol", "spicy"],
        "neutral": ["really", "ok then", "hm", "of course"],
        "quiet": ["..."],
        "salty": ["really?", "cheese. cool.", "every game man", "so original", "learn to macro", "wow"],
        "toxic": ["cheeser lol", "cant play a real game huh", "typical", "get a real build"],
        "meme": ["sir this is a wendys", "who hurt you", "bold strategy", "my poor workers", "why are you like this"],
        "tryhard": ["k", "scouted", "ok"],
    },
    "won_fight": {
        "friendly": ["wp", "close fight", "phew"],
        "neutral": ["nice", "gf"],
        "quiet": [],
        "salty": ["finally", "about time"],
        "toxic": ["lol", "ez fight", "nice army", "?", "u ok?"],
        "meme": ["calculated", "outplayed", "big brain time", "thats a spicy meatball"],
        "tryhard": [],
    },
    "lost_fight": {
        "friendly": ["nice fight", "wp", "oof", "well played that hurt"],
        "neutral": ["oof", "wp", "hm"],
        "quiet": [],
        "salty": ["wow", "how", "that unit is so broken", "sure ok", "unreal", "lucky", "i misclicked"],
        "toxic": ["lucky", "ur race is a joke", "a-move hero", "nice imba race", "zzz"],
        "meme": ["pain", "my army :(", "i should have stayed in bed", "f", "that was my whole paycheck"],
        "tryhard": ["nice", "wp"],
    },
    "harassed": {
        "friendly": ["nice drop", "ah my workers", "good harass"],
        "neutral": ["ugh", "nice", "annoying"],
        "quiet": [],
        "salty": ["so annoying", "stop", "fight me like a man", "bruh", "omg"],
        "toxic": ["rat", "coward play", "cant fight straight up?", "so cringe"],
        "meme": ["not the workers", "they had families", "my economy has left the chat", "sneaky sneaky"],
        "tryhard": [],
    },
    "long_game": {
        "friendly": ["long game haha", "good game so far", "this is a fun one"],
        "neutral": ["long one"],
        "quiet": [],
        "salty": ["just end it", "how is this still going"],
        "toxic": ["u still here?", "just leave already"],
        "meme": ["i have work in the morning", "we are getting old in here", "is this a bo1 or a marriage"],
        "tryhard": [],
    },
    "gg_lose": {
        "friendly": ["gg wp", "gg", "ggwp!", "gg well played", "gg nice game", "gg that was fun"],
        "neutral": ["gg", "gg", "gg wp", "g"],
        "quiet": ["gg", "g"],
        "salty": ["gg", "g", "gg i guess", "ok gg", "lucky. gg", "sure gg", "whatever gg"],
        "toxic": ["g", "imba", "nice race", "ez game ez life", "lucky", "enjoy ur free win"],
        "meme": ["gg my hands are cold", "gg i blame lag", "gg my cat was on the keyboard", "gg go next", "gg no re"],
        "tryhard": ["gg", "gg wp"],
    },
    "gg_reply": {
        "friendly": ["gg wp!", "gg thanks", "gg :)"],
        "neutral": ["gg", "gg wp"],
        "quiet": ["gg"],
        "salty": ["gg"],
        "toxic": ["ez", "gg ez", "lol gg", "too easy"],
        "meme": ["gg go next", "gg ez clap", "gg wp fellow gamer"],
        "tryhard": ["gg"],
    },
    "bm_reply": {
        "friendly": ["no need for that", "be nice :)", "lol ok"],
        "neutral": ["ok", "lol", "sure"],
        "quiet": [],
        "salty": ["shut up", "ok buddy", "sure thing champ", "says the guy at this mmr"],
        "toxic": ["cry", "mad?", "stay mad", "lol ok kid", "check the score"],
        "meme": ["sir please", "this is a christian server", "reported for emotional damage"],
        "tryhard": [],
    },
    "rage": {
        "friendly": ["ah i messed that up badly, gg", "sorry, threw that one. gg", "gg i misclicked everything"],
        "neutral": ["gg", "nope", "g", "im done"],
        "quiet": ["g"],
        "salty": ["ffs", "im done", "nope", "whatever", "not today", "this game man", "of course", "unreal. bye"],
        "toxic": ["ffs", "trash game", "waste of time", "enjoy the free win", "bye"],
        "meme": ["alt f4 time", "i choose sleep", "skill issue (mine)", "uninstalling brb", "that was embarrassing bye"],
        "tryhard": ["gg", "bad opener gg"],
    },
    "oops": {
        "friendly": ["sorry wrong race, gg", "ah sorry i have to go, gg", "sry gtg"],
        "neutral": ["gtg sorry", "wrong race", "sry gtg"],
        "quiet": ["gtg"],
        "salty": ["wrong race ffs", "gtg"],
        "toxic": ["cba", "gtg"],
        "meme": ["mom says dinner", "my cat unplugged something brb forever", "wrong race lol"],
        "tryhard": ["wrong hotkeys, sorry gg", "gtg"],
    },
    "question": {
        "friendly": ["?", "haha"],
        "neutral": ["?"],
        "quiet": [],
        "salty": ["?", "what"],
        "toxic": ["?", "??"],
        "meme": ["?", "indeed", "yes"],
        "tryhard": [],
    },
}
TALK_LIMIT = [(0.15, 1), (0.4, 3), (0.7, 5), (1.01, 8)]     # talk -> max messages per game
BM_WORDS = ("ez", "noob", "trash", "bad", "garbage", "bot", "l2p", "lol", "dog", "suck", "terrible", "boosted")
GREET_WORDS = ("glhf", "gl hf", "gl", "hf", "good luck", "have fun", "hello", "hi", "hey")


def default_profile(mmr: float = 3000) -> dict:
    return dict(name="KuroBot", style="standard", manner="neutral", talk=0.3, panic=0.4, tilt=0.3, gg="normal")


def hopeless(t, workers, peak_workers, minerals, army_supply, mine, seen) -> bool:
    """True when any player would call the game over: the economy is gone and the enemy army it has
    seen in the last 90 seconds is clearly bigger than its own. Used at every rank."""
    if t < 360:
        return False
    # Economy wiped out (had a real one, now a handful of workers) and outgunned.
    if workers <= 8 and peak_workers >= 30 and minerals < 1500 and seen > 1.2 * max(1, mine):
        return True
    # Few workers, no money to rebuild, clearly outgunned.
    if workers <= 8 and minerals < 500 and seen > 1.5 * max(1, mine):
        return True
    # No army left, nothing banked, and a real army is on the way.
    if workers <= 12 and army_supply < 10 and minerals < 500 and seen > 1500:
        return True
    return False


class KuroBot(BotAI):
    def __init__(self, level: str = "plat", profile: dict | None = None):
        super().__init__()
        self.profile = default_profile()
        self.profile.update(profile or {})
        if self.profile.get("style") not in STYLES:
            self.profile["style"] = "standard"
        if self.profile.get("manner") not in CHAT["greet"]:
            self.profile["manner"] = "neutral"
        level = str(level).strip().lower()
        if level in LEVELS:
            self.level_name = level
            self.cfg = add_decision_tiers(LEVELS[level], NAMED_MMR[level])
        elif level.isdigit():
            self.level_name = f"{level} MMR ({league_for(int(level))})"
            self.cfg = add_decision_tiers(make_level(int(level)), int(level))
        else:
            self.level_name = "plat"
            self.cfg = add_decision_tiers(LEVELS["plat"], NAMED_MMR["plat"])
        self.seen_enemy_types = set()
        self.scout_times = [150, 330]
        self.next_scout = 0
        self.harass_tags = set()
        self.harass_target = None
        self.early_rush = False
        self.last_macro = -99.0
        self.last_army = -99.0
        self.last_distribute = -99.0
        self.idle_since = {}
        self.gas_short_since = {}   # gas building tag -> when it was first seen short of workers
        self.worker_born = {}
        self.attacking = False
        self.attack_threshold = self.cfg["attack_supply"]
        self.addon_tries = {}
        self.addon_last = {}
        self.lift_reason = {}   # tag -> "relocate" | "escape"
        self.lift_home = {}     # tag -> where it stood before an escape lift
        self.land_order_time = {}
        self.scout_targets = []
        self.order_times = {}
        self.lair_time = -999.0
        self.build_progress = {}    # tag -> (progress, time last seen moving)
        self.wave_tags = set()      # units in the current attack wave
        self.wave_start = 1.0
        self.cheese = None          # active cheese opener, or None
        self.cheese_picked = False
        self.cheese_worker = None
        self.cheese_spot = None
        self.log_path = self.profile.get("log_dir") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        # Replays: every command also selects its units (selection boxes show in the replay like a human's)
        self.raw_affects_selection = True
        self.cam_events = []        # (time, position) of things it just did, for the camera
        self.last_cam = -99.0
        self.cam_cycle = 0
        # --- personality state ---
        self.apply_style()
        self.attack_threshold = self.cfg["attack_supply"]
        self.base_attention = self.cfg.get("attention", 1.0)
        self.tilt = 0.0                 # 0..1, rises after lost fights, fades over a few minutes
        self.tilt_t = 0.0
        self.chat_queue = []            # (time to send, text)
        self.chat_sent = 0
        self.chat_last = -99.0
        self.chat_seen = 0              # how many chat messages from the game we already read
        self.chat_events = set()        # one-off events already commented on
        self.typing_until = -1.0
        self.greeted = False
        self.incident = None            # current harassment incident: dict(start, noticed_at, reaction, ...)
        self.incident_end = -99.0
        self.waves_failed = 0
        self.lost_since = None          # when the "game is lost" condition first became true
        self.samples = []               # one snapshot every 10 game seconds, for the score screen
        self.sample_t = -99.0
        self.result = None
        self.workers_prev = (0.0, 12)
        self.kills_prev = (0.0, 0, 0)

    # ------------------------------------------------------------------ personality
    def apply_style(self):
        """Bend the level's numbers toward this bot's playstyle. The supply/worker/production curves
        still hold it to what real players at its MMR manage, so style changes shape, not strength."""
        cfg, style = self.cfg, self.profile["style"]
        cfg["third_base_time"] = dict(cfg["third_base_time"])
        self.worker_mult = 1.0
        self.harass_always = False
        self.turtle = False
        if style == "macro":
            for r in cfg["third_base_time"]:
                cfg["third_base_time"][r] *= 0.84
            cfg["max_bases"] += 1
            cfg["max_workers"] += 6
            cfg["attack_supply"] = int(cfg["attack_supply"] * 1.35)
            cfg["cheese_chance"] = 0.0
            self.worker_mult = 1.07
        elif style == "allin":
            self.allin_bases = cfg["max_bases"]
            cfg["max_bases"] = 2
            cfg["max_workers"] = min(cfg["max_workers"], 40)
            cfg["attack_supply"] = max(16, int(cfg["attack_supply"] * 0.7))
            cfg["cheese_chance"] = min(0.5, cfg["cheese_chance"] * 1.5)
            self.worker_mult = 0.92
        elif style == "turtle":
            cfg["attack_supply"] = int(cfg["attack_supply"] * 1.6)
            cfg["cheese_chance"] = 0.0
            self.turtle = True
        elif style == "harass":
            self.harass_always = cfg["mmr"] >= 2200
            cfg["harass_size"] = 4 if cfg["mmr"] < 3600 else 6
        elif style == "cheese":
            cfg["cheese_chance"] = 0.8
        elif style == "timing":
            cfg["attack_supply"] = max(16, int(cfg["attack_supply"] * 0.85))

    def update_mood(self):
        """Attention right now = the level's attention, cut by tilt, by typing, and by being harassed."""
        dt = max(0.0, self.time - self.tilt_t)
        self.tilt_t = self.time
        self.tilt = max(0.0, self.tilt - dt / 150.0)       # a full tilt fades in ~2.5 minutes
        mult = 1.0 - 0.45 * self.tilt
        if self.incident and self.incident.get("noticed"):
            # defending a drop eats attention: a lot at low ranks, barely any at the top
            mult *= 0.55 + 0.45 * self.base_attention
        self.cfg["attention"] = max(0.15, self.base_attention * mult)

    def chat_line(self, event: str):
        lines = (self.profile.get("lines") or {}).get(event)
        if not lines:
            lines = CHAT.get(event, {}).get(self.profile["manner"], [])
        return random.choice(lines) if lines else None

    def say(self, event: str, chance: float = 1.0, delay=(1.5, 5.0), once: bool = True, force: bool = False):
        """Queue a chat line for something that just happened. Rate-limited by how talkative it is."""
        if once and event in self.chat_events:
            return
        if once:
            self.chat_events.add(event)
        talk = float(self.profile.get("talk", 0.3))
        limit = next(n for cap, n in TALK_LIMIT if talk < cap)
        if not force:
            if self.chat_sent + len(self.chat_queue) >= limit:
                return
            if random.random() > chance * (0.35 + talk):
                return
            if self.time - self.chat_last < 12:
                return
        text = self.chat_line(event)
        if text:
            self.chat_queue.append((self.time + random.uniform(*delay), text))

    async def run_chat(self):
        # read what the other player typed and answer like a person would
        try:
            for msg in self.state.chat:
                if msg.player_id == self.player_id:
                    continue
                text = msg.message.strip().lower()
                words = set(text.replace("!", " ").replace(".", " ").replace("?", " ").split())
                if not self.greeted and self.time < 90 and (words & set(GREET_WORDS) or text in GREET_WORDS):
                    self.greeted = True
                    self.chat_queue = [q for q in self.chat_queue if q[1] not in CHAT["greet"][self.profile["manner"]]]
                    self.say("greet_reply", chance=1.6, delay=(1.0, 3.0), once=False, force=random.random() < 0.8)
                elif words & {"gg", "ggwp", "ggs"} and self.time > 120:
                    self.say("gg_reply", chance=1.6, delay=(0.3, 1.2), force=True)
                elif words & set(BM_WORDS):
                    self.say("bm_reply", chance=1.2, delay=(2.0, 5.0))
                elif text in ("?", "??", "???"):
                    self.say("question", chance=0.8)
        except Exception:
            pass
        if self.chat_queue and self.time >= self.chat_queue[0][0]:
            _, text = self.chat_queue.pop(0)
            self.chat_sent += 1
            self.chat_last = self.time
            # people stop macroing while they type
            self.typing_until = self.time + 0.6 + 0.14 * len(text) * (1.6 - self.base_attention)
            await self.chat_send(text)

    def watch_game_events(self):
        """Things a person would react to: getting rushed, a fight won or lost, workers dying to harassment."""
        t = self.time
        if not self.greeted and "greet" not in self.chat_events and t > 1:
            self.say("greet", chance=1.5, delay=(1.0, 7.0))
        # early rush / proxy / cannons at home
        if t < 270 and "cheesed" not in self.chat_events:
            near = self.threats_near_bases()
            army_near = near.filter(lambda e: e.type_id not in WORKERS).amount
            proxies = self.enemy_structures.filter(lambda s: s.distance_to(self.start_location) < 45).amount
            if army_near >= 4 or (proxies and t < 240) or (near.of_type(WORKERS).amount >= 5):
                self.say("cheesed", chance=1.1, delay=(2.0, 8.0))
        # fights, from the score: value killed vs value lost over the last 25 seconds
        try:
            sc = self.state.score
            killed = sc.killed_minerals_army + sc.killed_vespene_army
            lost = sc.lost_minerals_army + sc.lost_vespene_army
        except Exception:
            killed = lost = 0
        pt, pk, pl = self.kills_prev
        if t - pt >= 25:
            dk, dl = killed - pk, lost - pl
            self.kills_prev = (t, killed, lost)
            big = 500 + 0.25 * self.cfg.get("mmr", 3000)
            if dk + dl >= big:
                if dk > 1.8 * max(dl, 150):
                    self.say("won_fight", chance=0.5, once=False)
                    self.tilt = max(0.0, self.tilt - 0.2)
                elif dl > 1.6 * max(dk, 150):
                    self.say("lost_fight", chance=0.75, once=False)
                    self.tilt = min(1.0, self.tilt + 0.25 + 0.55 * float(self.profile.get("tilt", 0.3)))
        # worker losses while enemies are in the mineral line
        wt, wn = self.workers_prev
        if t - wt >= 20:
            now_w = self.workers.amount
            if wn - now_w >= 5 and self.incident:
                self.say("harassed", chance=0.8, once=False)
                self.tilt = min(1.0, self.tilt + 0.3 * float(self.profile.get("tilt", 0.3)))
            self.workers_prev = (t, now_w)
        if t > 20 * 60:
            self.say("long_game", chance=0.5)

    def mineral_line_threats(self):
        """Enemy fighting units right in a mineral line or on top of a base."""
        ths = self.townhalls
        if not ths:
            return self.enemy_units.subgroup([])
        return self.enemy_units.filter(
            lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS and not e.is_snapshot
            and any(e.distance_to(th) < 11 for th in ths))

    def track_harassment(self):
        """Open / close a harassment incident and decide once how this player reacts to it.
        Real players notice late, and low ranks either ignore a drop or throw everything at it."""
        t = self.time
        raid = self.mineral_line_threats()
        army = self.army_units()
        if not raid:
            if self.incident and t - self.incident["last_seen"] > 6:
                self.end_incident()
            return
        att = self.base_attention
        if self.incident is None:
            if t - self.incident_end < 8:
                delay = 0.0
            else:
                delay = random.uniform(0.4, 1.4) * (1 - att) * 12      # ~0s pro, ~3s plat, ~6s+ bronze
            panic = float(self.profile.get("panic", 0.4))
            roll = random.random()
            p_over = min(0.75, panic * (1.15 - att) * 1.6)              # pull everything home for a small raid
            p_ignore = max(0.0, 0.45 * (0.8 - att)) * (1 - panic)       # keeps macroing/attacking, loses workers
            reaction = "overreact" if roll < p_over else ("ignore" if roll < p_over + p_ignore else "proper")
            wroll = random.random()
            if att < 0.8:
                workers = "drill" if wroll < 0.25 + 0.4 * panic else "stay"
            else:
                workers = "flee" if wroll < 0.35 + 0.5 * att else "stay"
            self.incident = dict(start=t, last_seen=t, notice_at=t + delay, noticed=False, reaction=reaction,
                                 workers=workers, pulled=set(), pos=raid.center)
            self.log(f"{self.time_formatted} harassment in the mineral line ({raid.amount} units): "
                     f"reaction={reaction} workers={workers} notice in {delay:.1f}s")
        inc = self.incident
        inc["last_seen"] = t
        inc["pos"] = raid.center
        if not inc["noticed"]:
            if t >= inc["notice_at"] or (army and army.closest_distance_to(raid.center) < 12):
                inc["noticed"] = True
                if inc["reaction"] == "ignore":
                    inc["notice_at"] = t + random.uniform(8, 20)      # gets around to it eventually
                    inc["noticed"] = False
                    inc["reaction"] = "proper"
                    return
            else:
                return
        # workers: low ranks pull the boys, high ranks run the line to another base
        raid_supply = sum(self.calculate_supply_cost(u.type_id) for u in raid)
        ground = raid.filter(lambda e: not e.is_flying)
        if inc["workers"] == "drill" and ground and raid_supply <= 10 and t - inc["start"] < 25:
            target = ground.closest_to(inc["pos"])
            for w in self.workers.closer_than(9, inc["pos"]):
                if w.tag not in inc["pulled"] and len(inc["pulled"]) < 14:
                    inc["pulled"].add(w.tag)
                if w.tag in inc["pulled"]:
                    w.attack(target)
        elif inc["workers"] == "flee" and t - inc["start"] < 30:
            safe = self.townhalls.ready.filter(lambda th: th.distance_to(inc["pos"]) > 18)
            if safe and self.mineral_field:
                dest = self.mineral_field.closest_to(safe.closest_to(inc["pos"]))
                for w in self.workers.closer_than(9, inc["pos"]):
                    if w.tag not in inc["pulled"]:
                        inc["pulled"].add(w.tag)
                        w.gather(dest)

    def end_incident(self):
        inc, self.incident = self.incident, None
        self.incident_end = self.time
        if inc and inc["pulled"] and self.mineral_field and self.townhalls.ready:
            for w in self.workers.tags_in(inc["pulled"]):
                th = self.townhalls.ready.closest_to(w)
                w.gather(self.mineral_field.closest_to(th))

    def noticed_threats(self):
        """Threats near bases this player has actually noticed yet (see track_harassment)."""
        threats = self.threats_near_bases()
        if not threats:
            return threats
        # It takes a moment to register that the base is under attack: longer the lower the rank.
        now = self.time
        if getattr(self, "threat_first", None) is None or now - getattr(self, "threat_last", -99) > 8:
            self.threat_first = now
            self.threat_lag = self.cfg.get("decide", 0) * random.uniform(0.6, 1.4)
        self.threat_last = now
        if now - self.threat_first < self.threat_lag:
            return threats.subgroup([])
        inc = self.incident
        if inc and not inc["noticed"]:
            # only the part of the attack that isn't the unnoticed raid
            return threats.filter(lambda e: e.distance_to(inc["pos"]) > 13)
        return threats

    def take_sample(self):
        if self.time - self.sample_t < 10:
            return
        self.sample_t = self.time
        try:
            sc = self.state.score
            army = self.army_units()
            self.samples.append(dict(
                t=round(self.time), sup=int(self.supply_used), cap=int(self.supply_cap),
                wrk=int(self.supply_workers), min=int(self.minerals), gas=int(self.vespene),
                inc_m=int(sc.collection_rate_minerals), inc_g=int(sc.collection_rate_vespene),
                army=int(self.unit_value(army)),
                built=int(sc.used_minerals_army + sc.used_vespene_army + sc.lost_minerals_army + sc.lost_vespene_army),
                lost=int(sc.lost_minerals_army + sc.lost_vespene_army),
                killed=int(sc.killed_minerals_army + sc.killed_vespene_army),
                bases=int(self.townhalls.amount), tilt=round(self.tilt, 2), acts=getattr(self, "action_count", 0),
            ))
        except Exception:
            pass

    async def turtle_defense(self):
        """Turtle style: static defense at the natural, more of it as the game goes on."""
        if self.bases() < 2 or self.time < 230 or self.minerals < 150:
            return
        nat = self.townhalls.closest_to(self.natural)
        want = 2 if self.time < 480 else 4
        spot = nat.position.towards(self.game_info.map_center, 6).random_on_distance(3)
        if self.race == Race.Terran:
            if self.structures(T.BARRACKS).ready and self.structures(T.BUNKER).amount + self.already_pending(T.BUNKER) < min(2, want):
                await self.build(T.BUNKER, near=spot)
            elif self.structures(T.ENGINEERINGBAY).ready and self.structures(T.MISSILETURRET).amount < want:
                await self.build(T.MISSILETURRET, near=nat.position.random_on_distance(6))
        elif self.race == Race.Zerg:
            if self.structures(T.SPAWNINGPOOL).ready and self.structures(T.SPINECRAWLER).amount + self.already_pending(T.SPINECRAWLER) < want:
                await self.build(T.SPINECRAWLER, near=spot)
        else:
            if not self.structures(T.FORGE):
                pylons = self.structures(T.PYLON).ready
                if pylons and not self.already_pending(T.FORGE) and self.can_afford(T.FORGE):
                    await self.build(T.FORGE, near=pylons.closest_to(self.start_location).position.towards(self.game_info.map_center, 3))
            elif self.structures(T.FORGE).ready:
                if not self.structures(T.PYLON).closer_than(7, spot):
                    if not self.already_pending(T.PYLON):
                        await self.build(T.PYLON, near=spot)
                elif self.structures(T.PHOTONCANNON).amount + self.already_pending(T.PHOTONCANNON) < want:
                    await self.build(T.PHOTONCANNON, near=spot)
                elif self.structures(T.CYBERNETICSCORE).ready and self.structures(T.SHIELDBATTERY).amount < 2:
                    await self.build(T.SHIELDBATTERY, near=spot)

    # ------------------------------------------------------------------ setup
    async def on_before_start(self):
        # With Race.Random the API reports Random; work out the real race from the townhall.
        th = self.townhalls.first.type_id if self.townhalls else None
        if th == T.COMMANDCENTER:
            self.race = Race.Terran
        elif th == T.HATCHERY:
            self.race = Race.Zerg
        elif th == T.NEXUS:
            self.race = Race.Protoss

    async def on_start(self):
        self.client.game_step = self.cfg["game_step"]
        exps = sorted(self.expansion_locations_list, key=lambda p: p.distance_to(self.start_location))
        self.my_expansions = exps
        self.natural = exps[1] if len(exps) > 1 else self.start_location
        self.enemy_start = self.enemy_start_locations[0]
        self.scout_targets = sorted(exps, key=lambda p: p.distance_to(self.enemy_start))
        self.log(f"Game start: {self.race.name} at level {self.level_name}")

    def log(self, msg: str):
        try:
            os.makedirs(self.log_path, exist_ok=True)
            with open(os.path.join(self.log_path, "kurobot_log.txt"), "a") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
        except Exception:
            pass

    async def on_end(self, game_result: Result):
        self.result = game_result
        self.take_sample_final()
        self.log(f"Game end: {game_result} as {self.race.name} ({self.level_name}) at {self.time_formatted}")

    # ------------------------------------------------------------------ main loop
    async def maybe_gg(self) -> bool:
        """Type gg and leave once the game is clearly lost. Before 5:00 only a rage quit can end it."""
        if getattr(self, "left_game", False):
            return False
        if self.time < 300 and await self.maybe_ragequit():
            return True
        if self.time < 240:
            return False
        army = self.army_units()
        army_supply = sum(self.calculate_supply_cost(u.type_id) for u in army)
        workers = self.workers.amount
        enemy_army = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS)
        # What it has seen of the enemy army lately (it only knows what is on its screen).
        mine = self.unit_value(army)
        seen_now = self.unit_value(enemy_army)
        self.enemy_seen = [(t, v) for t, v in getattr(self, "enemy_seen", []) if self.time - t < 90] + [(self.time, seen_now)]
        seen = max(v for _, v in self.enemy_seen)
        self.peak_workers = max(getattr(self, "peak_workers", 12), workers)
        lost = False
        if workers == 0 and (not self.townhalls or self.minerals < 50):
            lost = True
        elif hopeless(self.time, workers, self.peak_workers, self.minerals, army_supply, mine, seen):
            lost = True
        elif workers <= 3 and army_supply < 8 and self.minerals < 400:
            lost = True
        elif not self.townhalls and army_supply < 20:
            lost = True
        elif self.cfg["micro"] >= 1 and self.time > 360:
            # Plat+: down to one base, few workers, and outclassed by what it can see.
            if (self.townhalls.amount <= 1 and workers < 14 and enemy_army
                    and self.unit_value(enemy_army) > 3 * max(1, self.unit_value(army))):
                lost = True
        gg = self.profile.get("gg", "normal")
        if not lost and gg in ("early", "ragequit") and self.time > 330:
            # Gives up sooner: army gone, clearly outnumbered, and the enemy is in its base.
            in_base = self.threats_near_bases().filter(lambda e: e.type_id not in WORKERS)
            if (army_supply < 8 and in_base and self.unit_value(in_base) > 1100
                    and self.unit_value(enemy_army) > 4 * max(1, self.unit_value(army)) and self.minerals < 600):
                lost = True
        if not lost:
            self.lost_since = None
            return False
        if self.lost_since is None:
            self.lost_since = self.time
            # "never" players hang on a while and leave without a word; everyone else takes a moment to accept it
            self.leave_delay = random.uniform(20, 35) if gg == "never" else random.uniform(1.5, 6.0)
        if self.time - self.lost_since < self.leave_delay:
            return False
        self.left_game = True
        self.log(f"{self.time_formatted} gg ({gg}): workers={workers} army_supply={army_supply:.0f} bases={self.townhalls.amount}")
        text = None
        if gg == "ragequit":
            text = self.chat_line("gg_lose") if random.random() < 0.35 else None      # usually just leaves
        elif gg == "never":
            text = None
        else:
            text = self.chat_line("gg_lose") or "gg"
        if text:
            await self.chat_send(text)
        self.take_sample_final()
        await self.client.leave()
        return True

    async def maybe_ragequit(self) -> bool:
        """Real ladder variance: some people just leave early when the opener goes wrong -
        a failed cheese, a pile of dead workers, the first army thrown away. Who does it depends
        on the player (gg habit, how tilt-prone, how salty)."""
        t = self.time
        if not hasattr(self, "rq"):
            gg = self.profile.get("gg", "normal")
            base = {"ragequit": 0.55, "early": 0.30, "normal": 0.07, "never": 0.0}.get(gg, 0.07)
            base *= 0.6 + float(self.profile.get("tilt", 0.3))
            if self.profile["manner"] in ("salty", "toxic"):
                base *= 1.3
            # fewer tantrums at the top of the ladder
            base *= 1.0 if self.cfg.get("mmr", 3000) < 4400 else 0.5
            self.rq = dict(chance=min(0.85, base), seen=set(), leave_at=None, line=None, peak_workers=12,
                           oops=(random.random() < 0.007 and gg != "never"), oops_at=random.uniform(12, 50))
        rq = self.rq
        if rq["leave_at"] is not None:
            if t >= rq["leave_at"]:
                self.left_game = True
                self.ragequit = True
                self.log(f"{self.time_formatted} rage quit ({rq['why']})")
                if rq["line"]:
                    await self.chat_send(rq["line"])
                self.take_sample_final()
                await self.client.leave()
                return True
            return False
        if rq["oops"] and t >= rq["oops_at"]:
            rq.update(leave_at=t + 2.5, why="left at the start", line=self.chat_line("oops"))
            return False
        if t < 45:
            return False
        workers = self.workers.amount
        rq["peak_workers"] = max(rq["peak_workers"], workers)
        trigger = None
        if "workers" not in rq["seen"] and rq["peak_workers"] - workers >= 6 and workers < 0.65 * rq["peak_workers"]:
            trigger = "workers"
        elif "cheese" not in rq["seen"] and getattr(self, "cheese_failed", False):
            trigger = "cheese"
        elif "army" not in rq["seen"] and t > 150:
            try:
                sc = self.state.score
                lost = sc.lost_minerals_army + sc.lost_vespene_army
                killed = sc.killed_minerals_army + sc.killed_vespene_army
            except Exception:
                lost = killed = 0
            army_supply = sum(self.calculate_supply_cost(u.type_id) for u in self.army_units())
            if lost >= 450 and lost > 2.5 * max(killed, 100) and army_supply <= 3:
                trigger = "army"
        if trigger:
            rq["seen"].add(trigger)
            why = {"workers": "lost a pile of workers early", "cheese": "the cheese failed",
                   "army": "threw away the first army"}[trigger]
            if random.random() < rq["chance"]:
                line = self.chat_line("rage") if random.random() < 0.6 else None
                rq.update(leave_at=t + random.uniform(2, 9), why=why, line=line)
            else:
                self.tilt = min(1.0, self.tilt + 0.4 * float(self.profile.get("tilt", 0.3)))
        return False

    def take_sample_final(self):
        self.sample_t = -99.0
        self.take_sample()

    async def _safe(self, name, coro_or_fn):
        """Run one part of the step; an error in one part (logged once per 30s) never freezes the rest."""
        try:
            r = coro_or_fn()
            if hasattr(r, "__await__"):
                await r
        except Exception:
            last = getattr(self, "_err_times", {}).get(name, -99)
            self._err_times = getattr(self, "_err_times", {})
            if self.time - last > 30:
                self._err_times[name] = self.time
                self.log(f"Error in {name}:\n" + traceback.format_exc())

    def look_at(self, pos):
        try:
            self.cam_events.append((self.time, Point2(pos)))
            self.cam_events = self.cam_events[-12:]
        except Exception:
            pass

    async def human_camera(self):
        """Move the camera like a player would, so a replay of the bot is watchable:
        fights first, then whatever it just built/warped/injected, then a sweep of its bases."""
        lvl = self.cfg["micro"]
        interval = {0: 2.6, 1: 1.9, 2: 1.3, 3: 0.9}.get(lvl, 1.3)
        if self.time - self.last_cam < interval:
            return
        self.last_cam = self.time
        target = None
        army = self.army_units()
        if army:
            fighting = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS
                                               and e.distance_to(army.closest_to(e)) < 12)
            if fighting:
                target = fighting.center
        threats = self.threats_near_bases()
        if target is None and threats:
            target = threats.center
        if target is None:
            recent = [p for t, p in self.cam_events if self.time - t < 4]
            if recent:
                target = recent[-1]
                self.cam_events = [(t, p) for t, p in self.cam_events if p != target]
        if target is None:
            # macro sweep: main -> other bases -> army (lower ranks stare at their main more)
            spots = [self.start_location] + [th.position for th in self.townhalls if th.distance_to(self.start_location) > 10]
            if army and (self.attacking or lvl >= 2):
                spots.append(army.center)
            self.cam_cycle += 1
            target = spots[self.cam_cycle % len(spots)]
        await self.client.move_camera(target)

    async def on_unit_created(self, unit):
        if unit.type_id in (T.SCV, T.PROBE, T.DRONE):
            self.worker_born[unit.tag] = self.time

    async def on_step(self, iteration: int):
        self.last_step_wall = time.time()       # heartbeat for the match runner's freeze watchdog
        # A crash here would forfeit the game (free win for the player), so nothing may escape.
        try:
            await self._step(iteration)
        except Exception:
            self.error_count = getattr(self, "error_count", 0) + 1
            if self.error_count <= 20:
                self.log("Error in step:\n" + traceback.format_exc())

    async def _step(self, iteration: int):
        # Fair information only: the API reports burrowed enemy units a human could not see.
        hidden = self.enemy_units.filter(lambda e: e.is_burrowed and not e.is_revealed)
        if hidden:
            self.enemy_units = self.enemy_units.tags_not_in(hidden.tags)
        try:
            if await self.maybe_gg():
                return
        except Exception:
            self.log("Error in gg check:\n" + traceback.format_exc())
        await self._safe("chat", self.run_chat)
        self.take_sample()
        if not self.townhalls:
            # Lost every base: throw everything at the enemy.
            for u in self.units.exclude_type(NON_ARMY):
                u.attack(self.enemy_start)
            return

        await self._safe("mood", self.update_mood)
        await self._safe("events", self.watch_game_events)
        await self._safe("harassment", self.track_harassment)

        if self.time - self.last_distribute > 3 + 30 * (1 - self.cfg.get("attention", 1.0)):
            self.last_distribute = self.time
            await self._safe("distribute", self.human_distribute)

        await self._safe("track", self.track_enemy)
        if self.cfg["scout"]:
            await self._safe("scout", self.do_scouting)

        if self.time - self.last_macro >= self.cfg["macro_interval"]:
            self.last_macro = self.time
            # Humans below masters lose track of macro while doing other things:
            # missed SCV rounds, late depots (= supply blocks), idle production.
            self.distracted = random.random() > self.cfg.get("attention", 1.0) or self.time < self.typing_until
            if self.turtle and not self.cheese and not self.distracted:
                await self._safe("turtle", self.turtle_defense)
            if not self.cheese_picked:
                await self._safe("pick_cheese", self.pick_cheese)
            if self.cfg["react"]:
                await self._safe("react", self.react_to_enemy)
            if self.cheese:
                await self._safe("cheese", self.run_cheese)
            elif self.race == Race.Terran:
                await self._safe("terran_macro", self.terran_macro)
            elif self.race == Race.Zerg:
                await self._safe("zerg_macro", self.zerg_macro)
            else:
                await self._safe("protoss_macro", self.protoss_macro)

        # Zerg injects run every step but are skipped randomly at low levels.
        if self.race == Race.Zerg:
            await self._safe("injects", self.zerg_injects)
            await self._safe("creep", self.spread_creep_tumors)

        if self.time - self.last_army >= self.cfg["army_interval"]:
            self.last_army = self.time
            await self._safe("army", self.army_control)

        await self._safe("camera", self.human_camera)
        if os.environ.get("KUROBOT_DEBUG") and self.time - getattr(self, "_dbg_t", -99) >= 30:
            self._dbg_t = self.time
            self.log(f"DBG {self.time_formatted} sup {self.supply_used}/{self.supply_cap} target {supply_target(self.cfg.get('mmr', 3000), self.time):.0f} "
                     f"wrk {self.supply_workers} min {self.minerals} gas {self.vespene} larva {self.larva.amount if self.race == Race.Zerg else '-'} "
                     f"cheese {self.cheese} attack {self.attacking} distracted {getattr(self, 'distracted', None)}")

    # ------------------------------------------------------------------ cheese openers
    CHEESES = {Race.Terran: ["proxy_rax"], Race.Zerg: ["pool12"], Race.Protoss: ["proxy_gates", "cannon"]}
    CHEESE_END = {"proxy_rax": 330, "pool12": 270, "proxy_gates": 330, "cannon": 300, "dt": 560}

    def pick_cheese(self):
        self.cheese_picked = True
        forced = os.environ.get("KUROBOT_FORCE_CHEESE")      # testing only
        if forced is not None:
            self.cheese = forced or None
            if not self.cheese:
                return
        if forced or random.random() < self.cfg.get("cheese_chance", 0):
            options = [forced] if forced else list(self.CHEESES[self.race])
            if self.race == Race.Protoss and self.cfg["micro"] >= 1 and not forced:
                options += ["dt", "dt"]   # DT rush: common from plat to diamond (Cecio's 4k series)
            self.cheese = random.choice(options)
            self.cheese_used = self.cheese
            # proxy spot: a base near the enemy but out of their natural's sight
            exps = sorted(self.expansion_locations_list, key=lambda p: p.distance_to(self.enemy_start))
            spot = exps[min(3, len(exps) - 1)]
            self.cheese_spot = spot.towards(self.game_info.map_center, 6)
            if self.cheese == "cannon":
                self.cheese_spot = self.enemy_start.towards(self.game_info.map_center, 7)
            # rushes attack with whatever they have; the DT opener keeps its stalkers home until DTs
            self.attack_threshold = 4 if self.cheese != "dt" else 999
            self.log(f"Cheese opener: {self.cheese}")

    async def human_distribute(self, resource_ratio: float = 2) -> None:
        """Library distribute_workers, made human: builders sit idle a while, bases run oversaturated before transfers."""
        if not self.mineral_field or not self.workers or not self.townhalls.ready:
            return
        att = self.cfg.get("attention", 1.0)
        now = self.time
        idle = self.workers.idle
        for w in idle:
            if w.tag not in self.idle_since:
                # how long this worker will sit before the player notices it (0 for pros, up to ~70s in bronze)
                # only workers that were off doing something (building, scouting) get forgotten;
                # freshly made workers go straight to the minerals like the real game rally
                fresh = now < 20 or now - self.worker_born.get(w.tag, -99) < 8
                delay = 0 if fresh else random.uniform(0.3, 1.0) * (1 - att) * 140
                self.idle_since[w.tag] = (now, delay)
        idle_tags = set(idle.tags)
        for tag in list(self.idle_since):
            if tag not in idle_tags:
                del self.idle_since[tag]
        worker_pool = idle.filter(lambda w: now - self.idle_since[w.tag][0] >= self.idle_since[w.tag][1])
        slack = int(round((1 - att) * 14))   # extra workers left on a mineral line before anyone transfers them
        bases = self.townhalls.ready
        gas_buildings = self.gas_buildings.ready

        # Gas first. Everyone sends workers into a finished gas building; lower ranks take a few
        # seconds to notice. (Before, gas only ever got idle or surplus workers, so a base that was
        # not over-saturated could leave its gas empty for minutes and the whole build stalled.)
        mineral_tags = {m.tag for m in self.mineral_field if any(m.distance_to(b) <= 8 for b in bases)}
        for g in gas_buildings:
            if not g.vespene_contents or g.surplus_harvesters >= 0:
                self.gas_short_since.pop(g.tag, None)
                continue
            since = self.gas_short_since.setdefault(g.tag, now)
            if now - since < (1 - att) * 15:
                continue
            free = self.workers.filter(lambda w: w.order_target in mineral_tags and not w.is_carrying_resource)
            if not free:
                continue
            for w in free.closest_n_units(g, -g.surplus_harvesters):
                w.gather(g)
            self.gas_short_since[g.tag] = now + 6     # let them arrive before counting again

        # list of places that need more workers
        deficit_mining_places = []

        for mining_place in bases | gas_buildings:
            difference = mining_place.surplus_harvesters
            if not mining_place.has_vespene and 0 < difference <= slack:
                continue
            # perfect amount of workers, skip mining place
            if not difference:
                continue
            if mining_place.has_vespene:
                # get all workers that target the gas extraction site
                # or are on their way back from it
                local_workers = self.workers.filter(
                    lambda unit: unit.order_target == mining_place.tag
                    or (unit.is_carrying_vespene and unit.order_target == bases.closest_to(mining_place).tag)
                )
            else:
                # get tags of minerals around expansion
                local_minerals_tags = {
                    mineral.tag for mineral in self.mineral_field if mineral.distance_to(mining_place) <= 8
                }
                # get all target tags a worker can have
                # tags of the minerals he could mine at that base
                # get workers that work at that gather site
                local_workers = self.workers.filter(
                    lambda unit: unit.order_target in local_minerals_tags
                    or (unit.is_carrying_minerals and unit.order_target == mining_place.tag)
                )
            # too many workers
            if difference > 0:
                for worker in local_workers[:difference]:
                    worker_pool.append(worker)
            # too few workers
            # add mining place to deficit bases for every missing worker
            else:
                deficit_mining_places += [mining_place for _ in range(-difference)]

        # prepare all minerals near a base if we have too many workers
        # and need to send them to the closest patch
        all_minerals_near_base = []
        if len(worker_pool) > len(deficit_mining_places):
            all_minerals_near_base = [
                mineral
                for mineral in self.mineral_field
                if any(mineral.distance_to(base) <= 8 for base in self.townhalls.ready)
            ]
        # distribute every worker in the pool
        for worker in worker_pool:
            # as long as have workers and mining places
            if deficit_mining_places:
                # choose only mineral fields first if current mineral to gas ratio is less than target ratio
                if self.vespene and self.minerals / self.vespene < resource_ratio:
                    possible_mining_places = [place for place in deficit_mining_places if not place.vespene_contents]
                # else prefer gas
                else:
                    possible_mining_places = [place for place in deficit_mining_places if place.vespene_contents]
                # if preferred type is not available any more, get all other places
                if not possible_mining_places:
                    possible_mining_places = deficit_mining_places
                # find closest mining place
                current_place = min(deficit_mining_places, key=lambda place: place.distance_to(worker))
                # remove it from the list
                deficit_mining_places.remove(current_place)
                # if current place is a gas extraction site, go there
                if current_place.vespene_contents:
                    worker.gather(current_place)
                # if current place is a gas extraction site,
                # go to the mineral field that is near and has the most minerals left
                else:
                    local_minerals = (
                        mineral for mineral in self.mineral_field if mineral.distance_to(current_place) <= 8
                    )
                    # local_minerals can be empty if townhall is misplaced
                    target_mineral = max(local_minerals, key=lambda mineral: mineral.mineral_contents, default=None)
                    if target_mineral:
                        worker.gather(target_mineral)
            # more workers to distribute than free mining spots
            # send to closest if worker is doing nothing
            elif worker.is_idle and all_minerals_near_base:
                target_mineral = min(all_minerals_near_base, key=lambda mineral: mineral.distance_to(worker))
                worker.gather(target_mineral)
            else:
                # there are no deficit mining places and worker is not idle
                # so dont move him
                pass

    # ---------------- human APM ----------------
    # In-game APM of real players by MMR (LotV real-time minutes). Pros spike far higher in fights,
    # but their average sits around 300.
    APM_TARGET = [(1500, 60), (2000, 75), (2500, 90), (3000, 110), (3600, 135), (4200, 155),
                  (4800, 180), (5400, 210), (6000, 240), (6500, 300)]
    MOVE_LIKE = {A.ATTACK, A.MOVE, A.SMART, A.SCAN_MOVE, A.ATTACK_ATTACK, A.MOVE_MOVE, A.HOLDPOSITION, A.STOP}

    def apm_target(self) -> float:
        mmr = self.cfg.get("mmr", 3000)
        pts = self.APM_TARGET
        if mmr <= pts[0][0]:
            return pts[0][1]
        for (m0, a0), (m1, a1) in zip(pts, pts[1:]):
            if mmr <= m1:
                return a0 + (a1 - a0) * (mmr - m0) / (m1 - m0)
        return pts[-1][1]

    def human_filter(self, actions):
        """Drop orders a person wouldn't give: repeats of what a unit is already doing, re-orders of the
        same unit faster than the player's hands, and army orders once the player's APM is used up.
        Economy (building, training, research, abilities) always goes through."""
        now = self.time
        apm = self.apm_target()
        rate = apm / 60.0
        if not hasattr(self, "apm_tokens"):
            self.apm_tokens, self.apm_t, self.last_cmd = rate * 8, now, {}
        self.apm_tokens = min(rate * 8, self.apm_tokens + (now - self.apm_t) * rate)
        self.apm_t = now
        gap = 60.0 / apm * 2.2          # how soon the same unit can be re-ordered (~1.2s plat, ~0.45s pro)

        keep, army = [], []
        for a in actions:
            u = a.unit
            if not u.is_structure and not a.queue and u.orders:
                o = u.orders[0]
                if a.ability in (o.ability.id, o.ability.exact_id):
                    t, ot = a.target, o.target
                    if t is None:
                        continue
                    if isinstance(t, Unit) and ot == t.tag:
                        continue
                    if isinstance(t, Point2) and not isinstance(ot, int) and ot is not None \
                            and t.distance_to(Point2((ot.x, ot.y))) < 3:
                        continue
            if (a.ability in self.MOVE_LIKE and not u.is_structure
                    and u.type_id not in (T.SCV, T.PROBE, T.DRONE, T.MULE)):
                if now - self.last_cmd.get(u.tag, -99) < gap:
                    continue
                army.append(a)
            else:
                keep.append(a)

        def groups(acts):
            g = {}
            for a in acts:
                t = a.target.tag if isinstance(a.target, Unit) else (
                    (round(a.target.x), round(a.target.y)) if a.target is not None else None)
                g.setdefault((a.ability, t, a.queue), []).append(a)
            return list(g.values())

        out = []
        for grp in groups(keep):
            out += grp
            self.apm_tokens -= 2          # a selection + a command in the replay
            self.action_count = getattr(self, "action_count", 0) + 2
        for grp in groups(army):
            if self.apm_tokens < 2:
                continue                  # hands busy: these units keep doing what they were doing
            self.apm_tokens -= 2
            self.action_count = getattr(self, "action_count", 0) + 2
            for a in grp:
                self.last_cmd[a.unit.tag] = now
            out += grp
        return out

    async def _after_step(self) -> int:
        try:
            if self.actions:
                self.actions = self.human_filter(self.actions)
        except Exception:
            self.log("Error in human_filter:\n" + traceback.format_exc())
        return await super()._after_step()

    def end_cheese(self, why: str):
        if why == "failed" or (why == "time" and self.state.score.killed_value_units + self.state.score.killed_value_structures < 300):
            self.cheese_failed = True
        self.log(f"{self.time_formatted} cheese {self.cheese} over ({why}), back to normal macro")
        self.cheese = None
        self.attacking = False
        self.attack_threshold = self.cfg["attack_supply"]
        w = self.workers.find_by_tag(self.cheese_worker) if self.cheese_worker else None
        if w and self.mineral_field:
            w.gather(self.mineral_field.closest_to(self.start_location))

    def cheese_worker_unit(self):
        w = self.workers.find_by_tag(self.cheese_worker) if self.cheese_worker else None
        if w is None and self.workers:
            w = self.workers.closest_to(self.start_location)
            self.cheese_worker = w.tag
            w.move(self.cheese_spot)
        # distribute_workers may send an idle cheese worker back to mining: walk it back out.
        if w and (w.is_idle or w.is_gathering or w.is_returning) and w.distance_to(self.cheese_spot) > 8:
            w.move(self.cheese_spot)
        return w

    async def run_cheese(self):
        c = self.cheese
        if self.time > self.CHEESE_END[c]:
            self.end_cheese("time")
            return
        if c == "proxy_rax":
            await self.cheese_proxy(T.BARRACKS, T.MARINE, T.SUPPLYDEPOT, T.SCV, 2)
        elif c == "proxy_gates":
            await self.cheese_proxy(T.GATEWAY, T.ZEALOT, T.PYLON, T.PROBE, 2)
        elif c == "pool12":
            await self.cheese_pool12()
        elif c == "cannon":
            await self.cheese_cannon()
        elif c == "dt":
            await self.cheese_dt()

    async def cheese_proxy(self, prod: T, unit: T, supply: T, worker: T, n: int):
        if self.supply_workers < 16:
            self.make_workers(worker)
        await self.build_supply(supply)
        w = self.cheese_worker_unit() if self.time > 15 else None
        prods = self.structures(prod)
        busy = w is not None and w.type_id == T.SCV and w.is_constructing_scv
        # money piling up behind two buildings: add a third, then a fourth (it used to sit on 2,000)
        n += (1 if self.minerals > 500 else 0) + (1 if self.minerals > 1100 else 0)
        if w and not busy and self.count_with_pending(prod) < n:
            if prod == T.GATEWAY and not self.structures(T.PYLON).closer_than(12, self.cheese_spot):
                if self.can_afford(T.PYLON) and not self.already_pending(T.PYLON) > (1 if self.supply_left < 3 else 0):
                    pos = await self.find_placement(T.PYLON, self.cheese_spot, max_distance=10)
                    if pos:
                        w.build(T.PYLON, pos)
            elif self.can_afford(prod) and (prod != T.BARRACKS or self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED})):
                near = self.cheese_spot
                if prod == T.GATEWAY:
                    near = self.structures(T.PYLON).closest_to(self.cheese_spot).position
                pos = await self.find_placement(prod, near, max_distance=12, placement_step=2)
                if pos:
                    w.build(prod, pos)
        for b in prods.ready.idle:
            if self.can_afford(unit) and self.supply_left >= 2:
                b.train(unit)
        units = self.units(unit)
        if units.amount >= 4 or (units and self.time > 200):
            self.attacking = True
        if self.time > 200 and not units and not prods:
            self.end_cheese("failed")

    async def cheese_pool12(self):
        pool = self.structures(T.SPAWNINGPOOL)
        if self.supply_workers + self.already_pending(T.DRONE) < 12 and self.larva and self.can_afford(T.DRONE):
            self.train(T.DRONE)
        if not pool and not self.already_pending(T.SPAWNINGPOOL) and self.can_afford(T.SPAWNINGPOOL):
            await self.build(T.SPAWNINGPOOL, near=self.start_location.towards(self.game_info.map_center, 6))
        await self.build_supply(T.OVERLORD)
        if pool.ready:
            for h in self.townhalls.ready.idle:
                if self.units(T.QUEEN).amount + self.already_pending(T.QUEEN) < 1 and self.can_afford(T.QUEEN):
                    h.train(T.QUEEN)
            for _ in range(self.larva.amount):
                if self.can_afford(T.ZERGLING) and self.supply_left >= 1:
                    self.train(T.ZERGLING)
        lings = self.units(T.ZERGLING)
        if lings.amount >= 6:
            self.attacking = True
        if self.time > 200 and pool.ready and not lings:
            self.end_cheese("failed")

    async def cheese_cannon(self):
        if self.supply_workers < 14:
            self.make_workers(T.PROBE)
        home_pylon = self.structures(T.PYLON).closer_than(20, self.start_location)
        if not home_pylon and not self.already_pending(T.PYLON) and self.can_afford(T.PYLON):
            await self.build(T.PYLON, near=self.start_location.towards(self.game_info.map_center, 5))
        if home_pylon.ready and not self.structures(T.FORGE) and not self.already_pending(T.FORGE) and self.can_afford(T.FORGE):
            await self.build(T.FORGE, near=home_pylon.first.position.towards(self.start_location, -3))
        w = self.cheese_worker_unit() if self.time > 20 else None
        if w is None:
            return
        target = self.cheese_spot
        if not self.structures(T.FORGE):
            return
        proxy_pylons = self.structures(T.PYLON).closer_than(14, self.enemy_start)
        if not proxy_pylons and not self.already_pending(T.PYLON) and self.can_afford(T.PYLON):
            pos = await self.find_placement(T.PYLON, target, max_distance=6)
            if pos:
                w.build(T.PYLON, pos)
        elif proxy_pylons.ready and self.structures(T.FORGE).ready:
            cannons = self.structures(T.PHOTONCANNON).closer_than(16, self.enemy_start)
            if cannons.amount + self.already_pending(T.PHOTONCANNON) < 4 and self.can_afford(T.PHOTONCANNON):
                p = proxy_pylons.closest_to(self.enemy_start).position.towards(self.enemy_start, 3)
                pos = await self.find_placement(T.PHOTONCANNON, p, max_distance=5)
                if pos:
                    w.build(T.PHOTONCANNON, pos)
        done = self.structures(T.PHOTONCANNON).ready.closer_than(16, self.enemy_start)
        if done.amount >= 3 and self.time > 150:
            self.end_cheese("cannons up")      # keep the cannons, go back to macro instead of floating
        elif self.time > 240 and not self.structures(T.PHOTONCANNON).closer_than(16, self.enemy_start) and not proxy_pylons:
            self.end_cheese("failed")

    async def cheese_dt(self):
        """1-base-ish DT rush: gate, core, expand late, twilight -> dark shrine, 3 gates, warp 3-4 DTs."""
        self.make_workers(T.PROBE)
        await self.build_supply(T.PYLON)
        self.chrono()
        pylons = self.structures(T.PYLON).ready
        if not pylons:
            return
        near = pylons.closest_to(self.start_location).position.towards(self.game_info.map_center, 3).random_on_distance((1, 5))
        gates = self.structures.of_type({T.GATEWAY, T.WARPGATE})
        core = self.structures(T.CYBERNETICSCORE)
        if not gates and self.can_afford(T.GATEWAY):
            await self.build(T.GATEWAY, near=near)
        if gates:
            self.take_gas(2)
        if gates.ready and not core and self.can_afford(T.CYBERNETICSCORE):
            await self.build(T.CYBERNETICSCORE, near=near)
        if core.ready:
            self.research_list([U.WARPGATERESEARCH])
            if not self.structures(T.TWILIGHTCOUNCIL) and self.can_afford(T.TWILIGHTCOUNCIL):
                await self.build(T.TWILIGHTCOUNCIL, near=near)
            if self.time > 150 and self.bases() < 2 and self.can_afford(T.NEXUS):
                await self.expand()
        if self.structures(T.TWILIGHTCOUNCIL).ready and not self.structures(T.DARKSHRINE) and self.can_afford(T.DARKSHRINE):
            await self.build(T.DARKSHRINE, near=near)
        if self.structures(T.DARKSHRINE) and gates.amount < 3 and self.can_afford(T.GATEWAY):
            await self.build(T.GATEWAY, near=near)
        if self.already_pending_upgrade(U.WARPGATERESEARCH) == 1:
            for g in self.structures(T.GATEWAY).ready.idle:
                g(A.MORPH_WARPGATE)
        # a couple of stalkers to hold the front until DTs
        for g in self.structures(T.GATEWAY).ready.idle:
            if self.units(T.STALKER).amount < 2 and self.can_afford(T.STALKER):
                g.train(T.STALKER)
        if self.structures(T.DARKSHRINE).ready:
            wgs = self.structures(T.WARPGATE).ready
            if wgs:
                abilities = await self.get_available_abilities(wgs)
                pylon = pylons.closest_to(self.enemy_start)
                for wg, abil in zip(wgs, abilities):
                    if A.WARPGATETRAIN_DARKTEMPLAR in abil and self.can_afford(T.DARKTEMPLAR) and self.supply_left >= 2:
                        pos = await self.find_placement(A.WARPGATETRAIN_STALKER, pylon.position.random_on_distance(4), placement_step=1)
                        if pos:
                            wg.warp_in(T.DARKTEMPLAR, pos)
        dts = self.units(T.DARKTEMPLAR)
        if dts.amount >= 2:
            self.attacking = True
            # DTs go for workers, not the front
            for dt in dts:
                workers = self.enemy_units.of_type(WORKERS).closer_than(15, dt)
                dt.attack(workers.closest_to(dt) if workers else self.enemy_start)

    # ------------------------------------------------------------------ shared macro helpers
    ONE_ONLY = {
        T.SPAWNINGPOOL, T.ROACHWARREN, T.HYDRALISKDEN, T.CYBERNETICSCORE, T.FORGE,
        T.TWILIGHTCOUNCIL, T.ROBOTICSBAY, T.ARMORY,
    }

    def en_route(self, t: T) -> int:
        """Workers walking to place a building that doesn't exist yet."""
        ability = self.game_data.units[t.value].creation_ability
        if ability is None:
            return 0
        aid = ability.exact_id
        return sum(1 for w in self.workers for o in w.orders
                   if o.ability.exact_id == aid and isinstance(o.target, Point2))

    def count_with_pending(self, t: T) -> int:
        # already_pending() also counts buildings under construction, which self.structures()
        # already includes -> every building in progress was counted twice and the bots underbuilt.
        n = self.structures(t).amount + self.en_route(t)
        if t in LIFTABLE:
            n += self.structures(LIFTABLE[t][0]).amount
        return n

    async def build(self, building, near, *args, **kwargs):
        """Same as BotAI.build, but never double-orders a building while a worker walks to it."""
        if self.time - self.order_times.get(building, -99) < 8:
            return False
        if building in self.ONE_ONLY and self.count_with_pending(building) > 0:
            return False
        if not self.prod_room(building):
            return False
        ok = await super().build(building, near, *args, **kwargs)
        if ok:
            self.order_times[building] = self.time
            self.look_at(near.position if hasattr(near, "position") else near)
        return ok
    @property
    def production_count(self) -> int:
        prod_types = {
            T.BARRACKS, T.FACTORY, T.STARPORT, T.GATEWAY, T.WARPGATE, T.ROBOTICSFACILITY,
            T.STARGATE, T.HATCHERY, T.LAIR, T.HIVE,
        }
        return self.structures.of_type(prod_types).amount

    PROD_TYPES = {T.BARRACKS, T.FACTORY, T.STARPORT, T.GATEWAY, T.WARPGATE, T.ROBOTICSFACILITY, T.STARGATE}

    def prod_room(self, building) -> bool:
        """False once it has as many production buildings as a real player at this rank and time.
        The first building of each type is always allowed (tech path)."""
        if building not in self.PROD_TYPES or self.cheese:
            return True
        same = self.count_with_pending(building) + (self.structures(T.WARPGATE).amount if building == T.GATEWAY else 0)
        if same == 0:
            return True
        have = self.structures.of_type(self.PROD_TYPES).amount + sum(self.en_route(b) for b in (T.BARRACKS, T.GATEWAY))
        cap = curve_at(PROD_CURVES, self.cfg.get("mmr", 3000), self.time, grow=0.5)
        return have < round(cap + 0.4)

    def bases(self) -> int:
        return self.townhalls.amount

    def wants_army(self) -> bool:
        # Low ranks "forget" production sometimes, but nobody sits on thousands of minerals:
        # past the bank limit it always spends (gold ~1200, bronze ~1800, diamond ~750).
        # Never ahead of real players at this rank: above the supply curve it stops making army and
        # floats money, like a real player who is behind on production (allowed +10 when defending).
        if not self.cheese:
            limit = supply_target(self.cfg.get("mmr", 3000), self.time)
            if self.threats_near_bases():
                limit += 10
            if self.supply_used >= limit:
                # Above the curve it floats money like a real player, but not more than real players do.
                float_cap = 2.5 * curve_at(FLOAT_CURVES, self.cfg.get("mmr", 3000), self.time, grow=150)
                if self.minerals + self.vespene < float_cap:
                    return False
        bank_limit = 500 + 2400 * self.cfg["skip_prod"]
        if self.minerals > bank_limit:
            return True
        if getattr(self, "distracted", False):
            return False
        return random.random() >= self.cfg["skip_prod"]

    def worker_target(self) -> int:
        per_base = 16 * self.townhalls.ready.amount + 3 * self.gas_buildings.ready.amount
        target = min(self.cfg["max_workers"], max(22, per_base + 4))
        # Real players at this rank only get so many workers by a given time (Zerg bots overshot to
        # 53 drones at 6:00 at plat; real plat median is ~39).
        if self.time < 180:
            by_time = int(12 + 3.6 * self.time / 60)          # opening: everyone builds workers
        else:
            race_mult = {Race.Zerg: 1.15, Race.Protoss: 1.06}.get(self.race, 1.0)   # real players by race
            by_time = int(round(race_mult * self.worker_mult * curve_at(WORKER_CURVES, self.cfg.get("mmr", 3000), self.time, grow=1.0)))
        return min(target, by_time)

    def make_workers(self, worker_type: T):
        if getattr(self, "distracted", False):
            return
        if self.supply_workers + self.already_pending(worker_type) >= self.worker_target():
            return
        for th in self.townhalls.ready.idle:
            if self.can_afford(worker_type) and self.supply_left > 0:
                th.train(worker_type)

    async def build_supply(self, supply_type: T):
        if self.supply_cap >= 200 or getattr(self, "distracted", False):
            return
        buffer = self.cfg["supply_buffer"] + self.production_count * (1.0 if self.cfg["micro"] >= 2 else 0.5)
        pending = self.already_pending(supply_type)
        # (was ">=": with a buffer of 0 a fully blocked bot never built supply -> bronze T/P stuck at 15)
        if self.supply_left > buffer or not self.can_afford(supply_type):
            return
        max_pending = 1 if self.supply_used < 40 else (2 if self.supply_used < 100 else 3)
        if pending >= max_pending:
            return
        if supply_type == T.OVERLORD:
            if self.larva:
                self.train(T.OVERLORD)
            return
        if supply_type == T.SUPPLYDEPOT:
            near = self.start_location.towards(self.game_info.map_center, -4).random_on_distance((4, 10))
        else:  # pylon
            th = self.townhalls.random if self.supply_used > 60 else self.townhalls.first
            near = th.position.towards(self.game_info.map_center, 7).random_on_distance((2, 8))
        await self.build(supply_type, near=near, placement_step=2)

    def take_gas(self, target: int):
        # gas orders target the geyser (a tag): count geysers a worker is heading to with no building yet
        aid = self.game_data.units[self.gas_type.value].creation_ability.exact_id
        heading = 0
        for w in self.workers:
            for o in w.orders:
                if o.ability.exact_id == aid and isinstance(o.target, int):
                    g = self.vespene_geyser.find_by_tag(o.target)
                    if g and not self.gas_buildings.closer_than(1, g):
                        heading += 1
        have = self.gas_buildings.amount + heading
        if have >= target:
            return
        for th in self.townhalls.ready:
            for geyser in self.vespene_geyser.closer_than(10, th):
                if self.gas_buildings.closer_than(1, geyser) or not self.can_afford(self.gas_type):
                    continue
                worker = self.select_build_worker(geyser.position)
                if worker:
                    worker.build_gas(geyser)
                    return

    @property
    def third_time(self) -> float:
        return self.cfg["third_base_time"][self.race.name[0]]

    @property
    def gas_type(self) -> T:
        return {Race.Terran: T.REFINERY, Race.Zerg: T.EXTRACTOR, Race.Protoss: T.ASSIMILATOR}[self.race]

    async def expand(self):
        th_type = {Race.Terran: T.COMMANDCENTER, Race.Zerg: T.HATCHERY, Race.Protoss: T.NEXUS}[self.race]
        if self.already_pending(th_type) or self.bases() >= self.cfg["max_bases"]:
            return
        if self.can_afford(th_type):
            await self.expand_now()

    def want_next_base(self) -> bool:
        b = self.bases()
        if self.early_rush and self.time < 330 and b >= 2:
            return False
        if b < 2:
            return self.supply_used >= (16 if self.race == Race.Zerg else 19)
        if b == 2:
            return self.time >= self.third_time
        # 4th and 5th: when bases are near saturation or late enough.
        return self.supply_workers >= 16 * b or self.time >= self.third_time + 150 * (b - 2)

    def research_list(self, upgrades):
        for up in upgrades:
            if self.already_pending_upgrade(up) == 0 and self.can_afford(up):
                self.research(up)

    def upgrade_tiers(self, weapon1, armor1):
        """Return weapon/armor upgrades allowed for this level (1-3)."""
        lvl = self.cfg["upgrade_level"]
        weapons = [weapon1, U(weapon1.value + 1), U(weapon1.value + 2)][:lvl]
        armors = [armor1, U(armor1.value + 1), U(armor1.value + 2)][:lvl]
        return weapons, armors

    # ------------------------------------------------------------------ TERRAN
    async def terran_macro(self):
        """HeroMarine's B2GM 3-1-1: reaper expand, factory, 3 rax, 2 ebays, 3rd CC at ~4:27,
        marine-tank timing 20s before +1, then 8 rax / 3 factories / 1 starport / armory."""
        cfg = self.cfg
        rax = self.structures(T.BARRACKS)
        depots = self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED})
        main_spot = self.start_location.towards(self.game_info.map_center, 9)
        await self.terran_lift_manager(main_spot)
        self.resume_abandoned_buildings()
        behind = self.start_location.towards(self.game_info.map_center, -3)

        # Depots: lowered normally, raised to wall off when enemy ground units walk up (gold+)
        for d in self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED}).ready:
            danger = cfg["micro"] >= 1 and self.enemy_units.closer_than(7, d).filter(
                lambda e: not e.is_flying and e.type_id not in WORKERS)
            if d.type_id == T.SUPPLYDEPOTLOWERED and danger:
                d(A.MORPH_SUPPLYDEPOT_RAISE)
            elif d.type_id == T.SUPPLYDEPOT and not danger:
                d(A.MORPH_SUPPLYDEPOT_LOWER)

        # Orbitals + MULEs (save energy for scans once the push is out)
        if rax.ready:
            for cc in self.townhalls(T.COMMANDCENTER).ready.idle:
                if self.can_afford(T.ORBITALCOMMAND):
                    cc(A.UPGRADETOORBITAL_ORBITALCOMMAND)
        mule_energy = 100 if self.attacking and cfg["micro"] >= 2 else 50
        for oc in self.townhalls(T.ORBITALCOMMAND).ready:
            # lower ranks forget MULEs sometimes (energy sits around like a real gold player's)
            if random.random() > cfg["inject_rate"] + 0.2:
                continue
            if oc.energy >= mule_energy and self.mineral_field:
                oc(A.CALLDOWNMULE_CALLDOWNMULE, self.mineral_field.closest_to(oc))

        self.make_workers(T.SCV)
        await self.build_supply(T.SUPPLYDEPOT)

        # Opener: rax 0:42 -> gas -> reaper/orbital -> CC 1:39 -> factory 2:10 -> gas -> 2 more rax 2:40
        if depots and self.count_with_pending(T.BARRACKS) == 0 and self.can_afford(T.BARRACKS):
            await self.build_production(T.BARRACKS, main_spot)
        if rax:
            self.take_gas(1)
        if rax and self.want_next_base():
            await self.expand()
        if self.bases() >= 2 and rax.ready and self.count_with_pending(T.FACTORY) == 0 and self.can_afford(T.FACTORY):
            await self.build_production(T.FACTORY, main_spot)
        if self.structures(T.FACTORY):
            self.take_gas(2)
            if self.count_with_pending(T.BARRACKS) < 3 and self.can_afford(T.BARRACKS):
                await self.build_production(T.BARRACKS, main_spot)

        # Engineering bays at ~3:52 (+1 weapons, +1 armor)
        ebays_wanted = min(2, cfg["upgrade_level"])
        if rax.amount >= 3 and self.supply_used >= 38 and self.count_with_pending(T.ENGINEERINGBAY) < ebays_wanted and self.can_afford(T.ENGINEERINGBAY):
            await self.build(T.ENGINEERINGBAY, near=behind.random_on_distance(6))

        # 3rd CC (~4:27), refineries 3-4 (~4:48)
        if self.structures(T.ENGINEERINGBAY) and self.want_next_base():
            await self.expand()
        if self.bases() >= 3 or self.time > 290:
            self.take_gas({2: 4, 3: 4, 4: 6}.get(self.bases(), 6))

        # 2 missile turrets in the mineral lines (~4:50), diamond+
        if cfg["micro"] >= 2 and self.time > 290 and self.structures(T.ENGINEERINGBAY).ready:
            for th in self.townhalls.ready.take(2):
                minerals = self.mineral_field.closer_than(10, th)
                if minerals and not self.structures(T.MISSILETURRET).closer_than(9, th) and self.can_afford(T.MISSILETURRET):
                    await self.build(T.MISSILETURRET, near=th.position.towards(minerals.center, 3))
                    break

        # Follow-up once the push is out: starport + armory, then 8 rax / 3 factories
        if self.attacking or self.time > 400:
            if self.count_with_pending(T.STARPORT) == 0 and self.can_afford(T.STARPORT):
                await self.build_production(T.STARPORT, main_spot)
            if cfg["upgrade_level"] >= 2 and self.count_with_pending(T.ARMORY) == 0 and self.can_afford(T.ARMORY):
                await self.build(T.ARMORY, near=behind.random_on_distance(6))
            target_rax = self.target_rax()
            if self.count_with_pending(T.BARRACKS) < target_rax and self.can_afford(T.BARRACKS) and self.already_pending(T.BARRACKS) < 2:
                await self.build_production(T.BARRACKS, main_spot)
            target_fac = 3 if cfg["prod_mult"] >= 1 else (2 if cfg["prod_mult"] >= 0.8 else 1)
            if self.bases() >= 3 and self.count_with_pending(T.FACTORY) < target_fac and self.can_afford(T.FACTORY):
                await self.build_production(T.FACTORY, main_spot)
            if self.want_next_base():
                await self.expand()

        # Banking: one extra barracks past the normal target, not a wall of them.
        bank = 700 + 800 * cfg["skip_prod"]
        if (self.minerals > bank and self.count_with_pending(T.BARRACKS) < self.target_rax() + 1
                and self.already_pending(T.BARRACKS) < 1):
            await self.build_production(T.BARRACKS, main_spot)

        self.terran_addons()

        # Research (before units so it gets priority)
        if self.structures(T.BARRACKSTECHLAB).ready:
            self.research_list([U.STIMPACK, U.SHIELDWALL] + ([U.PUNISHERGRENADES] if cfg["micro"] >= 1 else []))
        if self.structures(T.ENGINEERINGBAY).ready:
            w, a = self.upgrade_tiers(U.TERRANINFANTRYWEAPONSLEVEL1, U.TERRANINFANTRYARMORSLEVEL1)
            self.research_list(w + (a if cfg["upgrade_level"] >= 2 else []))
        if self.structures(T.ARMORY).ready:
            self.research_list([U.TERRANVEHICLEWEAPONSLEVEL1])

        if self.wants_army():
            self.terran_units()

    def terran_timing_ready(self) -> bool:
        """HeroMarine: move out ~20s before +1 weapons finishes, with 3+ tanks."""
        tanks = self.units.of_type({T.SIEGETANK, T.SIEGETANKSIEGED}).amount
        plus1 = self.already_pending_upgrade(U.TERRANINFANTRYWEAPONSLEVEL1)
        if self.cfg["upgrade_level"] == 0:
            plus1 = 1.0
        has_tank_factory = bool(self.structures(T.FACTORYTECHLAB))
        army_supply = sum(self.calculate_supply_cost(u.type_id) for u in self.army_units())
        if has_tank_factory:
            return tanks >= 3 and plus1 >= 0.82
        return plus1 >= 0.82 and army_supply >= 30

    def target_rax(self) -> int:
        """Barracks to aim for. Real rated games at 7:40: gold ~3 (2-5), 4800+ ~4; pros reach 8 late.
        gold 4, plat 4, diamond 5, masters 6, GM 7, pro 8."""
        pm = self.cfg["prod_mult"]
        n = int(round(5 * pm)) + (1 if pm >= 1.38 else 0)
        if self.bases() < 3:
            n = min(n, 5)
        return min(8, max(3, n))

    async def build_production(self, building: T, near: Point2):
        if self.time - self.order_times.get(building, -99) < 8:
            return
        if not self.prod_room(building):
            return
        self.order_times[building] = self.time
        pos = await self.find_placement(building, near.random_on_distance((0, 6)), max_distance=25, placement_step=2, addon_place=True)
        if pos:
            worker = self.select_build_worker(pos)
            if worker:
                worker.build(building, pos)
                self.look_at(pos)

    def resume_abandoned_buildings(self):
        """Terran buildings stop when their SCV dies or gets pulled. A half-built factory still
        counts as a factory, so without this the bot never makes tanks/starport (seen in a replay)."""
        for b in self.structures.not_ready:
            if b.type_id in (T.SUPPLYDEPOTLOWERED,):
                continue
            prog, last_move = self.build_progress.get(b.tag, (-1.0, self.time))
            if b.build_progress > prog + 1e-4:
                self.build_progress[b.tag] = (b.build_progress, self.time)
                continue
            if self.time - last_move < 4 or not self.workers:
                continue
            # Abandoned: low ranks take a while to notice (attention), then send the closest SCV.
            if random.random() > self.cfg.get("attention", 1.0):
                continue
            scv = self.workers.filter(lambda w: not w.is_constructing_scv).closest_to(b)
            if scv:
                scv.smart(b)
                self.build_progress[b.tag] = (b.build_progress, self.time)
                self.log(f"{self.time_formatted} resuming abandoned {b.type_id.name}")

    async def terran_lift_manager(self, main_spot: Point2):
        """Lift buildings whose add-on spot is blocked and land them somewhere with room,
        and (gold+) lift burning buildings away from ground-only attackers, landing back later."""
        # 1) Relocate: add-on failed twice -> the spot is blocked, so move the building.
        for b in self.structures.of_type({T.BARRACKS, T.FACTORY, T.STARPORT}).ready.idle:
            if not b.has_add_on and self.addon_tries.get(b.tag, 0) >= 2:
                b(LIFTABLE[b.type_id][1])
                self.lift_reason[b.tag] = "relocate"
                self.addon_tries[b.tag] = 0
                self.log(f"Lifting {b.type_id.name} to find room for an add-on")

        # 2) Escape: a dying building under ground-only attack lifts off (skipped at bronze/silver).
        if self.cfg["micro"] >= 1:
            for b in self.structures.of_type(set(LIFTABLE)).ready:
                if b.health_percentage > 0.35:
                    continue
                near = self.enemy_units.closer_than(10, b).filter(lambda u: u.type_id not in WORKERS)
                if not near or near.filter(lambda u: u.can_attack_air):
                    continue
                if b.orders:
                    continue  # don't throw away an SCV in production
                b(LIFTABLE[b.type_id][1])
                self.lift_reason[b.tag] = "escape"
                self.lift_home[b.tag] = b.position
                self.log(f"Lifting burning {b.type_id.name} away from ground units")

        # 3) Flying buildings: move to safety / find a landing spot.
        for f in self.structures.of_type(set(FLYING_TO_GROUND)):
            ground = FLYING_TO_GROUND[f.type_id]
            land = LIFTABLE[ground][2]
            reason = self.lift_reason.get(f.tag, "relocate")
            if self.time - self.land_order_time.get(f.tag, -99) < 5:
                continue
            if reason == "escape":
                home = self.lift_home.get(f.tag, f.position)
                if self.enemy_units.closer_than(14, home).exclude_type(WORKERS):
                    f.move(self.start_location.towards(self.game_info.map_center, -6))
                    self.land_order_time[f.tag] = self.time
                    continue
                target = home
            else:
                target = main_spot
            needs_addon = ground in {T.BARRACKS, T.FACTORY, T.STARPORT}
            pos = await self.find_placement(ground, target, max_distance=30, placement_step=2, addon_place=needs_addon)
            if pos:
                f(land, pos)
                self.land_order_time[f.tag] = self.time
                if reason == "escape":
                    self.lift_reason[f.tag] = "relocate"

    def terran_addons(self):
        for b in self.structures.of_type({T.BARRACKS, T.FACTORY, T.STARPORT}).ready.idle:
            if b.has_add_on:
                continue
            tries = self.addon_tries.get(b.tag, 0)
            if tries >= 10 or self.time - self.addon_last.get(b.tag, -99) < 6:
                continue
            if b.type_id == T.BARRACKS:
                techlabs = self.structures(T.BARRACKSTECHLAB).amount
                reactors = self.structures(T.BARRACKSREACTOR).amount
                addon = T.BARRACKSTECHLAB if reactors >= 1 and techlabs < 2 else T.BARRACKSREACTOR
            elif b.type_id == T.FACTORY:
                addon = T.FACTORYTECHLAB
            else:
                addon = T.STARPORTREACTOR
            if self.can_afford(addon):
                b.build(addon)
                self.addon_tries[b.tag] = tries + 1
                self.addon_last[b.tag] = self.time

    def terran_units(self):
        marines = self.units(T.MARINE).amount
        marauders = self.units(T.MARAUDER).amount
        for b in self.structures(T.BARRACKS).ready:
            if not b.has_add_on and self.addon_tries.get(b.tag, 0) < 10 and self.vespene >= 50:
                continue    # about to get its add-on; with no gas for one it makes marines meanwhile
            slots = 2 if b.has_reactor else 1
            if len(b.orders) >= slots:
                continue
            # Tech-lab barracks make marauders (about 1 per 3 marines; more vs armored units)
            armored = self.seen_enemy_types & {T.STALKER, T.ROACH, T.RAVAGER, T.IMMORTAL, T.SIEGETANK,
                                               T.SIEGETANKSIEGED, T.THOR, T.CYCLONE, T.ADEPT}
            ratio = 2 if armored or self.enemy_race == Race.Protoss else 3
            if b.has_techlab and marauders * ratio < marines and self.can_afford(T.MARAUDER):
                b.train(T.MARAUDER)
                marauders += 1
                continue
            for _ in range(slots - len(b.orders)):
                if self.can_afford(T.MARINE):
                    b.train(T.MARINE, queue=True)
                    marines += 1
        tanks = self.units.of_type({T.SIEGETANK, T.SIEGETANKSIEGED}).amount
        for f in self.structures(T.FACTORY).ready.idle:
            if f.has_techlab and tanks < self.cfg["tank_cap"] and self.can_afford(T.SIEGETANK):
                f.train(T.SIEGETANK)
                tanks += 1
            elif not f.has_add_on and self.addon_tries.get(f.tag, 0) >= 10 and self.can_afford(T.WIDOWMINE):
                f.train(T.WIDOWMINE)
        medivacs = self.units(T.MEDIVAC).amount
        enemy_air = self.enemy_units.filter(lambda u: u.is_flying and u.type_id not in IGNORE_ENEMY).amount
        for s in self.structures(T.STARPORT).ready:
            slots = 2 if s.has_reactor else 1
            if len(s.orders) >= slots:
                continue
            vikings = self.units.of_type({T.VIKINGFIGHTER, T.VIKINGASSAULT}).amount
            want_vikings = enemy_air >= 3 or (self.cfg["react"] and self.air_threat and vikings < 4)
            if want_vikings and self.can_afford(T.VIKINGFIGHTER):
                s.train(T.VIKINGFIGHTER, queue=True)
            elif medivacs < max(2, (marines + marauders) // 7) and self.can_afford(T.MEDIVAC):
                s.train(T.MEDIVAC, queue=True)
                medivacs += 1

    # ------------------------------------------------------------------ ZERG
    async def zerg_macro(self):
        cfg = self.cfg
        pool = self.structures(T.SPAWNINGPOOL)
        hatch_like = self.townhalls

        await self.build_supply(T.OVERLORD)

        under_attack = bool(self.threats_near_bases())
        drones_needed = self.supply_workers + self.already_pending(T.DRONE) < self.worker_target()
        # Drone first unless being attacked or we have plenty of drones for our stage.
        if drones_needed and not under_attack and not getattr(self, "distracted", False) and self.larva and self.can_afford(T.DRONE) and self.supply_left > 0:
            for _ in range(min(self.larva.amount, 3 if self.supply_used < 60 else 2)):
                if self.can_afford(T.DRONE):
                    self.train(T.DRONE)

        # Opener: hatch first, gas, pool
        if self.want_next_base():
            await self.expand()
        if hatch_like.amount >= 2 or self.already_pending(T.HATCHERY):
            if not pool and not self.already_pending(T.SPAWNINGPOOL) and self.can_afford(T.SPAWNINGPOOL):
                await self.build(T.SPAWNINGPOOL, near=self.start_location.towards(self.game_info.map_center, 6).random_on_distance(3))
            if pool or self.already_pending(T.SPAWNINGPOOL):
                self.take_gas(1)

        # Queens: one per hatch, plus one extra
        if pool.ready:
            queens = self.units(T.QUEEN).amount + self.already_pending(T.QUEEN)
            for h in hatch_like.ready.idle:
                if queens < min(hatch_like.amount + 1, 7) and self.can_afford(T.QUEEN):
                    h.train(T.QUEEN)
                    queens += 1
            self.research_list([U.ZERGLINGMOVEMENTSPEED])

        # Tech
        if pool.ready and self.supply_used >= 32 and not self.structures(T.ROACHWARREN) and self.can_afford(T.ROACHWARREN):
            if self.time > (190 if cfg["micro"] >= 2 else 230):
                await self.build(T.ROACHWARREN, near=self.start_location.towards(self.game_info.map_center, 7).random_on_distance(4))
        warren = self.structures(T.ROACHWARREN)
        if warren:
            self.take_gas(3 if self.bases() >= 3 else 2)
        if (warren.ready and not self.townhalls.of_type({T.LAIR, T.HIVE}) and self.units(T.QUEEN).amount >= 2
                and self.time - self.lair_time > 90):
            for h in self.townhalls(T.HATCHERY).ready.idle:
                if self.can_afford(T.LAIR):
                    h(A.UPGRADETOLAIR_LAIR)
                    self.lair_time = self.time
                    break
        lair = self.townhalls.of_type({T.LAIR, T.HIVE})
        evos_wanted = min(2, cfg["upgrade_level"])
        if warren and self.supply_used >= 50 and self.count_with_pending(T.EVOLUTIONCHAMBER) < evos_wanted and self.can_afford(T.EVOLUTIONCHAMBER):
            await self.build(T.EVOLUTIONCHAMBER, near=self.start_location.towards(self.game_info.map_center, 5).random_on_distance(5))
        if lair.ready:
            self.take_gas({3: 5, 4: 7}.get(self.bases(), 7))
            self.research_list([U.GLIALRECONSTITUTION])
            hydra_time = 270 if (cfg["react"] and self.air_threat) else 330
            if cfg["micro"] >= 1 and not self.structures(T.HYDRALISKDEN) and self.can_afford(T.HYDRALISKDEN) and self.time > hydra_time:
                await self.build(T.HYDRALISKDEN, near=self.start_location.towards(self.game_info.map_center, 6).random_on_distance(5))
        if self.structures(T.HYDRALISKDEN).ready:
            self.research_list([U.EVOLVEGROOVEDSPINES, U.EVOLVEMUSCULARAUGMENTS])
        if self.structures(T.EVOLUTIONCHAMBER).ready:
            w, a = self.upgrade_tiers(U.ZERGMISSILEWEAPONSLEVEL1, U.ZERGGROUNDARMORSLEVEL1)
            self.research_list(w + (a if cfg["upgrade_level"] >= 2 else []))

        # Macro hatch when floating larva-starved minerals
        macro_hatches = sum(1 for h in self.townhalls
                            if min(h.distance_to(e) for e in self.expansion_locations_list) > 4)
        if self.minerals > 700 and not self.larva and not self.already_pending(T.HATCHERY) and macro_hatches < 2:
            await self.build(T.HATCHERY, near=self.start_location.towards(self.game_info.map_center, 8))

        if (not drones_needed or under_attack) and self.wants_army():
            self.zerg_units()

    def zerg_units(self):
        if not self.larva:
            return

        roaches = self.units(T.ROACH).amount
        hydras = self.units(T.HYDRALISK).amount
        ravagers = self.units(T.RAVAGER).amount + self.already_pending(T.RAVAGER)
        # Morph a few ravagers from roaches (diamond+)
        if self.cfg["micro"] >= 2 and roaches >= 6 and ravagers < roaches / 5 and self.can_afford(T.RAVAGER):
            r = self.units(T.ROACH).idle.random_or(None)
            if r:
                r(A.MORPHTORAVAGER_RAVAGER)
        for _ in range(self.larva.amount):
            if self.supply_left < 2:
                break
            hydra_ratio = 1.5 if (self.cfg["react"] and self.air_threat) else 0.5
            if self.structures(T.HYDRALISKDEN).ready and hydras < roaches * hydra_ratio + 2 and self.can_afford(T.HYDRALISK):
                self.train(T.HYDRALISK)
                hydras += 1
            elif self.structures(T.ROACHWARREN).ready and self.can_afford(T.ROACH):
                self.train(T.ROACH)
                roaches += 1
            elif self.structures(T.SPAWNINGPOOL).ready and self.can_afford(T.ZERGLING) and (
                self.vespene < 50 or not self.structures(T.ROACHWARREN).ready
            ):
                self.train(T.ZERGLING)
            else:
                break

    def zerg_injects(self):
        # Only check injects every ~2s; lower levels also "forget" some of them.
        if self.time - getattr(self, "last_inject", -99) < 2:
            return
        self.last_inject = self.time
        self.zerg_queen_extras()
        if random.random() > self.cfg["inject_rate"]:
            return
        hatches = self.townhalls.ready
        for q in self.units(T.QUEEN).filter(lambda q: q.energy >= 25 and not q.is_using_ability(A.EFFECT_INJECTLARVA)):
            if not hatches:
                break
            h = hatches.closest_to(q)
            if h.distance_to(q) < 12 and not h.has_buff(BuffId.QUEENSPAWNLARVATIMER):
                q(A.EFFECT_INJECTLARVA, h)
                self.look_at(h.position)

    # ------------------------------------------------------------------ PROTOSS
    def zerg_queen_extras(self):
        """Transfuse, creep tumors from the spare queen, and overlord spread."""
        cfg = self.cfg
        queens = self.units(T.QUEEN)
        hatches = self.townhalls.ready
        # Transfuse (gold+)
        if cfg["micro"] >= 1:
            for q in queens.filter(lambda q: q.energy >= 50):
                hurt = self.units.filter(lambda u: u.tag != q.tag and u.health_max >= 90
                                         and u.health_percentage < 0.4 and u.distance_to(q) < 7)
                if hurt:
                    q(A.TRANSFUSION_TRANSFUSION, hurt.first)
        # Creep: queens that aren't the "inject queen" of a hatch drop tumors (gold+; more often higher up)
        if cfg["micro"] >= 1 and hatches and random.random() < cfg["inject_rate"]:
            inject_tags = set()
            for h in hatches:
                free = queens.tags_not_in(inject_tags)
                if free:
                    inject_tags.add(free.closest_to(h).tag)
            for q in queens.tags_not_in(inject_tags).filter(lambda q: q.energy >= 25 and q.is_idle):
                home = hatches.closest_to(q)
                for _ in range(6):
                    p = home.position.towards(self.game_info.map_center, random.uniform(6, 11)).random_on_distance(3)
                    if self.has_creep(p) and self.in_pathing_grid(p):
                        q(A.BUILD_CREEPTUMOR_QUEEN, p)
                        break
        # Overlord spread: send early overlords to watch the natural, third and attack paths (gold+)
        if cfg["micro"] >= 1 and self.time < 300:
            sent = getattr(self, "ovi_sent", None)
            if sent is None:
                sent = self.ovi_sent = set()
            spots = sorted(self.expansion_locations_list, key=lambda p: p.distance_to(self.enemy_start))
            for ov in self.units(T.OVERLORD).idle.tags_not_in(sent):
                i = len(sent)
                if i >= min(6, len(spots)):
                    break
                # first one toward the enemy natural, the rest on the middle of the map
                target = spots[1] if i == 0 else spots[min(len(spots) - 1, 2 + i)]
                ov.move(target.towards(self.start_location, 8 if i == 0 else 0))
                sent.add(ov.tag)

    async def spread_creep_tumors(self):
        """Burrowed tumors each spread once, toward the enemy (plat+; reliability scales with rank)."""
        if self.cfg["micro"] < 1 or self.time - getattr(self, "last_tumor", -99) < 3:
            return
        self.last_tumor = self.time
        tumors = self.structures(T.CREEPTUMORBURROWED)
        if not tumors:
            return
        abilities = await self.get_available_abilities(tumors)
        for t, abil in zip(tumors, abilities):
            if A.BUILD_CREEPTUMOR_TUMOR not in abil or random.random() > self.cfg["inject_rate"]:
                continue
            for _ in range(5):
                p = t.position.towards(self.enemy_start, random.uniform(6, 9)).random_on_distance(2)
                if self.has_creep(p) and self.in_pathing_grid(p) and not self.structures.closer_than(1.5, p):
                    t(A.BUILD_CREEPTUMOR_TUMOR, p)
                    break

    async def protoss_macro(self):
        cfg = self.cfg
        gates = self.structures.of_type({T.GATEWAY, T.WARPGATE})
        core = self.structures(T.CYBERNETICSCORE)
        pylons = self.structures(T.PYLON).ready

        self.make_workers(T.PROBE)
        await self.build_supply(T.PYLON)
        self.chrono()
        if not pylons:
            return

        main_pylon = pylons.closest_to(self.start_location) if pylons else None
        def near_pylon():
            p = pylons.random if pylons.amount > 1 else main_pylon
            return p.position.towards(self.game_info.map_center, 3).random_on_distance((1, 5))

        # Opener: gate -> gas -> nexus -> core -> gas -> warpgate -> robo
        if main_pylon and gates.amount == 0 and not self.already_pending(T.GATEWAY) and self.can_afford(T.GATEWAY):
            await self.build(T.GATEWAY, near=near_pylon())
        if gates:
            self.take_gas(1)
        if gates and self.want_next_base():
            await self.expand()
        if gates.ready and not core and self.can_afford(T.CYBERNETICSCORE):
            await self.build(T.CYBERNETICSCORE, near=near_pylon())
        if core:
            self.take_gas(2)
        if core.ready:
            self.research_list([U.WARPGATERESEARCH])
            if (cfg["micro"] >= 2 and self.bases() >= 2 and self.time > 170
                    and not self.structures(T.SHIELDBATTERY) and self.can_afford(T.SHIELDBATTERY)):
                nat = self.townhalls.closest_to(self.natural)
                nat_pylons = self.structures(T.PYLON).ready.closer_than(12, nat)
                if nat_pylons:
                    await self.build(T.SHIELDBATTERY, near=nat_pylons.first.position.towards(nat.position, 2))
                elif self.can_afford(T.PYLON):
                    await self.build(T.PYLON, near=nat.position.towards(self.game_info.map_center, 5))
            if self.count_with_pending(T.ROBOTICSFACILITY) == 0 and self.can_afford(T.ROBOTICSFACILITY) and self.bases() >= 2:
                await self.build(T.ROBOTICSFACILITY, near=near_pylon())

        # Mid game
        if self.structures(T.ROBOTICSFACILITY):
            target_gates = int(round({2: 3, 3: 6, 4: 9, 5: 11}.get(self.bases(), 3) * cfg["prod_mult"]))
            if self.count_with_pending(T.GATEWAY) + self.structures(T.WARPGATE).amount < max(2, target_gates) and self.can_afford(T.GATEWAY) and self.already_pending(T.GATEWAY) < 2 and pylons:
                await self.build(T.GATEWAY, near=near_pylon())
            self.take_gas({2: 4, 3: 5, 4: 7}.get(self.bases(), 7))
            if self.want_next_base():
                await self.expand()
            if self.bases() >= 3 or self.time > 330:
                if cfg["upgrade_level"] >= 1 and not self.structures(T.FORGE) and self.can_afford(T.FORGE):
                    await self.build(T.FORGE, near=near_pylon())
                if not self.structures(T.TWILIGHTCOUNCIL) and self.can_afford(T.TWILIGHTCOUNCIL):
                    await self.build(T.TWILIGHTCOUNCIL, near=near_pylon())
            if self.time > 300 and not self.structures(T.ROBOTICSBAY) and self.can_afford(T.ROBOTICSBAY):
                await self.build(T.ROBOTICSBAY, near=near_pylon())
            if cfg["micro"] >= 2 and self.bases() >= 3 and self.count_with_pending(T.ROBOTICSFACILITY) < 2 and self.can_afford(T.ROBOTICSFACILITY):
                await self.build(T.ROBOTICSFACILITY, near=near_pylon())

        # Banking: one extra gateway past the normal target, not a wall of them.
        gate_target = max(2, int(round({2: 3, 3: 6, 4: 9, 5: 11}.get(self.bases(), 3) * cfg["prod_mult"])))
        if (self.minerals > 700 + 800 * cfg["skip_prod"] and pylons
                and self.count_with_pending(T.GATEWAY) + self.structures(T.WARPGATE).amount < gate_target + 1
                and self.already_pending(T.GATEWAY) < 1):
            await self.build(T.GATEWAY, near=near_pylon())

        # Research
        if self.structures(T.TWILIGHTCOUNCIL).ready:
            ups = [U.CHARGE]
            if cfg["micro"] >= 3:
                ups.append(U.BLINKTECH)
            self.research_list(ups)
        if self.structures(T.ROBOTICSBAY).ready:
            self.research_list([U.EXTENDEDTHERMALLANCE])
        if self.structures(T.FORGE).ready:
            w, a = self.upgrade_tiers(U.PROTOSSGROUNDWEAPONSLEVEL1, U.PROTOSSGROUNDARMORSLEVEL1)
            self.research_list(w + (a if cfg["upgrade_level"] >= 2 else []))

        if self.wants_army():
            await self.protoss_units()

    def chrono(self):
        for nexus in self.townhalls.ready:
            if nexus.energy < 50:
                continue
            # Lower ranks let chrono energy pile up; pros never do.
            if random.random() > self.cfg["inject_rate"] + 0.1:
                continue
            target = None
            for t in (T.CYBERNETICSCORE, T.ROBOTICSFACILITY, T.FORGE, T.TWILIGHTCOUNCIL):
                busy = self.structures(t).ready.filter(lambda s: not s.is_idle and not s.has_buff(BuffId.CHRONOBOOSTENERGYCOST))
                if busy:
                    target = busy.first
                    break
            if target is None and not nexus.is_idle and not nexus.has_buff(BuffId.CHRONOBOOSTENERGYCOST):
                target = nexus
            if target is None and self.cfg["micro"] >= 2:
                # Diamond+: never bank chrono; dump it on warpgates during a push
                wgs = self.structures(T.WARPGATE).ready.filter(lambda s: not s.has_buff(BuffId.CHRONOBOOSTENERGYCOST))
                if wgs and nexus.energy >= 100:
                    target = wgs.first
            if target:
                nexus(A.EFFECT_CHRONOBOOSTENERGYCOST, target)

    async def protoss_units(self):
        # Robo units
        immortals = self.units(T.IMMORTAL).amount
        colossi = self.units(T.COLOSSUS).amount
        observers = self.units(T.OBSERVER).amount + self.already_pending(T.OBSERVER)
        for robo in self.structures(T.ROBOTICSFACILITY).ready.idle:
            if observers < (1 if self.cfg["micro"] < 2 else 2) and self.can_afford(T.OBSERVER):
                robo.train(T.OBSERVER)
                observers += 1
            elif self.structures(T.ROBOTICSBAY).ready and colossi < immortals and self.can_afford(T.COLOSSUS):
                robo.train(T.COLOSSUS)
                colossi += 1
            elif self.can_afford(T.IMMORTAL):
                robo.train(T.IMMORTAL)
                immortals += 1

        def pick_gate_unit():
            zealots = self.units(T.ZEALOT).amount
            stalkers = self.units(T.STALKER).amount
            if self.cfg["react"] and self.air_threat and self.can_afford(T.STALKER):
                return T.STALKER
            if self.already_pending_upgrade(U.CHARGE) >= 1 and zealots < stalkers and self.can_afford(T.ZEALOT):
                return T.ZEALOT
            if self.can_afford(T.STALKER):
                return T.STALKER
            if self.minerals > 300 and self.can_afford(T.ZEALOT):
                return T.ZEALOT
            return None

        # Gateways -> warpgates once the research is done (don't rely on autocast over the API)
        warpgate_done = self.already_pending_upgrade(U.WARPGATERESEARCH) == 1
        if warpgate_done:
            for g in self.structures(T.GATEWAY).ready.idle:
                g(A.MORPH_WARPGATE)
        # Gateways still morphing / before warpgate
        for g in ([] if warpgate_done else self.structures(T.GATEWAY).ready.idle):
            if not self.structures(T.CYBERNETICSCORE).ready:
                break
            u = pick_gate_unit()
            if u:
                g.train(u)

        # Warpgates: warp in at the pylon closest to the rally point
        warpgates = self.structures(T.WARPGATE).ready
        pylons = self.structures(T.PYLON).ready
        if not warpgates or not pylons:
            return
        rally = self.rally_point()
        pylon = pylons.closest_to(rally)
        abilities = await self.get_available_abilities(warpgates)
        for wg, abil in zip(warpgates, abilities):
            if A.WARPGATETRAIN_ZEALOT not in abil:
                continue
            u = pick_gate_unit()
            if not u or self.supply_left < 2:
                break
            pos = await self.find_placement(A.WARPGATETRAIN_STALKER, pylon.position.random_on_distance(4), placement_step=1)
            if pos:
                wg.warp_in(u, pos)
                self.look_at(pos)

    # ------------------------------------------------------------------ SCOUTING / REACTIONS
    def track_enemy(self):
        for u in self.enemy_units:
            self.seen_enemy_types.add(u.type_id)
        for u in self.enemy_structures:
            self.seen_enemy_types.add(u.type_id)
        if self.time < 300 and self.cfg["react"]:
            near = self.threats_near_bases().filter(lambda e: e.type_id not in WORKERS)
            if near.amount >= 4 and not self.early_rush:
                self.early_rush = True
                self.log(f"{self.time_formatted} early aggression spotted ({near.amount} units)")

    @property
    def air_threat(self) -> bool:
        return bool(self.seen_enemy_types & AIR_THREATS)

    @property
    def cloak_threat(self) -> bool:
        return bool(self.seen_enemy_types & CLOAK_THREATS)

    def do_scouting(self):
        due = self.next_scout < len(self.scout_times) and self.time >= self.scout_times[self.next_scout]
        every = self.cfg["rescout_every"]
        if not due and every and self.time > 330 and self.time >= getattr(self, "last_scout_time", 0) + every:
            due = True
        if not due:
            return
        self.next_scout += 1
        self.last_scout_time = self.time
        enemy_nat = self.scout_targets[1] if len(self.scout_targets) > 1 else self.enemy_start
        # Early: a worker. Later: one cheap army unit.
        cheap = self.units.of_type({T.MARINE, T.ZERGLING, T.ADEPT, T.REAPER, T.HELLION, T.ZEALOT})
        scout = cheap.closest_to(self.enemy_start) if cheap and self.time > 240 else None
        if scout is None and self.workers:
            scout = self.workers.closest_to(self.enemy_start)
        if scout:
            self.scout_tag = scout.tag
            self.scout_until = self.time + 75
            scout.move(enemy_nat)
            scout.move(self.enemy_start, queue=True)
            for exp in self.scout_targets[2:4]:
                scout.move(exp, queue=True)
            scout.move(self.start_location, queue=True)

    async def react_to_enemy(self):
        """Static defense, detection and composition changes based on what it has seen."""
        needs_static = self.air_threat or self.cloak_threat
        static = {Race.Terran: T.MISSILETURRET, Race.Zerg: T.SPORECRAWLER, Race.Protoss: T.PHOTONCANNON}[self.race]
        prereq = {Race.Terran: T.ENGINEERINGBAY, Race.Zerg: T.SPAWNINGPOOL, Race.Protoss: T.FORGE}[self.race]
        if needs_static:
            if not self.structures(prereq) and not self.already_pending(prereq) and self.can_afford(prereq):
                if self.race == Race.Protoss:
                    pylons = self.structures(T.PYLON).ready
                    if pylons:
                        await self.build(T.FORGE, near=pylons.closest_to(self.start_location).position.towards(self.game_info.map_center, 3))
                elif self.race == Race.Terran:
                    await self.build(T.ENGINEERINGBAY, near=self.start_location.towards(self.game_info.map_center, -3).random_on_distance(6))
            elif self.structures(prereq).ready:
                for th in self.townhalls.ready:
                    minerals = self.mineral_field.closer_than(10, th)
                    if not minerals or self.structures(static).closer_than(9, th):
                        continue
                    if self.can_afford(static):
                        spot = th.position.towards(minerals.center, 3)
                        if self.race == Race.Protoss and not self.structures(T.PYLON).closer_than(6, spot):
                            await self.build(T.PYLON, near=spot)
                        else:
                            await self.build(static, near=spot)
                        break
        # Detection with the army
        if self.cloak_threat:
            if self.race == Race.Zerg and self.townhalls.of_type({T.LAIR, T.HIVE}).ready:
                if self.units(T.OVERSEER).amount + self.already_pending(T.OVERSEER) < 2 and self.units(T.OVERLORD):
                    if self.can_afford(T.OVERSEER):
                        self.units(T.OVERLORD).closest_to(self.start_location)(A.MORPH_OVERSEER)
            if self.race == Race.Terran:
                cloaked = self.enemy_units.filter(lambda e: e.is_cloaked and not e.is_revealed)
                army = self.army_units()
                if cloaked and army:
                    target = cloaked.closest_to(army.center)
                    if target.distance_to(army.closest_to(target)) < 12:
                        for oc in self.townhalls(T.ORBITALCOMMAND).ready:
                            if oc.energy >= 50:
                                oc(A.SCANNERSWEEP_SCAN, target.position)
                                break
        # Anti-rush: one defensive structure at the natural, hold the expansion
        if self.early_rush and self.time < 360 and self.bases() <= 2:
            nat_th = self.townhalls.closest_to(self.natural) if self.townhalls else None
            if nat_th:
                spot = nat_th.position.towards(self.game_info.map_center, 5)
                if self.race == Race.Terran and self.structures(T.BARRACKS).ready and not self.structures(T.BUNKER) and self.can_afford(T.BUNKER):
                    await self.build(T.BUNKER, near=spot)
                elif self.race == Race.Zerg and self.structures(T.SPAWNINGPOOL).ready and self.structures(T.SPINECRAWLER).amount < 2 and self.can_afford(T.SPINECRAWLER):
                    await self.build(T.SPINECRAWLER, near=spot)
                elif self.race == Race.Protoss and self.structures(T.CYBERNETICSCORE).ready and not self.structures(T.SHIELDBATTERY) and self.can_afford(T.SHIELDBATTERY):
                    pylons = self.structures(T.PYLON).ready
                    if pylons:
                        await self.build(T.SHIELDBATTERY, near=pylons.closest_to(spot).position)

    # ------------------------------------------------------------------ ARMY
    def rally_point(self) -> Point2:
        if self.bases() >= 2:
            return self.natural.towards(self.game_info.map_center, 7)
        return self.main_base_ramp.top_center.towards(self.start_location, 3)

    def threats_near_bases(self):
        near = self.enemy_units.filter(
            lambda e: e.type_id not in IGNORE_ENEMY and not e.is_snapshot
            and any(e.distance_to(th) < 22 for th in self.townhalls)
        )
        # A scouting worker (or two) is not an attack; 3+ workers is a worker rush / cannon rush.
        if near and near.of_type(WORKERS).amount == near.amount and near.amount < 3:
            return near.subgroup([])
        return near

    def army_units(self):
        army = self.units.exclude_type(NON_ARMY)
        if getattr(self, "scout_tag", None) and self.time < getattr(self, "scout_until", 0):
            army = army.tags_not_in({self.scout_tag})
        return army

    def judged(self, value: float) -> float:
        """An enemy force as this player reads it: off by up to cfg["misjudge"] either way, and the
        read only changes every few seconds (so it does not average out by looking again)."""
        if self.time - getattr(self, "judge_t", -99) > 8:
            self.judge_t = self.time
            m = self.cfg.get("misjudge", 0)
            self.judge_f = 1 + random.uniform(-m, m)
        return value * self.judge_f

    def unit_value(self, units) -> int:
        total = 0
        for u in units:
            c = self.calculate_unit_value(u.type_id)
            total += c.minerals + c.vespene
        return total

    def attack_target(self, army_center: Point2) -> Point2:
        if self.enemy_structures:
            return self.enemy_structures.closest_to(army_center).position
        # Nothing known: sweep expansions closest to the enemy start.
        if self.scout_targets:
            target = self.scout_targets[0]
            if self.units.closer_than(6, target):
                self.scout_targets.append(self.scout_targets.pop(0))
            return target
        return self.enemy_start

    def run_harass(self, army):
        """Multi-prong / base denial: a small squad hits the enemy base furthest from the main fight."""
        squad = army.tags_in(self.harass_tags)
        self.harass_tags = set(squad.tags)
        enemy_ths = self.enemy_structures.of_type(TOWNHALLS)
        start_new = False
        if not squad:
            army_supply = sum(self.calculate_supply_cost(u.type_id) for u in army)
            if self.cfg["multiprong"] and self.attacking and army_supply >= 30:
                start_new = True
            if self.cfg["deny"] and enemy_ths.amount >= 3 and army_supply >= 20 and not self.threats_near_bases():
                start_new = True
            if self.harass_always and self.time > 300 and army_supply >= 16 and not self.threats_near_bases() \
                    and self.time - getattr(self, "last_harass_time", -99) > 100:
                start_new = True
        if start_new and self.time - getattr(self, "last_harass_time", -99) < 45:
            start_new = False
        if start_new and enemy_ths:
            main_target = self.attack_target(army.center)
            target = max(enemy_ths, key=lambda t: t.distance_to(main_target) + 0.01 * t.distance_to(self.enemy_start))
            pool = army.of_type(HARASS_TYPES).sorted(lambda u: u.distance_to(target))
            squad = pool.take(self.cfg["harass_size"])
            if squad.amount >= 4:
                self.harass_tags = set(squad.tags)
                self.harass_target = target.position
                self.last_harass_time = self.time
                med = self.units(T.MEDIVAC).idle.first if self.units(T.MEDIVAC).idle else None
                if med:
                    med.move(target.position)
                self.log(f"{self.time_formatted} harass squad of {squad.amount} -> base at {target.position.rounded}")
            else:
                squad = army.tags_in(set())
        if squad:
            done = self.harass_target is None or (
                not self.enemy_structures.closer_than(8, self.harass_target) and squad.closer_than(10, self.harass_target)
            )
            if done:
                self.harass_tags = set()
                self.harass_target = None
            else:
                for u in squad:
                    workers = self.enemy_units.of_type(WORKERS).closer_than(10, u)
                    u.attack(workers.closest_to(u) if workers else self.harass_target)
        return army.tags_not_in(self.harass_tags)

    def army_control(self):
        army = self.army_units()
        if (self.cfg["multiprong"] or self.cfg["deny"] or self.harass_always) and army:
            army = self.run_harass(army)
        support = self.units.of_type(SUPPORT)
        queens = self.units(T.QUEEN)
        threats = self.noticed_threats()
        rally = self.rally_point()

        # Chase a lone scouting worker out with one of our own (every rank does this in PiG's build).
        if not threats and self.time < 300:
            scouts = self.enemy_units.of_type(WORKERS).filter(lambda e: e.distance_to(self.start_location) < 18)
            if scouts and self.workers:
                chaser = self.workers.closest_to(scouts.first)
                if chaser.distance_to(scouts.first) < 15 and not chaser.is_attacking:
                    chaser.attack(scouts.first)

        # Queens only defend near home
        for q in queens:
            if threats and threats.closest_to(q).distance_to(q) < 12:
                q.attack(threats.closest_to(q))

        if not army:
            for s in support:
                s.move(rally)
            return

        army_supply = sum(self.calculate_supply_cost(u.type_id) for u in army)
        center = army.center
        sup = lambda us: sum(self.calculate_supply_cost(u.type_id) for u in us)

        # ---- decide whether to launch an attack (same triggers as before) ----
        # Terran: HeroMarine timing
        if self.race == Race.Terran and not self.attacking and not getattr(self, "timing_done", False) and self.terran_timing_ready():
            self.attacking = True
            self.timing_done = True
            self.attack_threshold = max(20, army_supply * 0.6)
            self.log(f"{self.time_formatted} timing attack with {army_supply:.0f} army supply")
        # Protoss gateway poke (~3:00, plat+): first zealot/stalkers pressure the natural, then home.
        if (self.race == Race.Protoss and self.cfg["micro"] >= 1 and not self.cheese
                and not getattr(self, "poke_done", False) and 170 < self.time < 240
                and army.of_type({T.ZEALOT, T.STALKER, T.ADEPT}).amount >= 3):
            self.poke_done = True
            self.poke_end = self.time + 55
            self.attacking = True
            self.log(f"{self.time_formatted} gateway poke with {army.amount} units")
        if getattr(self, "poke_end", None) and self.time > self.poke_end:
            self.poke_end = None
            self.attacking = False
        # After a retreat it regroups for a while instead of walking straight back in.
        under_attack = bool(threats) and self.unit_value(threats) > 300
        if (not self.attacking and not under_attack and self.time >= getattr(self, "retreat_until", 0)
                and (army_supply >= self.attack_threshold or self.supply_used >= 190)):
            # deciding to go takes a moment too (a few seconds at gold, almost none for a pro)
            if getattr(self, "go_at", None) is None:
                self.go_at = self.time + self.cfg.get("decide", 0) * random.uniform(0.5, 1.5)
            if self.time >= self.go_at:
                self.go_at = None
                self.attacking = True
                self.log(f"{self.time_formatted} moving out with {army_supply:.0f} army supply")
        elif not self.attacking:
            self.go_at = None

        # ---- attack in WAVES ----
        # Before: every unit, including ones that just hatched at home, was told to attack, and the
        # attack only ended when the TOTAL army was small, so it became an endless one-by-one stream.
        # Now the units that move out are the wave; new units wait at the rally and join in groups.
        wave_tags = getattr(self, "wave_tags", set())
        if not self.attacking:
            wave_tags = set()
        elif not wave_tags:
            wave_tags = set(army.tags)
            self.wave_start = max(1.0, army_supply)
        wave = army.tags_in(wave_tags)
        home = army.tags_not_in(wave_tags)
        if self.attacking:
            wave_supply = sup(wave)
            end = None
            if wave_supply < 0.35 * self.wave_start and not getattr(self, "poke_end", None):
                end = "wave mostly dead"
            elif self.cfg["micro"] >= 2 and wave:
                # diamond+: pull back from fights it is clearly losing
                wc = wave.center
                near = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS
                                               and e.distance_to(wc) < 15)
                if near and self.judged(self.unit_value(near)) > self.cfg["fight_ratio"] * self.unit_value(wave.closer_than(15, wc)):
                    end = "losing fight, retreating"
            if end:
                self.log(f"{self.time_formatted} attack over ({end})")
                self.attacking = False
                self.waves_failed += 1
                self.retreat_until = self.time + (12 if self.cheese else random.uniform(20, 40))
                if self.tilt > 0.5 and float(self.profile.get("tilt", 0.3)) > 0.5:
                    # tilted: goes again too early instead of rebuilding properly
                    self.attack_threshold = max(12, self.attack_threshold * 0.8)
                else:
                    self.attack_threshold = min(150, self.attack_threshold + 10)
                if self.profile["style"] == "allin" and self.waves_failed >= 2 and self.cfg["max_bases"] <= 2:
                    # the all-in didn't kill: transition to a normal game, behind
                    self.cfg["max_bases"] = getattr(self, "allin_bases", 3)
                    self.cfg["max_workers"] = max(self.cfg["max_workers"], 50)
                    self.worker_mult = 1.0
                    self.log(f"{self.time_formatted} all-in failed twice, transitioning")
                wave_tags = set()
                wave = army.tags_in(set())
                home = army
            else:
                # reinforcements leave home as a group, not one at a time
                batch = 2 if self.cheese else max(6, 0.25 * self.wave_start)
                if home and sup(home) >= batch and not threats:
                    wave_tags |= set(home.tags)
                    wave = army.tags_in(wave_tags)
                    home = army.tags_in(set())
                    self.wave_start = max(self.wave_start, sup(wave))   # the attack ends vs its peak size
        self.wave_tags = wave_tags

        # Big counter-attack on its bases: the wave comes home (gold+); bronze/silver base-trade.
        inc = self.incident
        overreact = bool(inc and inc["noticed"] and inc["reaction"] == "overreact" and not self.cheese)
        if wave and threats and (self.cfg["micro"] >= 1 or overreact):
            if overreact or self.judged(self.unit_value(threats)) > max(300, 1.5 * self.unit_value(home)):
                self.log(f"{self.time_formatted} pulling the army home to defend" + (" (panic)" if overreact else ""))
                self.attacking = False
                self.wave_tags = set()
                self.retreat_until = max(getattr(self, "retreat_until", 0), self.time + 10 + 2 * self.cfg.get("decide", 0))   # deal with it before going again
                home = army
                wave = army.tags_in(set())
                if overreact:
                    inc["reaction"] = "proper"      # one panic per raid
                    self.attack_threshold = max(self.attack_threshold, sup(army) + 6)

        # ---- orders ----
        def fight_group(group, target_pos):
            if not group:
                return
            gc = group.center
            regroup = False
            if self.cfg["regroup"] and group.amount >= 8:
                spread = group.further_than(14, gc).amount / group.amount
                enemy_close = self.enemy_units.filter(lambda e: e.type_id not in WORKERS and e.distance_to(gc) < 16)
                regroup = spread > 0.3 and not enemy_close
            for u in group:
                if regroup:
                    if u.distance_to(gc) > 6:
                        u.move(gc)
                elif not self.micro_unit(u, target_pos):
                    u.attack(target_pos)

        if wave:
            fight_group(wave, self.attack_target(wave.center))
        if home:
            if threats:
                fight_group(home, threats.closest_to(home.center).position)
            else:
                for u in home:
                    if u.distance_to(rally) > 6:
                        u.move(rally)
                    elif u.type_id == T.SIEGETANK and self.cfg["micro"] >= 1:
                        u(A.SIEGEMODE_SIEGEMODE)
                    elif u.type_id == T.WIDOWMINE:
                        u(A.BURROWDOWN_WIDOWMINE)
        center = wave.center if wave else (home.center if home else center)

        for s in support:
            if s.type_id == T.MEDIVAC:
                s.attack(center)   # a-move = follow and heal; a move command stops healing
            else:
                s.move(center)

    def micro_unit(self, u, target_pos: Point2) -> bool:
        """Return True if the unit was given a micro command."""
        lvl = self.cfg["micro"]
        enemies = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.distance_to(u) < 12)

        # Widow mines: burrow when enemies get close, unburrow to follow the army (every rank does this)
        if u.type_id == T.WIDOWMINE:
            if enemies.filter(lambda e: e.distance_to(u) < 9 and e.type_id not in WORKERS) or u.distance_to(target_pos) < 4:
                u(A.BURROWDOWN_WIDOWMINE)
                return True
            return False
        if u.type_id == T.WIDOWMINEBURROWED:
            if not enemies and u.distance_to(target_pos) > 12:
                u(A.BURROWUP_WIDOWMINE)
            return True

        if lvl == 0:
            if u.type_id == T.SIEGETANK and enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 6):
                u(A.SIEGEMODE_SIEGEMODE)
                return True
            if u.type_id == T.SIEGETANKSIEGED:
                if not enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 15):
                    u(A.UNSIEGE_UNSIEGE)
                return True
            return False

        # Siege tanks
        if u.type_id == T.SIEGETANK:
            ground = enemies.filter(lambda e: not e.is_flying)
            if ground and ground.closest_to(u).distance_to(u) < 13:
                u(A.SIEGEMODE_SIEGEMODE)
                return True
            return False
        if u.type_id == T.SIEGETANKSIEGED:
            if not enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 15):
                u(A.UNSIEGE_UNSIEGE)
            return True

        # Marine split vs banelings (masters+)
        if lvl >= 3 and u.type_id in (T.MARINE, T.SCV):
            banes = enemies.filter(lambda e: e.type_id == T.BANELING and e.distance_to(u) < 5)
            if banes:
                u.move(u.position.towards(banes.closest_to(u).position, -3).random_on_distance(1))
                return True

        # Stim
        if u.type_id in (T.MARINE, T.MARAUDER) and enemies.amount >= 3 and u.health_percentage > 0.6:
            buff = BuffId.STIMPACK if u.type_id == T.MARINE else BuffId.STIMPACKMARAUDER
            if not u.has_buff(buff) and self.already_pending_upgrade(U.STIMPACK) >= 1:
                u(A.EFFECT_STIM_MARINE if u.type_id == T.MARINE else A.EFFECT_STIM_MARAUDER)
                return True

        if lvl < 2 or not enemies:
            return False

        # Ravager bile on the closest ground enemy
        if u.type_id == T.RAVAGER:
            ground = enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 9)
            if ground:
                u(A.EFFECT_CORROSIVEBILE, ground.closest_to(u).position)
                return True

        # Blink hurt stalkers back (masters)
        if lvl >= 3 and u.type_id == T.STALKER and u.shield == 0 and u.health_percentage < 0.5:
            if self.already_pending_upgrade(U.BLINKTECH) >= 1:
                u(A.EFFECT_BLINK_STALKER, u.position.towards(self.rally_point(), 8))
                return True

        # Kiting for ranged units (masters)
        if lvl >= 3 and u.ground_range > 3 and u.weapon_cooldown > 0:
            closest = enemies.closest_to(u)
            if closest.ground_range < u.ground_range and closest.distance_to(u) < u.ground_range:
                u.move(u.position.towards(closest.position, -2))
                return True

        # Focus fire: lowest-health enemy in range
        in_range = enemies.filter(lambda e: u.target_in_range(e))
        if in_range:
            u.attack(min(in_range, key=lambda e: e.health + e.shield))
            return True
        return False
