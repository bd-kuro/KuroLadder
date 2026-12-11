"""Builds the ladder population: 1000 invented players, each with a name, race, playstyle and habits.
All handles are made up here. Anything that matches a real pro or caster tag is thrown away."""

import json
import random

from .core import MAPS, POPULATION, START_MMR

# Real tags we never want to generate by accident (compared lowercase).
REAL_TAGS = set("""serral maru reynor clem dark hero rogue stats zest ty innovation byun cure solar soo classic trap
parting maxpax showtime heromarine lambo elazer special neeb scarlett astrea harstem uthermal mana nerchio snute tlo
pig bly kelazhur spirit gerald skillous shadow oliveira bunny gumiho dongraegu drg zoun creator ryung dream alive sos
life mc mvp nestea jaedong flash bisu has nice cyan coffee firefly krystianer wayne strange goblin ret stephano lilbow
ptitdrogo marinelord dns denver yogo vanya riptide epic future nina trigger erik cham jimrising disk probe silky
honmono namshar hellraiser rail kas dayshi nightmare time armani dear patience billowy puck noregret bomber polt huk
idra naniwa whitera grubby demuslim kiwikaki destiny catz minigun sen jinro nony tyler artosis tasteless day9 winter
lowko beastyqt vibe neuro rotterdam wardi zombiegrub maynarde nathanias temp0 feardragon risky railgan cuddlebear
kuro loki will ragnarok percival taeja fantasy bogus losira jjakji soulkey hydra curious leenock symbol effort
squirtle seed genius hyun violet nada boxer july savior stork jangbi rain first trust sora mystery impact kingkong
losira hurricane cocoa sacsri pigbaby terminator bbyong super dayshi tod happy moon lyn infi sky th000 fly100""".split())

# Invented name parts -------------------------------------------------------
SYL_A = ["Va", "Ze", "Ko", "Ry", "Mi", "Ta", "Lu", "Ne", "Sa", "Ki", "Dra", "Vo", "Xa", "Ju", "Ha", "Mo", "Ni", "Re",
         "Sy", "Ar", "El", "Or", "Ka", "Ny", "Zu", "Fe", "Qui", "Tho", "Bra", "Cy", "Ve", "Io", "Ash", "Em", "Ul", "Ix"]
SYL_B = ["ren", "xa", "lis", "dor", "mir", "kai", "sho", "vex", "lan", "tor", "ne", "zu", "ra", "lo", "ki", "dax",
         "ven", "ria", "mos", "nix", "the", "ryn", "gan", "dra", "wyn", "sai", "bel", "cor", "ume", "ost", "ika", "ero"]
SYL_C = ["", "", "", "n", "s", "x", "o", "a", "is", "us", "el", "yn", "or", "ax", "ia"]
ADJ = ["Salty", "Sleepy", "Angry", "Silent", "Lucky", "Rusty", "Grumpy", "Tiny", "Mad", "Calm", "Lazy", "Hungry",
       "Frozen", "Burnt", "Lost", "Feral", "Smug", "Shy", "Loud", "Cursed", "Blessed", "Sneaky", "Wobbly", "Broke",
       "Tilted", "Cozy", "Spicy", "Crispy", "Humble", "Bitter", "Dizzy", "Jolly", "Moody", "Noble", "Petty", "Royal"]
NOUN = ["Probe", "Drone", "Marine", "Ling", "Zealot", "Roach", "Medivac", "Pylon", "Overlord", "Stalker", "Hydra",
        "Reaper", "Baneling", "Carrier", "Depot", "Nydus", "Raven", "Queen", "Ghost", "Viking", "Mutalisk", "Archon",
        "Hatchery", "Bunker", "Cannon", "Larva", "Sentry", "Thor", "Mule", "Oracle", "Owl", "Fox", "Otter", "Badger",
        "Crow", "Moth", "Goose", "Lynx", "Mantis", "Heron", "Toad", "Wolf", "Koi", "Gecko", "Yak", "Raccoon",
        "Noodle", "Waffle", "Pickle", "Biscuit", "Potato", "Dumpling", "Toast", "Mango", "Pretzel", "Taco"]
SOLO = ["Nightfall", "Driftwood", "Ironveil", "Quietstorm", "Hollowpoint", "Lowtide", "Redshift", "Coldsnap",
        "Afterglow", "Backdoor", "Deadwind", "Longwar", "Greywatch", "Emberfall", "Stonecutter", "Mistwalker",
        "Latebloom", "Firsthatch", "Twobase", "Skytoss", "Mechboy", "Lingflood", "Macrohard", "Scanless", "Dropship",
        "Wallbreak", "Blinkfail", "Offcreep", "Noinject", "Supplyblock", "Idlescv", "Lategas", "Thirdcc", "Gasfirst",
        "Proxyboy", "Cheesewheel", "Allinorafk", "Ggnore", "Notsmurf", "Realsmurf", "Altf4", "Laddertilt", "Onemoregame",
        "Justmacro", "Fpsdrop", "Lagspike", "Mousepad", "Capslock", "Hotkeyless", "Apmspam", "Slowhands", "Fatfinger",
        "Offrace", "Mainrace", "Bronzehero", "Goldforever", "Platstuck", "Diamonddog", "Masterchef", "Almostgm"]
CASUAL_PRE = ["x", "the", "its", "mr", "big", "lil", "not", "im", "og", "el", "dr", "sir", "ya", "just"]
CLAN_PARTS = ["KR", "VX", "NOX", "ZEN", "ASH", "ION", "RVN", "ODN", "SOL", "LUX", "FEN", "TAO", "ARK", "HEX", "MYR",
              "ONI", "PAX", "QRT", "RIFT", "SKY", "TIDE", "UMB", "VOID", "WREN", "YRS", "ZRK", "BLD", "CRW", "DSK",
              "EMB", "FRST", "GLM", "HVN", "IRN", "JNX", "KLN", "LNR", "MRK", "NTH", "ORB"]
COUNTRIES = ["US", "US", "US", "CA", "MX", "BR", "KR", "KR", "CN", "TW", "JP", "DE", "DE", "FR", "PL", "PL", "SE",
             "FI", "NO", "DK", "NL", "GB", "GB", "ES", "IT", "UA", "RU", "AU", "NZ", "CL", "AR", "PE", "CZ", "AT"]

STYLE_NAMES = {"standard": "Standard", "macro": "Greedy macro", "allin": "All-in", "turtle": "Turtle",
               "harass": "Harasser", "cheese": "Cheeser", "timing": "Timing attacks"}
STYLE_BLURB = {
    "standard": "Plays it straight: expands on time, attacks when the army looks right.",
    "macro": "Takes bases early and attacks late with a big army. Punish the greed or get outscaled.",
    "allin": "Stays on one or two bases and hits hard early. Hold it and the game is yours.",
    "turtle": "Sits behind static defense and moves out very late.",
    "harass": "Sends small squads at your mineral lines while the main army waits.",
    "cheese": "Proxies, 12 pools, cannon rushes. Scout early.",
    "timing": "Moves out a little earlier than most with a sharp attack.",
}
MANNER_BLURB = {"friendly": "Friendly in chat", "neutral": "Says the usual glhf / gg", "quiet": "Barely types",
                "salty": "Gets salty when losing", "toxic": "Bad manners", "meme": "Jokes around in chat",
                "tryhard": "All business"}


def _barcode(rng):
    return "".join(rng.choice("lI") for _ in range(rng.randint(8, 12)))


def make_name(rng, used, league):
    for _ in range(200):
        roll = rng.random()
        if league in ("masters", "grandmaster") and roll < 0.05:
            name = _barcode(rng)
        elif roll < 0.40:
            name = rng.choice(SYL_A) + rng.choice(SYL_B) + rng.choice(SYL_C)
            if rng.random() < 0.25:
                name = rng.choice(SYL_A) + rng.choice(SYL_B).lower() + rng.choice(SYL_B)
        elif roll < 0.68:
            name = rng.choice(ADJ) + rng.choice(NOUN)
        elif roll < 0.82:
            name = rng.choice(SOLO)
        elif roll < 0.92:
            name = rng.choice(CASUAL_PRE) + rng.choice(NOUN)
            if rng.random() < 0.5:
                name = name.lower()
        else:
            name = rng.choice(NOUN) + rng.choice(["Enjoyer", "Main", "Abuser", "Lord", "Dad", "Gamer", "Andy", "God", "King", "Fan"])
        style = rng.random()
        if style < 0.12:
            name = name.lower()
        elif style < 0.16:
            name = name.upper() if len(name) <= 7 else name
        key = name.lower()
        if key in used or key in REAL_TAGS or len(name) < 3 or len(name) > 12:
            continue
        used.add(key)
        return name
    raise RuntimeError("could not make a unique name")


def weighted(rng, table):
    r = rng.random() * sum(w for _, w in table)
    for v, w in table:
        r -= w
        if r <= 0:
            return v
    return table[-1][0]


# Where a player comes from: (key, weight, how far below their ceiling they start, how fast they learn,
# games-per-day multiplier, profile blurb)
BACKGROUNDS = [
    ("rts_vet", 16, (0, 160), 0.004, 1.0, "Has played RTS games for years"),
    ("returning", 14, (300, 700), 0.012, 1.0, "Back after a long break, shaking off the rust"),
    ("new", 16, (500, 1100), 0.006, 1.0, "New to StarCraft"),
    ("fps", 9, (400, 900), 0.007, 1.1, "Came over from shooters: fast hands, still learning to macro"),
    ("grinder", 12, (200, 500), 0.008, 2.2, "Plays every single day"),
    ("casual", 15, (100, 400), 0.003, 0.45, "A few games on the weekend"),
    ("theory", 8, (300, 650), 0.004, 0.5, "Watches every tournament, rarely plays"),
    ("offrace", 6, (300, 600), 0.010, 1.0, "Switched race this season"),
    ("campaign", 4, (600, 1000), 0.005, 0.7, "Just finished the campaign and queued up"),
]
BACKGROUND_BLURB = {b[0]: b[5] for b in BACKGROUNDS}
BACKGROUND_BLURB["smurf"] = "Suspiciously good for a new account"


def make_bot(rng, used, league, lo, hi, clans, top_heavy=False):
    """One invented player. Lower leagues cheese and panic more; higher leagues play more and macro more.
    lo..hi is the range their ceiling (potential) is drawn from; they start somewhere below it."""
    if top_heavy:
        # GM thins out toward the very top
        skill = lo + (hi - lo) * (rng.random() ** 2.2)
    else:
        skill = rng.uniform(lo, hi)
    potential = skill
    bg = weighted(rng, [(b, b[1]) for b in BACKGROUNDS])
    skill = max(900.0, potential - rng.uniform(*bg[2]) * (0.4 if potential < 2000 else 0.7))
    low = league in ("bronze", "silver", "gold")
    high = league in ("masters", "grandmaster")
    race = weighted(rng, [("terran", 33), ("zerg", 32), ("protoss", 31), ("random", 4 if not high else 1)])
    style = weighted(rng, [("standard", 34), ("macro", 12 if low else 20), ("allin", 14 if low else 9),
                           ("turtle", 12 if low else 5), ("harass", 6 if low else 13),
                           ("cheese", 12 if low else (6 if not high else 3)), ("timing", 10 if low else 14)])
    manner = weighted(rng, [("friendly", 18), ("neutral", 30), ("quiet", 18), ("salty", 14), ("toxic", 5),
                            ("meme", 8), ("tryhard", 7 if not high else 16)])
    gg = weighted(rng, [("normal", 66), ("early", 15), ("ragequit", 9 if manner in ("salty", "toxic") else 5),
                        ("never", 9 if low else 3)])
    talk = {"quiet": rng.uniform(0.0, 0.2), "tryhard": rng.uniform(0.1, 0.35)}.get(manner, rng.uniform(0.2, 0.95))
    panic = clampf(rng.gauss(0.6 if low else (0.25 if high else 0.42), 0.2))
    tilt = clampf(rng.gauss(0.55 if manner in ("salty", "toxic") else 0.32, 0.2))
    # games per day: most people play a few, grinders play a lot
    activity = min(26.0, max(0.25, rng.lognormvariate(1.0, 0.7) * (1.35 if high else 1.0) * bg[4]))
    # slow change of the ceiling itself: most people plateau, some keep improving, some slide
    trend = weighted(rng, [(0.0, 62), (rng.uniform(1.0, 5.0), 18), (rng.uniform(-4.0, -1.0), 16), (rng.uniform(6, 12), 4)])
    clan = rng.choice(clans) if rng.random() < 0.24 else ""
    maps = list(MAPS)
    rng.shuffle(maps)
    name = make_name(rng, used, league)
    mmr = START_MMR
    extra = dict(bg=bg[0], pot=round(potential, 1), learn=round(bg[3] * rng.uniform(0.7, 1.4), 4))
    return dict(
        name=name, clan=clan, country=rng.choice(COUNTRIES), race=race, style=style, manner=manner,
        talk=round(talk, 2), panic=round(panic, 2), tilt=round(tilt, 2), gg=gg,
        skill=skill, mmr=mmr, peak=0.0, season_peak=0.0,
        wins=0, losses=0, s_wins=0, s_losses=0, streak=0,
        activity=round(activity, 2), tz=rng.choice([-8, -6, -5, -5, -3, 0, 1, 1, 2, 3, 8, 9, 9, 10]),
        night=round(rng.random(), 2), trend=round(trend, 2), form=0.0,
        off_t=round(rng.gauss(0, 45), 1), off_z=round(rng.gauss(0, 45), 1), off_p=round(rng.gauss(0, 45), 1),
        fav_map=maps[0], bad_map=maps[-1], last_played=0.0, joined="", retired=0, extra=json.dumps(extra),
    )


def clampf(v, lo=0.02, hi=0.98):
    return lo if v < lo else hi if v > hi else v


BOT_COLUMNS = ["name", "clan", "country", "race", "style", "manner", "talk", "panic", "tilt", "gg", "skill", "mmr",
               "peak", "season_peak", "wins", "losses", "s_wins", "s_losses", "streak", "activity", "tz", "night",
               "trend", "form", "off_t", "off_z", "off_p", "fav_map", "bad_map", "last_played", "joined", "retired",
               "extra"]


def generate(store, seed=None, season_key=""):
    """Create the whole starting ladder in the database. Returns how many bots were made."""
    rng = random.Random(seed)
    used = set()
    clans = []
    while len(clans) < 46:
        c = rng.choice(CLAN_PARTS) + (rng.choice(["", "", "x", "z", "s"]) if rng.random() < 0.3 else "")
        if c not in clans:
            clans.append(c)
    rows = []
    for league, count, lo, hi in POPULATION:
        for _ in range(count):
            b = make_bot(rng, used, league, lo, hi, clans, top_heavy=(league == "grandmaster"))
            b["joined"] = season_key
            rows.append(tuple(b[c] for c in BOT_COLUMNS))
    store.many(f"INSERT INTO bots ({','.join(BOT_COLUMNS)}) VALUES ({','.join('?' * len(BOT_COLUMNS))})", rows)
    store.set("clans", clans)
    return len(rows)


def newcomer(store, rng, season_key):
    """A fresh account joining the ladder (replaces someone who quit). Starts unranked like everyone
    did. Now and then it is a smurf: already very good, on a new name."""
    used = {r["name"].lower() for r in store.q("SELECT name FROM bots")}
    clans = store.get("clans", ["KR"])
    league, _, lo, hi = weighted(rng, [(p, p[1]) for p in POPULATION if p[0] != "grandmaster"])
    b = make_bot(rng, used, league, lo, hi, clans)
    b["joined"] = season_key
    if rng.random() < 0.12:
        x = json.loads(b["extra"])
        x.update(bg="smurf", pot=round(rng.uniform(4600, 6200), 1))
        b["skill"] = x["pot"] - rng.uniform(0, 150)
        b["activity"] = max(b["activity"], 6.0)
        b["extra"] = json.dumps(x)
    return store.run(f"INSERT INTO bots ({','.join(BOT_COLUMNS)}) VALUES ({','.join('?' * len(BOT_COLUMNS))})",
                     tuple(b[c] for c in BOT_COLUMNS))
