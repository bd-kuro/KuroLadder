"""What the Learn tab teaches.

Built on PiG's free "Bronze to GM" 2023 series (Terran, Protoss and Zerg). His build orders and his
league-by-league plan are the base; the explanations are rewritten here, and anything the balance
patches since 2023 changed is updated and marked. Watch the series itself for the real thing.

Text uses a tiny markup the Learn page understands: blank line = new paragraph, "- " = bullet,
"  - " = sub-bullet, **bold**.

Build steps: [when, what, [what that building does next, ...]]. "when" is a supply count or a
trigger such as "@100 gas". `check` lists the buildings the app looks for in your replay to grade
the opening: [replay name, target supply or None, label, target time in seconds or None]. Targets are
only filled in where PiG's notes give a number; otherwise the app only checks the order.
"""

PATCH_NAME = "5.0.17"
PATCH_NOTE = (
    "The live game is patch 5.0.17, which kept the balance of 5.0.15 (the 5.0.16 economy experiment with 8 starting "
    "workers was rolled back). PiG recorded this series on patch 5.0.11 in 2023. Builds and timings below still work; "
    "where a later patch changed a unit or ability the series relies on, the step is updated and marked **Patch**."
)

CREDIT = dict(
    who="PiG",
    text=("These guides follow PiG's free Bronze to GM series from 2023. The build orders and the league-by-league plan "
          "are his; the wording is ours, and anything the balance patches changed since then is updated. His videos go "
          "far deeper than any text can, so watch along."),
    links=[
        ["Terran Bronze to GM (2023)", "https://www.youtube.com/playlist?list=PLOrKQEirgvjC6wYzKFAYaIBI5kaIS9NX5"],
        ["Protoss Bronze to GM (2023)", "https://www.youtube.com/playlist?list=PLOrKQEirgvjCQ6jqwTI48TsG8G-kFJ0Vf"],
        ["Zerg Bronze to GM (2023)", "https://www.youtube.com/playlist?list=PLOrKQEirgvjD0h2N70b__CNnBkypGp0oz"],
        ["Protoss Bronze to GM (2021, chargelot style)", "https://youtube.com/playlist?list=PLOrKQEirgvjBJrKM31yhwA8v54pcBuXsx"],
        ["Zerg Bronze to GM (2021, roach style)", "https://youtube.com/playlist?list=PLFUDU8AOevUd6ej64SOB429mHyuRL-XC9"],
    ],
)

PATCH_CHANGES = {
    "terran": [
        "Widow Mines only stay cloaked while reloading if you have **Drilling Claws** (it used to be any Armory).",
        "The Liberator range upgrade now gives +2 range instead of +3.",
        "Vikings cost 125/75 (were 150/75). The Armory costs 150/50 and infantry upgrades are cheaper.",
        "The Cyclone is back to its 2023 version, so the Cyclone openers below work as PiG showed them.",
        "Planetary Fortress armor is 2 (was 3).",
    ],
    "protoss": [
        "**Shield Battery Overcharge no longer exists.** The Nexus has Energy Recharge instead: it gives 50 energy to a "
        "battery or unit near the Nexus, on a 45 second cooldown. Wherever the old notes said save energy for "
        "Overcharge, keep Nexus energy ready for Energy Recharge on your batteries instead.",
        "Shield Batteries are tougher (200 shields / 200 HP).",
        "Immortals are cheaper (250/100). Colossi have fewer shields and more HP (100/250).",
        "Disruptor shots do 100 damage (+100 vs shields) with a slightly bigger radius, so they no longer one-shot "
        "most bio or Zerg units. Expect to need two hits or a follow-up.",
        "Psionic Storm now does 110 damage over 6 seconds (was 80 over 3) in a bigger radius, with 1 less cast range. "
        "It hits a wider area for longer, but units that walk out early take less.",
        "Stalkers build faster from a Gateway (27 s) and Observers build faster.",
    ],
    "zerg": [
        "Queens cost 175 minerals (were 150) and Hatcheries 275 (were 300). Your build order stays the same.",
        "Spore Crawlers hit harder (20 damage) but have less HP (300).",
        "The Spire is cheaper and faster (150/150, 66 s), so Mutalisk and Corruptor answers come sooner.",
        "Creep from a Hatchery spreads a little wider (radius 13).",
        "Centrifugal Hooks gives Banelings +5 HP again.",
    ],
}

# ----------------------------------------------------------------------------------------------
# Basics that apply to every race
# ----------------------------------------------------------------------------------------------
COMMON_BASICS = [
    dict(title="Muscle memory is the whole game", text=(
        "Everything you do at the start of the game should end up as automatic as tying your shoes. Doing something right "
        "once is not the goal; doing it the same way, in the same order, every game until you stop thinking about it is.\n\n"
        "That is why these guides keep you on one build for a long time. If you change the order every game, the habit "
        "never forms. Once the mechanics run on their own, your attention is free for the actual opponent, and you get "
        "that calm, rhythmic flow even in the lower leagues.")),
    dict(title="Control groups and camera keys", text=(
        "Set these up once and never change them. A layout that works for most people:\n\n"
        "- **1** main army, **2** second army (your early scout lives here), **3** drop defense or counter-attack squad\n"
        "- **4** town halls, **5–6** production, **9** upgrade buildings\n"
        "- **F1–F4** camera spots on your bases, **F5** your rally point\n"
        "- A **dumping key** (spacebar or ~) that pulls units out of every group, so a unit on a special job can't be "
        "dragged back into the army by accident\n"
        "- Set control groups to **steal** units by default (a unit can only be on one group). Only do this if you have the "
        "discipline to stop panic-mashing keys.\n\n"
        "PiG keeps **select all army** unbound until Plat or Diamond so it doesn't replace proper control group habits. "
        "Put patrol on an easy key (Q) and move commands to the left side of the keyboard.")),
    dict(title="Benchmark every game", text=(
        "After a game, rewind instead of looking at the score screen, and write down a few numbers: when you hit your "
        "worker target, when your attack left home, and what it had. The goal is not a perfect number. The goal is a "
        "slightly better number than last time.\n\n"
        "KuroLadder does part of this for you: pick a build on the **Builds** tab and every game you play with it is "
        "graded against it on the match screen.")),
    dict(title="Watching your own replays", text=(
        "The most important skill in StarCraft is teaching yourself.\n\n"
        "- Watch at 4x speed from a corner. Look only for worker production stopping, money piling up and supply blocks.\n"
        "- When you find one, don't just say \"I shouldn't do that\". Find **why**: did you stop following the macro "
        "cycle? Did a harass unit make you stare at it?\n"
        "- Write yourself a set play for that exact moment (\"reaper shows up: a-move queen and lings at it, queue "
        "workers off the hall key, check it died, back to the cycle\") and picture yourself doing it.\n"
        "- Look hardest at moments where you panicked, froze or felt lost. Those are the most valuable ones to fix.\n"
        "- In the replay, **D** shows production, **U** shows units; flick between them.")),
    dict(title="When to look at the minimap", text=(
        "Constantly. You can only afford to once your build is automatic. Anything that makes you pause or wonder what to "
        "do next is a spot to study in the replay and turn into a set play.")),
    dict(title="Play the other races a little", text=(
        "If you don't know what the enemy's buildings and units do, you can't read what they're planning. Spending "
        "about 5% of your games on the other races fixes that fast.")),
    dict(title="Reading the opponent: greed or aggression", text=(
        "Most scouting boils down to one question.\n\n"
        "- **Signs of greed:** extra bases, lots of workers, lots of gas, lots of tech, upgrade buildings.\n"
        "- **Signs of aggression:** fewer bases, fewer workers, less gas, little tech, no upgrades.\n\n"
        "If what you see doesn't add up to a normal game (\"where is everything?\"), scout harder. Something is coming.")),
]

# ----------------------------------------------------------------------------------------------
# Races
# ----------------------------------------------------------------------------------------------
RACES = {
    "terran": dict(
        name="Terran",
        style=("PiG's 2023 Terran path opens **1-1-1** (one Barracks, Factory and Starport) and adds a safety Siege Tank and "
               "Bunker by default. That gets you tanks and air units early and makes almost every rush easy to hold. "
               "From there it's a 2-base marine-tank-medivac push, sharpened league by league into matchup-specific "
               "styles."),
        basics=[
            dict(title="Terran setup", text=(
                "- Production on **5** (Barracks) and **6** (Factories and Starports). Many pros put everything on one key; "
                "PiG splits it a little and tabs through with spare mouse buttons.\n"
                "- Command Centers on **4**, Engineering Bays and Armories on **9**.\n"
                "- Put **lift** on Z for add-on swaps, patrol on Q.\n"
                "- Have two dedicated builder SCVs: one builds depots all game, the second joins in once your 4 Barracks "
                "are down.")),
            dict(title="Terran macro cycle (about every 25 seconds)", text=(
                "1. MULEs on minerals, queue 2 SCVs per Command Center.\n"
                "2. Queue units: 3 Marines or 1 Marauder per Barracks (by add-on), a Tank, 2 Medivacs.\n"
                "3. Add depots.\n\n"
                "Once you hit your SCV target and are focused on attacking, stop SCVs and save Orbital energy for scans. "
                "When you're maxed or just after a big fight, stop adding depots.")),
            dict(title="Habits to build from game one", text=(
                "- Never stop making SCVs.\n"
                "- Queue the builder SCV back to minerals after every structure.\n"
                "- Build several structures at once.\n"
                "- Add every new unit to its control group.\n"
                "- Set your camera spots at the start of every game.")),
            dict(title="Batch your buildings", text=(
                "Past the early game, never build one Barracks at a time. Drop two or more together, come back 30 seconds "
                "later and add add-ons to all of them. If you're floating 1000 minerals, drop six Barracks, add-ons a "
                "minute later, done: huge production for very little attention. Building them one by one with add-ons "
                "trickling in over five minutes is the most expensive way to spend your attention.")),
            dict(title="Terran builds are modular", text=(
                "Most openings plug into either follow-up:\n\n"
                "- **Macro:** 3rd Command Center, two Engineering Bays, then 2-base and 3-base production (5 Barracks, "
                "then 8, maybe a 2nd Factory or Starport).\n"
                "- **2-base aggression:** 5 Barracks as fast as possible, one Engineering Bay, maybe skip the 4th gas, no 3rd "
                "Command Center: just units, good fights and micro.")),
        ],
        stages=[
            dict(id="t1", leagues=["bronze"], title="Bronze: the opening and the macro cycle", focus=[
                "Learn the 1-1-1 opening and play it identically every game.",
                "Basic habits: constant SCVs, depots on time, builders back to mining.",
                "Run the macro cycle about every 25 seconds.",
                "Attack when stim, combat shields and +1 are done with 3+ tanks and 2+ medivacs. If it fails, regroup and go again with the next 3 tanks.",
            ], builds=["t_111"], answers=["t_proxy", "t_5roach", "t_1basebc", "t_cannon"]),
            dict(id="t2", leagues=["silver"], title="Silver: set up the push, start benchmarking", focus=[
                "Set up the attack: siege just in range of their army, then stim and move up to it.",
                "Leapfrog tanks forward with shift-queued unsiege and siege.",
                "Stutter step: alternate move and attack-move. Away from melee units; forwards when you have the bigger army.",
                "Stim the whole army but move it in small boxed groups so you don't clump it all up.",
                "Benchmark 45 SCVs, your 4th Barracks start and your attack time every game. Then watch each replay against the build order.",
                "Second half of Silver: pause Factory and Starport production until the 4 Barracks start; re-make the army control group a few times early; leave marines out as spotters.",
            ], builds=["t_111", "t_111_pause"], answers=["t_ravager420", "t_pylonblock", "t_gassteal"]),
            dict(id="t3", leagues=["gold"], title="Gold: add-on swaps and urgency", focus=[
                "Swap the Factory and Starport onto the Barracks reactors so they start producing sooner.",
                "Fly your first Viking (or a Liberator later in Gold) through their base to scout and harass.",
                "Organisation first, then **urgency**: bounce between your army and home faster, batch actions into one motion, move your hand to the next key before you need it.",
                "Expect to mismacro a little while you push harder. That's fine.",
            ], builds=["t_111_swap"], answers=["t_1basetank", "t_proxy"]),
            dict(id="t4", leagues=["platinum"], title="Platinum: reaper openers and matchup builds", focus=[
                "Open Reaper first in some matchups to learn split attention: harass with it while the opening keeps running.",
                "Note the reaper opener is weaker to early rushes: your reactor marines come about 50 seconds later.",
                "TvZ switches to Widow Mines; TvP gets the Bunker before the 2nd gas; TvT opens with an 8-marine drop.",
                "Batch structures (see Basics). Build your set responses to the weird stuff Plat players do.",
            ], builds=["t_reaper_tvz", "t_reaper_tvp", "t_reaper_tvt"], answers=["t_proxyvr", "t_cannon", "t_dts", "t_proxy3rax", "t_5roach"]),
            dict(id="t5", leagues=["diamond"], title="Diamond: sharper openers, more scouting", focus=[
                "TvP: 2-Cyclone drop with marine pressure, into bio-mine with a Raven.",
                "TvZ: 6 Hellions + Liberator opener into bio-mine, then a 3-base 8-Barracks push. Hit multiple places at once.",
                "TvT: double-gas Reapers and Cyclones into Ravens, a 3-tank 2-Raven push, then 5 Barracks and 2 Factories.",
                "Give every SCV a fixed job in the build. Rally the gas SCV inside the geyser.",
                "Your first Barracks unit should start at about 1:28. Build depots in one tidy grid you always revisit.",
                "Write your plan per matchup: opener, standard army, pre-planned attack timings.",
            ], builds=["t_cyclone_tvp", "t_hellion_tvz", "t_raven_tvt"], answers=["t_chargelotprism", "t_ravagerling4", "t_tvt3rax"]),
            dict(id="t6", leagues=["masters", "grandmaster"], title="Masters to GM: refined matchup styles", focus=[
                "TvZ: 4th Command Center, then 6–8 Barracks, 2 more Factories with tanks, Ghosts to EMP casters and snipe Ultralisks.",
                "Hit hard with the first Medivacs and mines, then keep a drop squad hitting the opposite side of the map.",
                "TvP: 1-Barracks expand with Reaper, mines and Raven, Ghosts plus Vikings once you have 4 Medivacs, then a Fusion Core.",
                "TvT: Liberator–Tank–Viking crawls, a faster 2nd and 3rd Starport, win the air first.",
            ], builds=["t_m_tvp"], answers=["t_storm", "t_phoenixcolo", "t_2gate", "t_masszealot"]),
        ],
    ),
    "protoss": dict(
        name="Protoss",
        style=("PiG's 2023 Protoss path is built around **double Robotics Facility**: Immortals, Colossi and later "
               "Disruptors winning on the ground with very efficient units, plus Zealots and Archons in support. The big "
               "weakness is air, so scouting with extra Observers is a core habit, and you switch to Stargate tech when "
               "you see air coming."),
        basics=[
            dict(title="Protoss setup", text=(
                "- Nexuses on **4**, Gateways on **5**, Robos and Stargates on **6**, Forges and Cybernetics Cores on **9**.\n"
                "- Set up **rapid fire** for warping in every unit type.\n"
                "- PiG's rule for the series: no select-all-army key until Diamond.")),
            dict(title="Protoss macro cycle", text=(
                "1. Chrono and queue probes on every Nexus until your target.\n"
                "2. Queue Robo units, warp in Gateway units.\n"
                "3. Pylons.\n\n"
                "Do it in the same order every time.")),
            dict(title="When your macro falls behind", text=(
                "Spend the money in one go instead of trickling it out: queue extra probes, queue extra units, drop several "
                "pylons, and do several steps of the build at once.")),
            dict(title="Gateway units early, then economy", text=(
                "Make 3 Stalkers from the first Gateway and warp in 3 more when Warpgate finishes (Adepts or Zealots are "
                "fine if you prefer). After those six units, around 4:30, **stop Gateway production** and put everything "
                "into probes and tech. Only make units if you see aggression coming, until both bases are saturated and "
                "your production is up.")),
        ],
        stages=[
            dict(id="p1", leagues=["bronze", "silver"], title="Bronze and Silver: the double Robo opening", focus=[
                "Learn the standard double-Robo build and play it the same way every game.",
                "Hide your scouting probe behind their natural. No expansion at 3:30 means 1-base play: keep making units and Immortals, add a battery or two, extra pylons, and scout with the Observer.",
                "Move out when your Warp Prism pops, with Archons warped in at the front.",
                "Rewind after the game: upgrades, unit count, probe count at the push. PiG's reference push: 8:56, 45 probes, 13 Zealots, 7 Immortals, 3 Colossi, +1 and Charge, 142 supply.",
            ], builds=["p_robo"], answers=["p_cheese", "p_1base"]),
            dict(id="p2", leagues=["gold"], title="Gold: gases on time, stutter step, Observers", focus=[
                "Take the natural's gases at 12 workers on the natural, not 16–18.",
                "Stutter step back when they outnumber you and you outrange them; forward when you outnumber them.",
                "More Observer scouting; check for switches to air.",
                "Losing probes to a drop just before your all-in? Don't rebuild them. Your army lost nothing, theirs did: attack immediately.",
                "Vs mine drops: pre-split probes once drops are common. If you react late, don't pull probes, just take the hit.",
            ], builds=["p_robo"], answers=["p_turtle", "p_minedrop"]),
            dict(id="p3", leagues=["platinum"], title="Platinum: Disruptors, a 3rd base, set responses", focus=[
                "Add Disruptors on their own control group. Make them follow an Immortal, then aim the shots in fights; later, steer the shots manually.",
                "Take the 3rd Nexus after 2 bases are saturated (about 5:30) and hit the same robo-charge-archon attack off 3 bases and 66 probes.",
                "PvP: learn the 2-gate opening as a simple 4-gate all-in first.",
                "Plat is where weird stuff shows up. Build small memorised set responses instead of throwing away your build.",
            ], builds=["p_robo3", "p_pvp4gate"], answers=["p_therapy", "p_proxyrax", "p_nexusrush", "p_cannonpvp", "p_5rax", "p_shnydus", "p_pylonblock"]),
            dict(id="p4", leagues=["diamond"], title="Diamond: PvP expand, adept scouting, vision", focus=[
                "PvP: plug the 2-gate opening into an expand with Robo and tech.",
                "PvZ: every game, adept-scout what's coming out of eggs, natural saturation at 3:00, gas and tech in the main. Speed Observer, and always a 2nd Observer; at 6:00 check behind all their bases for a Spire.",
                "PvZ alternative opener: pylon block at their natural with a double-Adept harass.",
                "PvT: spotting pylons and extra Observers every game so drops and Liberators can't pick you apart.",
            ], builds=["p_pvp_expand", "p_pvz_block"], answers=["p_6adept", "p_2gaszealot", "p_mutas", "p_proxyraxpvt", "p_2gas1base"]),
            dict(id="p5", leagues=["masters", "grandmaster"], title="Masters to GM", focus=[
                "PiG never finished this part in the 2023 style: taking heavy robo to GM works but asks for a lot of patience. He suggests the later episodes of his 2021 Protoss series from here.",
                "PvT ideas: Robo first for Observer scouting, then 3 bases into Stalker–Zealot–Disruptor with a single Colossus to bait Vikings.",
                "PvZ ideas: Oracle into 3rd, Charge and +1, fast Templar Archives and a Prism with High Templar warp-ins hitting around 6:36; or a 3-base Colossus–Disruptor–Zealot–Archon timing.",
                "PvP: 2-gate expand into a Prism-Adept poke with Immortals, then 8 gates of Glaive Adepts.",
            ], builds=["p_pvp_expand"], answers=[]),
        ],
    ),
    "zerg": dict(
        name="Zerg",
        style=("PiG's 2023 Zerg path is **mass Zergling–Baneling**: very mobile, lots of damage, fragile, and mineral "
               "hungry, so you take bases and Hatcheries much faster than a roach player. Backstabs, counter-attacks and "
               "base trades are your strengths. (His 2021 series teaches the easier roach style if you prefer it.)"),
        basics=[
            dict(title="Zerg setup", text=(
                "- **1** Hatcheries, **2–3** army, **4** creep Queens, **5** injecting Queens (optional), **6** drop defence or backstab squad.\n"
                "- Idle worker on **~**, move commands on the left of the keyboard.\n"
                "- Injects: PiG uses camera spots and boxes the Queens; most players prefer the base-camera inject method "
                "because it's easier to spam. Pick one and keep it.\n"
                "- Rapid fire for creep tumors and Corrosive Bile.")),
            dict(title="Zerg macro cycle (about every 30 seconds)", text=(
                "1. Inject every Hatchery.\n"
                "2. Make drones or army.\n"
                "3. Make overlords.\n\n"
                "Steps 2 and 3 can swap. Just do it in the same order every game. Shift-deselect and control-group eggs "
                "so new units join the right group.")),
            dict(title="Hatcheries are production", text=(
                "Zerglings eat larvae, so this style needs lots of Hatcheries. Plan for 5 bases plus 2 macro Hatcheries. "
                "Past the first few minutes, the build is a list you do in order whenever you have spare money between "
                "macro cycles. Exact times matter less than always doing the same order.")),
            dict(title="Spreading creep", text=(
                "Two extra Queens (your 4th and 5th) exist just to spread creep and defend; build them around your "
                "round of safety Zerglings.\n\n"
                "- Place tumors at the front and between your bases.\n"
                "- Two or three tumors per lane is enough to cover the map. Re-spread existing tumors instead of spamming "
                "new ones.\n"
                "- Do a full creep cycle: box tumors on one side of the map, spread, jump to the next spot, repeat. Tying "
                "it to the end of each macro cycle puts you ahead of most players.")),
        ],
        stages=[
            dict(id="z1", leagues=["bronze", "silver"], title="Bronze and Silver: mass ling-bane", focus=[
                "Learn the 3-Hatch ling-bane build and the inject–drones–overlords cycle.",
                "Stop droning at 54 drones (3 mineral lines, 2 gases), then Lair, 2 Evolution Chambers, 2 macro Hatcheries and a double expand.",
                "Attack when +1/+1 and Baneling speed finish and you've made at least 3 straight rounds of ling-bane.",
                "Benchmark: 54 drones at about 5:30. PiG's attacks went out around 8:00–9:15 with 30–45 Banelings.",
            ], builds=["z_lingbane"], answers=["z_air", "z_1base", "z_12pool"]),
            dict(id="z2", leagues=["gold"], title="Gold: split armies and steal control groups", focus=[
                "ZvZ: add one Spine Crawler at the natural after the 3rd Hatchery.",
                "Sacrifice an Overlord into their main at 4:00 every ZvT and ZvP.",
                "Practice splitting units off with control group stealing: a backstab squad waiting beside their natural, and your attack split in two so you hit the natural and the 3rd at once.",
            ], builds=["z_lingbane"], answers=["z_lib", "z_12pool", "z_1base"]),
            dict(id="z3", leagues=["platinum"], title="Platinum: creep, overlord sacrifice, roach ZvZ", focus=[
                "Add the two creep Queens and real creep spread.",
                "Overlord sacrifice at 4:00 every game: sort what you see into greed or aggression.",
                "Ling scouts around the map for vision.",
                "ZvZ: switch to a 2-base Roach wall-off style.",
                "If a game drags on: 70 drones, 6 gases, Infestation Pit, Hive, Ultralisks.",
            ], builds=["z_lingbane_creep", "z_zvz_roach"], answers=["z_1baselingbane", "z_turtle"]),
            dict(id="z4", leagues=["diamond"], title="Diamond: gas pulls, scouting, replay study", focus=[
                "Pull off gas at 100 (start Zergling speed), go back on gas around 3:30 with the first main inject.",
                "Scout every game, keep splitting units, and study your replays for the moments you froze.",
                "ZvP: Hydralisks off 6 gases. ZvT: Infestors off 4–5 gases. ZvT vs mech: Roach Warren and straight to 4 gases.",
                "Diamond 1: delay the Baneling Nest and 2nd gas until about 4:15 (8 drones on the 3rd) and make safety lings only when you see threats.",
                "Don't commit to the 1-1 ling-bane attack every game; only when it looks likely to work. Otherwise keep macroing, run-bys, flanks and Lair tech.",
            ], builds=["z_lingbane_gaspull", "z_lingbane_d1"], answers=["z_zvpsg", "z_mech", "z_no3rdp", "z_zvzlings", "z_zvzmuta", "z_minemarine"]),
            dict(id="z5", leagues=["masters", "grandmaster"], title="Masters to GM", focus=[
                "Stop drone-scouting if you want: 16 Hatch instead of 17 and a bit more money every game (you'll need better reactions to proxies and 12 pools).",
                "ZvZ: fake the Roach build while going 2-base Mutalisks, then switch into Roaches for real. Or a Nydus Roach all-in off the same opening.",
                "ZvT: 8 Queens every game, Baneling Nest and 2nd gas late, Infestors when safe. Pause drones for a round of army at 54, 63 and about 80 drones.",
                "ZvP: Roaches first, then Ravager–ling–bane; single Evolution Chamber rushing melee upgrades to +2.",
            ], builds=["z_m_zvz", "z_m_zvt"], answers=["z_hellbat", "z_reaper", "z_gasfirst", "z_dts", "z_blocked", "z_basetrade"]),
        ],
    ),
}

# ----------------------------------------------------------------------------------------------
# Build orders
# ----------------------------------------------------------------------------------------------
_T111 = [
    ["14", "Supply Depot"],
    ["16", "Barracks", ["Reactor", "Marines non-stop"]],
    ["16", "Refinery", ["Send an SCV across the map to scout"]],
    ["19", "Orbital Command", ["(the Barracks Reactor is building at the same time)"]],
    ["19", "Command Center"],
    ["20", "Supply Depot"],
    ["21", "Factory", ["Tech Lab", "Siege Tanks"]],
    ["22", "2nd Refinery"],
    ["23", "Bunker"],
    ["@Factory done", "Starport", ["Viking: fly it through their main to scout", "Reactor", "Medivacs"]],
    ["next", "3 more Barracks (4 total)", ["2 Tech Labs, 2 Reactors", "Stim, then Combat Shields, then Concussive Shells",
                                           "Marines and Marauders"]],
    ["next", "Engineering Bay + 3rd and 4th Refinery", ["+1 Infantry Weapons"]],
]
_T111_CHECK = [["SupplyDepot", 14, "Depot"], ["Barracks", 16, "Barracks"], ["Refinery", 16, "Refinery"],
               ["CommandCenter", 19, "Command Center"], ["SupplyDepot", 20, "2nd depot"], ["Factory", 21, "Factory"],
               ["Refinery", 22, "2nd Refinery"], ["Bunker", 23, "Bunker"], ["Starport", None, "Starport"],
               ["Barracks", None, "2nd Barracks"], ["Barracks", None, "3rd Barracks"], ["Barracks", None, "4th Barracks"]]
_T_BENCH = [dict(kind="workers", n=45, ref=330, label="45 SCVs", note="PiG: possible by 5:30. His games: 5:33–5:36.")]

BUILDS = {
    # ---------------------------------------------------------------- Terran
    "t_111": dict(race="terran", vs=["t", "z", "p"], name="1-1-1 into 4-Barracks push", stage="t1",
                  summary="One Barracks, Factory and Starport, a safety tank and bunker, then a 2-base marine–tank–medivac push.",
                  steps=_T111, check=_T111_CHECK, bench=_T_BENCH,
                  attack="Move out when Stim, Combat Shields and +1 are done and you have 3+ tanks and 2+ Medivacs. If it doesn't win, go again with the next 3 tanks.",
                  scout="Scout SCV: no buildings in their base means a proxy (see Answers). Then hide it behind their natural; no natural at 3:30 means scan their main.",
                  source="Terran episode 1 (Bronze)"),
    "t_111_pause": dict(race="terran", vs=["t", "z", "p"], name="1-1-1, paused production", stage="t2",
                        summary="Same opening, but Factory and Starport pause until the 4 Barracks are down, so the push comes together sooner.",
                        steps=[s if s[1] not in ("Factory", "Starport") else (
                            ["21", "Factory", ["Tech Lab", "One Siege Tank", "Pause until the 4 Barracks start", "Then Siege Tanks non-stop"]]
                            if s[1] == "Factory" else
                            ["@Factory done", "Starport", ["Viking: fly it through their main", "Reactor", "Pause until the 4 Barracks start", "Then Medivacs"]])
                            for s in _T111],
                        check=_T111_CHECK, bench=_T_BENCH,
                        attack="Same attack. Your second builder SCV only joins the depot builder after the 4 Barracks go down.",
                        source="Terran episode 3 (Silver part 2)"),
    "t_111_swap": dict(race="terran", vs=["t", "z", "p"], name="1-1-1 with add-on swaps", stage="t3",
                       summary="The Factory and Starport land on the Barracks' Reactor to produce immediately, then build their own add-ons.",
                       steps=[
                           ["14", "Supply Depot"],
                           ["16", "Barracks", ["Reactor", "Marines non-stop"]],
                           ["16", "Refinery", ["Send an SCV across the map"]],
                           ["19", "Orbital Command + Reactor"],
                           ["19", "Command Center"],
                           ["20", "Supply Depot"],
                           ["21", "Factory", ["Tech Lab", "One Siege Tank", "Swap onto the Barracks Reactor and build a Reactor",
                                              "Swap off again and build a Tech Lab", "Siege Tanks; start your depot builder"]],
                           ["22", "2nd Refinery"],
                           ["23", "Bunker"],
                           ["@Factory done", "Starport", ["Viking: fly through their main, now also land it in their main to scout",
                                                         "Reactor", "Swap off and build a Reactor", "Medivacs"]],
                           ["next", "3 more Barracks", ["Land them on the spare Reactors / Tech Labs; one builds its own Tech Lab",
                                                       "2nd builder SCV joins soon after", "Stim + Combat Shields"]],
                           ["next", "Engineering Bay + 3rd and 4th Refinery", ["+1 Infantry Weapons"]],
                       ], check=_T111_CHECK, bench=_T_BENCH,
                       attack="Same push, with a little more speed and killer instinct. Late Gold: swap the Viking for a Liberator and actually harass with it.",
                       source="Terran episodes 4–5 (Gold)"),
    "t_reaper_tvz": dict(race="terran", vs=["z"], name="TvZ: Reaper 1-1-1, Widow Mines", stage="t4",
                         summary="Reaper first, Liberator harass, Widow Mines instead of tanks after the first one.",
                         steps=[
                             ["14", "Supply Depot"],
                             ["16", "Barracks", ["Reaper", "Marine", "Reactor", "Marines non-stop"]],
                             ["16", "Refinery", ["Send an SCV across the map"]],
                             ["19", "Orbital Command + Reactor"],
                             ["19", "Command Center"],
                             ["20", "Supply Depot"],
                             ["21", "Factory", ["Tech Lab", "One safety Siege Tank", "Swap onto the Barracks Reactor, build a Reactor",
                                                "Swap off and build another **Reactor**", "Widow Mines non-stop"]],
                             ["22", "2nd Refinery"],
                             ["23", "Bunker"],
                             ["@Factory done", "Starport", ["Liberator: harass", "Reactor", "Swap off and build a Reactor", "Medivacs"]],
                             ["next", "3 more Barracks", ["One builds its own Tech Lab", "Stim + Combat Shields"]],
                             ["next", "Engineering Bay + 3rd and 4th Refinery", ["+1 Infantry Weapons"]],
                             ["as you move out", "3rd Command Center, 2nd Engineering Bay, Armory"],
                             ["later", "2nd Factory with Tech Lab", ["**Drilling Claws** (Patch: needed now for mines to stay cloaked while reloading)"]],
                             ["later", "3 more Barracks (2 Tech Labs, 1 Reactor)"],
                         ],
                         check=[["SupplyDepot", 14, "Depot"], ["Barracks", 16, "Barracks"], ["Refinery", 16, "Refinery"],
                                ["CommandCenter", 19, "Command Center"], ["SupplyDepot", 20, "2nd depot"], ["Factory", 21, "Factory"],
                                ["Refinery", 22, "2nd Refinery"], ["Bunker", 23, "Bunker"], ["Starport", None, "Starport"]],
                         bench=_T_BENCH,
                         attack="Keep the main army sitting just outside their creep, pre-spread, and stim when they engage. Drop the back of their bases constantly (send a marine drop the moment each Medivac pops). Leave the safety tank at home covering your 3rd.",
                         notes=["Scatter Widow Mines on attack paths to spot and weaken run-bys.",
                                "If you float a few thousand minerals, build 2–3 Command Centers. Plant them as Planetary Fortresses on location if they're passive; build at home and float them if they're aggressive."],
                         source="Terran episode 6 (Plat part 1)"),
    "t_reaper_tvp": dict(race="terran", vs=["p"], name="TvP: Reaper 1-1-1, early Bunker", stage="t4",
                         summary="Reaper first with the Bunker before the 2nd gas, ready for a chrono'd Adept.",
                         steps=[
                             ["14", "Supply Depot"],
                             ["16", "Barracks", ["Reaper", "Marine", "Reactor", "Marines non-stop"]],
                             ["16", "Refinery", ["Send an SCV across the map"]],
                             ["19", "Orbital Command + Reactor"],
                             ["19", "Command Center"],
                             ["20", "Supply Depot"],
                             ["21", "Factory", ["Tech Lab", "Siege Tank", "Swap onto the Reactor, build a Reactor", "Swap off, build a Tech Lab", "Tanks"]],
                             ["22", "Bunker", ["Even earlier (right after the 2nd depot) if they make a Zealot first"]],
                             ["23", "2nd Refinery"],
                             ["@Factory done", "Starport", ["Liberator: harass", "Reactor", "Swap off, build a Reactor", "Medivacs"]],
                             ["next", "3 more Barracks", ["Stim + Combat Shields"]],
                             ["next", "Engineering Bay + 3rd and 4th Refinery", ["+1 Infantry Weapons"]],
                         ],
                         check=[["SupplyDepot", 14, "Depot"], ["Barracks", 16, "Barracks"], ["Refinery", 16, "Refinery"],
                                ["CommandCenter", 19, "Command Center"], ["SupplyDepot", 20, "2nd depot"], ["Factory", 21, "Factory"],
                                ["Bunker", 22, "Bunker"], ["Refinery", 23, "2nd Refinery"], ["Starport", None, "Starport"]],
                         bench=_T_BENCH,
                         notes=["Spot a Zealot first: the Gateway is lit up (producing) before the Cybernetics Core is done.",
                                "Switch tanks to Widow Mines against heavy Zealot styles."],
                         source="Terran episode 6 (Plat part 1)"),
    "t_reaper_tvt": dict(race="terran", vs=["t"], name="TvT: Reaper 1-1-1, 8-marine drop", stage="t4",
                         summary="Early Bunker like TvP, and the first Medivac carries an 8-marine drop.",
                         steps=[
                             ["14", "Supply Depot"],
                             ["16", "Barracks", ["Reaper", "Marine", "Reactor", "Marines non-stop"]],
                             ["16", "Refinery", ["Send an SCV across the map"]],
                             ["19", "Orbital Command + Reactor"],
                             ["19", "Command Center"],
                             ["20", "Supply Depot"],
                             ["22", "Factory", ["Tech Lab", "Siege Tank", "Swap onto the Reactor, build a Reactor", "Swap off, build a Tech Lab", "Tanks"]],
                             ["22", "Bunker"],
                             ["23", "2nd Refinery"],
                             ["@Factory done", "Starport", ["Medivac: 8-marine drop", "Reactor", "Swap off, build a Reactor", "Medivacs"]],
                             ["next", "3 more Barracks", ["Stim + Combat Shields"]],
                             ["next", "Engineering Bay + 3rd and 4th Refinery", ["+1 Infantry Weapons"]],
                         ],
                         check=[["SupplyDepot", 14, "Depot"], ["Barracks", 16, "Barracks"], ["Refinery", 16, "Refinery"],
                                ["CommandCenter", 19, "Command Center"], ["SupplyDepot", 20, "2nd depot"], ["Factory", 22, "Factory"],
                                ["Bunker", 22, "Bunker"], ["Refinery", 23, "2nd Refinery"], ["Starport", None, "Starport"]],
                         bench=_T_BENCH, source="Terran episode 6 (Plat part 1)"),
    "t_cyclone_tvp": dict(race="terran", vs=["p"], name="TvP: 2-Cyclone drop into bio-mine", stage="t5",
                          summary="Reaper expand, 2 Cyclones dropped in their main with marines poking the front, then bio-mine with a Raven.",
                          steps=[
                              ["16", "Barracks", ["Reaper", "2 Marines", "Reactor"]],
                              ["16", "Refinery"],
                              ["19", "Command Center + Orbital"],
                              ["~22", "Bunker before the 2nd Refinery"],
                              ["next", "Factory", ["2 Cyclones (first one clears an Adept if needed)"]],
                              ["next", "Starport", ["Medivac: drop both Cyclones in their main"]],
                              ["push", "Move marines out ahead to pressure the front, unseen if possible"],
                              ["next", "2nd and 3rd Barracks"],
                              ["next", "Raven + Siege Tank, then swap add-ons around into bio-mine"],
                              ["next", "3rd and 4th Refinery + Engineering Bay"],
                              ["next", "4th and 5th Barracks for a 2-base follow-up, or a 3rd Command Center for macro"],
                          ],
                          check=[["Barracks", 16, "Barracks"], ["Refinery", 16, "Refinery"], ["CommandCenter", None, "Command Center"],
                                 ["Bunker", None, "Bunker"], ["Refinery", None, "2nd Refinery"], ["Factory", None, "Factory"], ["Starport", None, "Starport"]],
                          bench=_T_BENCH,
                          attack="Start with the 2-base aggressive follow-up. Against Colossus, hit their 3rd while dropping the main again and again to split them up. Lift your main Command Center to your 3rd to keep mining while the push continues.",
                          notes=["If Cyclones ever get nerfed again, drop 2–3 Widow Mines instead.",
                                 "Add **Drilling Claws** (Patch: it replaced the Armory as the requirement) so mines stay cloaked while reloading, and keep killing Observers with the Raven and scans."],
                          source="Terran episodes 7–8 (Diamond)"),
    "t_hellion_tvz": dict(race="terran", vs=["z"], name="TvZ: Hellion–Liberator into bio-mine", stage="t5",
                          summary="6 Hellions and a Liberator harass while you take a fast 3rd, then bio-mine and an 8-Barracks 3-base push.",
                          steps=[
                              ["16", "Barracks", ["Reaper", "Marine", "Reactor", "Swap off", "Tech Lab + Marines, Stim, then Shields"]],
                              ["16", "Refinery"],
                              ["19", "Orbital Command + Reaper, send an SCV to see if they expanded", ["Against a 16 pool, keep the Reaper home a little first"]],
                              ["20", "Command Center at the natural"],
                              ["20/21", "Supply Depot (this SCV is your main builder)"],
                              ["next", "Factory", ["Swap onto the Reactor", "6 Hellions", "Swap off, build a Reactor", "Widow Mines"]],
                              ["@400 minerals", "3rd Command Center"],
                              ["next", "Starport + 2nd Refinery", ["Liberator", "Reactor", "Swap off, build a Reactor", "Medivacs"]],
                              ["next", "2nd and 3rd Barracks, then 2 Engineering Bays, 3rd and 4th Refinery"],
                              ["next", "4th and 5th Barracks, Armory"],
                              ["macro", "2nd Factory (Tech Lab, Drilling Claws, mines), 4th Command Center, 3 more Barracks with Tech Labs"],
                          ],
                          check=[["Barracks", 16, "Barracks"], ["Refinery", 16, "Refinery"], ["CommandCenter", 20, "Command Center"],
                                 ["SupplyDepot", 20, "2nd depot"], ["Factory", None, "Factory"], ["CommandCenter", None, "3rd Command Center"],
                                 ["Starport", None, "Starport"]],
                          bench=_T_BENCH,
                          attack="Diamond 2 plan: 3 bases and 8 Barracks, no 4th base or 2nd Factory yet. Commit hard to the push. Attack in several places; make the Zerg engage into your spread army.",
                          notes=["Keep poking with the Hellions and Liberator to pin the Zerg's attention, then go back to perfect macro.",
                                 "Press Stop on Medivacs if they're unloading onto ling-bane.",
                                 "With marauders in the army, ctrl-click the marines back: a simple micro with a big payoff.",
                                 "Wall off all entrances to your 3rd; add a Bunker there if run-bys keep happening."],
                          source="Terran episodes 7–8 (Diamond)"),
    "t_raven_tvt": dict(race="terran", vs=["t"], name="TvT: double-gas Reaper–Cyclone into Ravens", stage="t5",
                        summary="2 Reapers, Hellion and Cyclone, 2 Ravens with Interference Matrix, then a 3-tank 2-Raven push.",
                        steps=[
                            ["16", "Barracks", ["2 Reapers", "Reactor", "Marines"]],
                            ["16", "Refinery"],
                            ["17", "2nd Refinery (about 0:55)"],
                            ["@100 gas", "Factory, pull 3 workers off gas", ["Hellion", "Cyclone", "Tech Lab", "Siege Tanks"]],
                            ["19", "Orbital Command"],
                            ["20", "2nd Supply Depot"],
                            ["@400 minerals", "Command Center (about 2:20), workers back on gas"],
                            ["next", "Starport + depot", ["Tech Lab", "Raven + Interference Matrix", "2nd Raven"]],
                            ["next", "3rd Refinery (when the Command Center is about 75% done)"],
                            ["after the push", "3rd Command Center, 2nd and 3rd Barracks, 2 Engineering Bays, 3rd/4th gas, 4th and 5th Barracks, Armory, 2nd Factory"],
                        ],
                        check=[["Barracks", 16, "Barracks"], ["Refinery", 16, "Refinery"], ["Refinery", 17, "2nd Refinery"],
                               ["Factory", 20, "Factory"], ["CommandCenter", None, "Command Center", 140], ["Starport", None, "Starport"]],
                        bench=_T_BENCH,
                        attack="Push with 3 tanks and 2 Ravens, scan to judge the fight, otherwise find an easy siege angle, pick things off and go home. Treat it almost like an all-in while learning it. PiG's benchmark: 6:22 outside their natural with 3 tanks, a Cyclone, 2 Ravens, 2 Vikings, a Hellion and 8 marines.",
                        notes=["Staying on 5 Barracks and 2 Factories and focusing on fights is the easiest way to take control of TvT.",
                               "Forward positions matter: they force the opponent to do something about you."],
                        source="Terran episodes 7–8 (Diamond)"),
    "t_m_tvp": dict(race="terran", vs=["p"], name="TvP: 1-Barracks expand, mines and Raven", stage="t6",
                    summary="No scouting SCV, Reaper checks for proxies, mines and a Raven, skip the Bunker, then Ghosts and Vikings.",
                    steps=[
                        ["16", "Barracks", ["Reaper (check for proxies, then help intercept the Adept)", "2 Marines", "Reactor"]],
                        ["next", "2nd Supply Depot"],
                        ["next", "Factory", ["2 Widow Mines", "Tech Lab", "Siege Tank", "Swap off, build a Reactor", "Widow Mines"]],
                        ["—", "Skip the Bunker"],
                        ["next", "2nd Refinery"],
                        ["next", "Starport", ["Medivac", "Tech Lab", "Raven", "Swap off, build a Reactor", "Medivacs"]],
                        ["next", "2nd and 3rd Barracks (land on the Starport/Factory add-ons)"],
                        ["next", "Engineering Bay + 3rd/4th Refinery"],
                        ["next", "3rd Command Center"],
                        ["next", "4th and 5th Barracks (Tech Lab + Reactor)"],
                        ["next", "Ghost Academy; switch to Vikings after 4 Medivacs"],
                        ["next", "2nd Starport"],
                        ["later", "4th Command Center, 5th/6th gas, 3 more Barracks, Fusion Core (Liberator range, Medivac energy)"],
                    ],
                    check=[["Barracks", None, "Barracks"], ["CommandCenter", None, "Command Center"], ["SupplyDepot", None, "2nd depot"],
                           ["Factory", None, "Factory"], ["Refinery", None, "2nd Refinery"], ["Starport", None, "Starport"]],
                    bench=_T_BENCH, source="Terran episode 10 (Masters to GM)"),

    # ---------------------------------------------------------------- Protoss
    "p_robo": dict(race="protoss", vs=["t", "z", "p"], name="Double Robo 2-base push", stage="p1",
                   summary="6 Stalkers for safety, then probes and two Robos: Immortals, Colossi, Charge, Archons, and a big push when the Prism pops.",
                   steps=[
                       ["14", "Pylon"],
                       ["16", "Gateway", ["Probe goes to scout once it's placed", "3 Stalkers"]],
                       ["16/17", "Assimilator"],
                       ["20", "Nexus"],
                       ["20", "Cybernetics Core"],
                       ["21", "2nd Assimilator"],
                       ["22", "Pylon"],
                       ["@Core done", "Stalker + Warpgate research, chrono both"],
                       ["@150/100", "Robotics Facility", ["Observer", "Immortal"]],
                       ["33", "2 Gateways + Pylon", ["Warp in 3 more Stalkers when they become Warpgates"]],
                       ["@12 on natural", "3rd and 4th Assimilator (Bronze/Silver often takes these late at 16–18: fix it)"],
                       ["50–55", "2nd Robo + Robotics Bay", ["2 Colossi", "Immortals non-stop + Extended Thermal Lance"]],
                       ["70", "Both bases full: stop probes at 44"],
                       ["next", "Twilight Council + Forge", ["Charge", "+1 Ground Weapons"]],
                       ["next", "5 Gateways + Templar Archives"],
                       ["@production done", "Warp in Zealots from now on"],
                       ["next", "Warp Prism: move out as it pops, warp Archons in at the front, push"],
                   ],
                   check=[["Pylon", 14, "Pylon"], ["Gateway", 16, "Gateway"], ["Assimilator", 17, "Assimilator"],
                          ["Nexus", 20, "Nexus"], ["CyberneticsCore", 20, "Cybernetics Core"], ["Assimilator", 21, "2nd Assimilator"],
                          ["Pylon", 22, "2nd Pylon"], ["RoboticsFacility", None, "Robotics Facility"], ["Gateway", 33, "2nd Gateway"],
                          ["Gateway", 33, "3rd Gateway"], ["RoboticsFacility", 52, "2nd Robo"], ["RoboticsBay", 52, "Robotics Bay"]],
                   bench=[dict(kind="workers", n=44, ref=None, label="44 probes", note="Both bases saturated; stop probes here."),
                          dict(kind="supply", n=140, ref=536, label="140 supply", note="PiG's reference push left at 8:56 with 142 supply.")],
                   attack="Move out when the Warp Prism pops with Charge and +1, warp Archons in at the front. PiG's reference: 8:56, 45 probes, 13 Zealots, 7 Immortals, 3 Colossi (a 4th and the Prism about to pop), 142 supply.",
                   scout="Hide the probe behind their natural. No expansion at 3:30: keep making units and Immortals, add a battery or two and pylons, and scout with the Observer.",
                   source="Protoss sessions 1–2 (Bronze to Gold)"),
    "p_robo3": dict(race="protoss", vs=["t", "z", "p"], name="Double Robo off 3 bases", stage="p3",
                    summary="The same build with a 3rd Nexus after saturating 2 bases, adding Disruptors, for a 66-probe push.",
                    steps=[
                        ["14", "Pylon"],
                        ["16", "Gateway", ["Probe scouts", "3 Stalkers"]],
                        ["16/17", "Assimilator"],
                        ["20", "Nexus"],
                        ["20", "Cybernetics Core"],
                        ["21", "2nd Assimilator"],
                        ["22", "Pylon"],
                        ["@Core done", "Stalker + Warpgate, chrono both"],
                        ["@150/100", "Robotics Facility", ["Observer", "Immortal"]],
                        ["33", "2 Gateways + Pylon", ["3 more Stalkers"]],
                        ["@12 on natural", "3rd and 4th Assimilator"],
                        ["50–55", "2nd Robo + Robotics Bay", ["2 Colossi", "Immortals + Extended Thermal Lance", "Disruptors join from Plat"]],
                        ["~5:30", "3rd Nexus (squeeze it in just before the first Colossi), keep making probes"],
                        ["next", "Twilight Council + Forge", ["Charge", "+1 Ground Weapons"]],
                        ["next", "5 Gateways + Templar Archives, then Zealots, Prism, Archons, push"],
                    ],
                    check=[["Pylon", 14, "Pylon"], ["Gateway", 16, "Gateway"], ["Assimilator", 17, "Assimilator"],
                           ["Nexus", 20, "Nexus"], ["CyberneticsCore", 20, "Cybernetics Core"], ["Assimilator", 21, "2nd Assimilator"],
                           ["RoboticsFacility", None, "Robotics Facility"], ["RoboticsFacility", 52, "2nd Robo"], ["RoboticsBay", 52, "Robotics Bay"],
                           ["Nexus", None, "3rd Nexus", 330]],
                    bench=[dict(kind="workers", n=66, ref=None, label="66 probes", note="3 bases saturated.")],
                    attack="Same robo–Charge–Archon attack, now off 3 bases and 66 probes. If you're under threat, the Colossi come before the Nexus.",
                    notes=["**Patch:** Disruptor shots now do 100 (+100 vs shields), so against Zerg and bio they no longer one-shot most units. Aim for clumps and follow up."],
                    source="Protoss session 3 (Plat)"),
    "p_pvp4gate": dict(race="protoss", vs=["p"], name="PvP: 2-gate into 4-gate", stage="p3",
                       summary="The standard PvP 2-gate opening, played as a simple 4-gate all-in hitting around 4:00 with 10 Stalkers.",
                       steps=[
                           ["16", "Gateway (chrono probes only here)", ["Probe scouts, then hides in their 4th base"]],
                           ["17", "Assimilator"],
                           ["18", "2nd Assimilator"],
                           ["19", "2nd Gateway"],
                           ["20", "Cybernetics Core"],
                           ["21", "2nd Pylon at home"],
                           ["@Gateways done", "2 Stalkers (chrono both), 2 Stalkers, 2 Stalkers + chrono Warpgate"],
                           ["next", "Proxy Pylon with a Gateway next to it"],
                           ["next", "4th Gateway at home, one more Pylon at the front of the natural"],
                           ["~4:00", "Join the first 6 Stalkers with a warp-in of 4 and attack, keep warping in"],
                       ],
                       check=[["Gateway", 16, "Gateway"], ["Assimilator", 17, "Assimilator"], ["Assimilator", 18, "2nd Assimilator"],
                              ["Gateway", 19, "2nd Gateway"], ["CyberneticsCore", 20, "Cybernetics Core"], ["Pylon", 21, "2nd Pylon"]],
                       bench=[], attack="Hit at about 4:00 with 10 Stalkers and keep warping in.", source="Protoss session 3 (Plat)"),
    "p_pvp_expand": dict(race="protoss", vs=["p"], name="PvP: 2-gate expand into Robo", stage="p4",
                         summary="Same 2-gate start with Sentries, then cut probes, Nexus and battery, Robo and a double-Robo transition.",
                         steps=[
                             ["16", "Gateway (chrono probes only here)", ["Probe scouts, then hides in their 4th base"]],
                             ["17", "Assimilator"],
                             ["18", "2nd Assimilator"],
                             ["19", "2nd Gateway"],
                             ["20", "Cybernetics Core"],
                             ["21", "2nd Pylon at home"],
                             ["@Gateways done", "2 Stalkers, 2 Sentries, 2 Stalkers"],
                             ["~26 probes", "Cut probes at about 18 on minerals (one scouting, one building the Nexus)"],
                             ["next", "3rd Pylon on the low ground"],
                             ["next", "Nexus + Shield Battery"],
                             ["next", "Robo (after the 5th and 6th Gateway units start) + Pylon", ["Masters+: Prism to drop 2 Adepts, Immortal, Observer, Immortal"]],
                             ["next", "Resume probes"],
                             ["next", "3rd and 4th Assimilator at 12–16 on the natural, 2nd Robo + Robotics Bay"],
                         ],
                         check=[["Gateway", 16, "Gateway"], ["Assimilator", 17, "Assimilator"], ["Assimilator", 18, "2nd Assimilator"],
                                ["Gateway", 19, "2nd Gateway"], ["CyberneticsCore", 20, "Cybernetics Core"], ["Pylon", 21, "2nd Pylon"],
                                ["Nexus", None, "Nexus"], ["RoboticsFacility", None, "Robotics Facility"]],
                         bench=[],
                         notes=["**Patch:** keep Nexus energy ready for Energy Recharge on the battery (Battery Overcharge is gone).",
                                "Against a 1-gate expand (Masters+): block their natural with a probe, then a pylon; if they still expand, drop your Nexus right after your 2 Stalkers and prioritise probes. Against their usual Stargate, go Twilight for Blink and a 3rd."],
                         source="Protoss sessions 4–6 (Diamond to GM)"),
    "p_pvz_block": dict(race="protoss", vs=["z"], name="PvZ: Pylon block and double Adept", stage="p4",
                        summary="Block their natural with a probe and pylon, harass with 2 Adepts, then the double-Robo plan with a 3rd Nexus.",
                        steps=[
                            ["13", "Pylon, then send a probe to block the Zerg natural (after its first mineral trip)"],
                            ["next", "Keep making probes; chrono a little earlier (about 0:24)"],
                            ["16", "Gateway", ["Adept + chrono", "Adept + chrono (next 2 chronos on probes)", "Stalker"]],
                            ["17", "Assimilator"],
                            ["20", "Nexus"],
                            ["20", "Cybernetics Core"],
                            ["21", "2nd Assimilator"],
                            ["22", "2nd Pylon"],
                            ["next", "Robotics Facility"],
                            ["next", "2nd Gateway to finish the wall"],
                            ["@12–16 on natural", "3rd and 4th Assimilator"],
                            ["next", "2nd Robo + Robotics Bay", ["Observer, 2 Immortals, Observer, 2 Colossi, 2 Disruptors, then Immortals"]],
                            ["next", "3rd Nexus, Twilight + Forge, 6 Gateways (3–4 partly walling the 3rd)"],
                        ],
                        check=[["Pylon", 13, "Pylon"], ["Gateway", 16, "Gateway"], ["Assimilator", 17, "Assimilator"],
                               ["Nexus", 20, "Nexus"], ["CyberneticsCore", 20, "Cybernetics Core"], ["Assimilator", 21, "2nd Assimilator"],
                               ["RoboticsFacility", None, "Robotics Facility"]],
                        bench=[], notes=["The block and Adepts scout any all-in, force lings, and practice your multitasking."],
                        source="Protoss session 5 (Diamond part 2)"),

    # ---------------------------------------------------------------- Zerg
    "z_lingbane": dict(race="zerg", vs=["t", "z", "p"], name="3-Hatch mass ling-bane", stage="z1",
                       summary="Hatch–gas–pool, a fast 3rd, 54 drones, then 7 Hatcheries of Zerglings and Banelings with +1/+1 and Baneling speed.",
                       steps=[
                           ["14", "14th drone scouts, then queue it back to main minerals"],
                           ["17", "Hatchery (natural)"],
                           ["18", "Extractor"],
                           ["17", "Spawning Pool"],
                           ["32", "3rd Hatchery", ["Overlord + 3rd Queen at 31"]],
                           ["4:00", "Send an Overlord into their base"],
                           ["@natural saturated", "Baneling Nest + 2nd Extractor", ["One round of Zerglings for safety"]],
                           ["54 drones", "Stop droning (3 mineral lines, 2 gases)"],
                           ["next", "Lair + 2 Evolution Chambers (a bit earlier if you have spare money)"],
                           ["@Lair done", "+1 Melee, +1 Carapace, Baneling speed"],
                           ["next", "2 macro Hatcheries + double expand (aim for 7 Hatcheries: 5 bases + 2 macro)"],
                           ["next", "Mass Zergling–Baneling"],
                       ],
                       check=[["Hatchery", 17, "Natural Hatchery"], ["Extractor", 18, "Extractor"], ["SpawningPool", 17, "Spawning Pool"],
                              ["Hatchery", 32, "3rd Hatchery"], ["BanelingNest", None, "Baneling Nest"], ["Extractor", None, "2nd Extractor"],
                              ["EvolutionChamber", None, "Evolution Chamber"], ["EvolutionChamber", None, "2nd Evolution Chamber"]],
                       bench=[dict(kind="workers", n=54, ref=330, label="54 drones", note="PiG's games: 5:30 on every map.")],
                       attack="Attack when +1/+1 and Baneling speed finish and you've made at least 3 rounds of just ling-bane. PiG's attacks: 8:08 with 33 Banelings and 99 lings; 9:00 with 36 and 163.",
                       notes=["**Patch:** Queens cost 175 and Hatcheries 275 now. The order doesn't change."],
                       source="Zerg episode 1 (Bronze/Silver)"),
    "z_lingbane_creep": dict(race="zerg", vs=["t", "z", "p"], name="Ling-bane with creep Queens", stage="z3",
                             summary="The same build with two extra Queens for creep and defence around the safety lings.",
                             steps=[
                                 ["14", "14th drone scouts"],
                                 ["17", "Hatchery (natural)"],
                                 ["18", "Extractor"],
                                 ["17", "Spawning Pool"],
                                 ["32", "3rd Hatchery", ["Overlord + 3rd Queen at 31"]],
                                 ["4:00", "Overlord sacrifice into their base"],
                                 ["@natural saturated", "Baneling Nest + 2nd Extractor", ["One round of safety Zerglings", "4th and 5th Queen: creep and defence"]],
                                 ["54 drones", "Stop droning"],
                                 ["next", "Lair + 2 Evolution Chambers"],
                                 ["@Lair done", "+1/+1 and Baneling speed"],
                                 ["next", "2 macro Hatcheries + double expand, mass ling-bane"],
                             ],
                             check=[["Hatchery", 17, "Natural Hatchery"], ["Extractor", 18, "Extractor"], ["SpawningPool", 17, "Spawning Pool"],
                                    ["Hatchery", 32, "3rd Hatchery"], ["BanelingNest", None, "Baneling Nest"], ["EvolutionChamber", None, "Evolution Chamber"]],
                             bench=[dict(kind="workers", n=54, ref=330, label="54 drones", note="PiG: about 5:30.")],
                             attack="Same timing. If the game drags on: 70 drones, 6 gases, Infestation Pit, Hive, Ultralisk Cavern and Chitinous Plating.",
                             source="Zerg episode 3 (Plat)"),
    "z_zvz_roach": dict(race="zerg", vs=["z"], name="ZvZ: 2-base Roach wall-off", stage="z3",
                        summary="Queens and lings early, Evolution Chambers and the Roach Warren walling the natural, then a +1 range Roach push.",
                        steps=[
                            ["17", "Hatchery"],
                            ["17", "Spawning Pool"],
                            ["next", "2 Queens + 4 Zerglings, then a 3rd Queen straight away"],
                            ["28", "Overlord"],
                            ["36", "2 Extractors + Spine Crawler", ["Re-rally the main to its own minerals"]],
                            ["3:30", "2 Evolution Chambers + Roach Warren as a wall", ["3rd Queen holds position in the gap so lings can't get in"]],
                            ["@100 gas", "Lair + 3rd Extractor"],
                            ["next", "+1 Missile Attacks"],
                            ["41 drones", "Stop drones (3 gases, 2 mineral lines), pump Roaches"],
                            ["@Lair", "Roach speed"],
                            ["push", "Move out with 16+ Roaches as speed and +1 finish; take the 3rd as the army crosses"],
                        ],
                        check=[["Hatchery", 17, "Natural Hatchery"], ["SpawningPool", 17, "Spawning Pool"], ["Extractor", 36, "Extractor"],
                               ["Extractor", 36, "2nd Extractor"], ["EvolutionChamber", None, "Evolution Chamber", 210], ["RoachWarren", None, "Roach Warren", 210]],
                        bench=[dict(kind="workers", n=41, ref=None, label="41 drones")],
                        notes=["Against a Baneling bust you don't need extra Spines: wall with the Evolution Chambers, make Roaches, rebuild the Warren if it dies.",
                               "Diamond follow-up: drone up as you cross, 4th gas, +2 timing off 52 drones; 5 gases and 55 drones if you want Ravagers. Overseer-scout while waiting for +2."],
                        source="Zerg episodes 3–6 (Plat to Diamond)"),
    "z_lingbane_gaspull": dict(race="zerg", vs=["t", "z", "p"], name="Ling-bane, pulling off gas", stage="z4",
                               summary="Pull drones off gas at 100 for a much stronger opening, back on gas around 3:30.",
                               steps=[
                                   ["14", "14th drone scouts"],
                                   ["17", "Hatchery"],
                                   ["18", "Extractor"],
                                   ["17", "Spawning Pool"],
                                   ["@100 gas", "Zergling speed, pull drones off gas"],
                                   ["32", "3rd Hatchery", ["Overlord + 3rd Queen at 31"]],
                                   ["3:30", "Back on gas (use the first main inject for those drones)"],
                                   ["4:00", "Overlord sacrifice"],
                                   ["@natural saturated", "Baneling Nest + 2nd Extractor", ["Safety lings", "4th and 5th Queen"]],
                                   ["54 drones", "Stop droning, Lair + 2 Evolution Chambers, +1/+1 and Baneling speed, 2 macro Hatcheries, double expand, mass ling-bane"],
                               ],
                               check=[["Hatchery", 17, "Natural Hatchery"], ["Extractor", 18, "Extractor"], ["SpawningPool", 17, "Spawning Pool"],
                                      ["Hatchery", 32, "3rd Hatchery"], ["BanelingNest", None, "Baneling Nest"]],
                               bench=[dict(kind="workers", n=54, ref=330, label="54 drones")],
                               source="Zerg episode 4 (Diamond 3)"),
    "z_lingbane_d1": dict(race="zerg", vs=["t", "p"], name="Ling-bane, delayed Baneling Nest", stage="z4",
                          summary="Squeeze in another round of drones first: Queens before the Baneling Nest, which goes down around 4:15, and safety lings only when needed.",
                          steps=[
                              ["14", "14th drone scouts"],
                              ["17", "Hatchery"],
                              ["18", "Extractor"],
                              ["17", "Spawning Pool"],
                              ["@100 gas", "Zergling speed, pull off gas"],
                              ["32", "3rd Hatchery", ["Overlord + 3rd Queen at 31"]],
                              ["3:30", "Back on gas"],
                              ["@natural saturated", "4th and 5th Queen"],
                              ["4:15", "Baneling Nest + 2nd Extractor (about 8 drones on the 3rd)"],
                              ["54 drones", "Stop droning, Lair + 2 Evolution Chambers, +1/+1 and Baneling speed, 2 macro Hatcheries, double expand"],
                          ],
                          check=[["Hatchery", 17, "Natural Hatchery"], ["Extractor", 18, "Extractor"], ["SpawningPool", 17, "Spawning Pool"],
                                 ["Hatchery", 32, "3rd Hatchery"], ["BanelingNest", None, "Baneling Nest", 255]],
                          bench=[dict(kind="workers", n=54, ref=None, label="54 drones")],
                          notes=["Safety lings only on sight: about 4–6 Zerglings per Adept in ZvP; one round of about 20 once Hellions show up in ZvT.",
                                 "This needs a ring of Overlords for vision and an eye on the minimap."],
                          source="Zerg episode 6 (Diamond 1)"),
    "z_m_zvz": dict(race="zerg", vs=["z"], name="ZvZ: fake Roach, 2-base Mutalisk", stage="z5",
                    summary="Same Roach wall opening, but a Spire goes down at Lair for 8 Mutalisks before a +2 Roach–Ravager all-in.",
                    steps=[
                        ["16", "Hatchery"],
                        ["17", "Spawning Pool"],
                        ["next", "2 Queens + 4 Zerglings, 3rd Queen straight away"],
                        ["28", "Overlord"],
                        ["32", "2 Extractors (no Spine)"],
                        ["3:30", "2 Evolution Chambers + Roach Warren wall"],
                        ["@100 gas", "Lair"],
                        ["@12 on natural", "3rd and 4th Extractor"],
                        ["next", "+1 Missile Attacks; cut drones at 41"],
                        ["@Lair", "Spire + Roach speed", ["4–5 Roaches to secure the 3rd base"]],
                        ["next", "8 Mutalisks to harass, drone behind them to 55 drones and 5 gases"],
                        ["then", "All-in with +2 Roach–Ravager"],
                    ],
                    check=[["Hatchery", 16, "Natural Hatchery"], ["SpawningPool", 17, "Spawning Pool"], ["Extractor", 32, "Extractor"],
                           ["RoachWarren", None, "Roach Warren", 210], ["Spire", None, "Spire"]],
                    bench=[],
                    notes=["**Patch:** the Spire is cheaper and faster now (150/150, 66 s), so this hits a little sooner.",
                           "If they scout the Spire early, skip the Mutalisks, cancel the Spire after the scout leaves and hit a surprise 2-base Roach all-in."],
                    source="Zerg episodes 7–8 (Masters)"),
    "z_m_zvt": dict(race="zerg", vs=["t"], name="ZvT: 8-Queen macro", stage="z5",
                    summary="Queens defend the early game so the Baneling Nest and 2nd gas can wait until the 3rd is nearly saturated.",
                    steps=[
                        ["16", "Hatchery"],
                        ["18", "Extractor"],
                        ["17", "Spawning Pool"],
                        ["@100 gas", "Zergling speed, pull off gas (leave one drone in ZvP)"],
                        ["32", "3rd Hatchery"],
                        ["next", "8 Queens in total; two Queen control groups (defence and creep, plus a backup group)"],
                        ["@3rd mostly saturated", "Baneling Nest + 2nd Extractor"],
                        ["next", "2 Evolution Chambers + Lair, 4th and 5th Hatchery, macro Hatchery"],
                        ["when safe", "3 more gases + Infestation Pit, drone to 63"],
                        ["later", "16 more drones to about 80 when you win a fight or the game drags on"],
                    ],
                    check=[["Hatchery", 16, "Natural Hatchery"], ["Extractor", 18, "Extractor"], ["SpawningPool", 17, "Spawning Pool"],
                           ["Hatchery", 32, "3rd Hatchery"]],
                    bench=[dict(kind="workers", n=54, ref=None, label="54 drones")],
                    attack="Pause drones for at least one round of army at 54, 63 and about 80 drones. Against 8-Barracks, don't go past 63: mass army and look for ambushes and backstabs. Against a 4th Command Center, either kill them off 63 or drone straight to 80 and go Hive.",
                    source="Zerg episodes 7–8 (Masters to GM)"),
}

# ----------------------------------------------------------------------------------------------
# Set responses ("answers"): what to do when you see something specific
# ----------------------------------------------------------------------------------------------
ANSWERS = {
    # Terran
    "t_proxy": dict(race="terran", vs="any", title="Proxy or 12 pool", tell="No buildings in their base, or their Spawning Pool is already finished when your SCV arrives.",
                    do=["Bunker on the high ground and wall off fully.", "Then continue the build, with the Command Center built on the high ground."], style="cheese"),
    "t_5roach": dict(race="terran", vs="z", title="5-Roach pressure", tell="Roaches at about 3:30. If you see the pool first, keep the Reaper home until your Bunker is nearly done.",
                     do=["Pull the marines back; it's fine to let them into the main (no need to raise depots if you've made marines non-stop).",
                         "Grab about 12 SCVs on control group 3 and a-move them just in front of the marines. Fight on top of the ramp as they come up.",
                         "If the Bunker is already up and loaded, just pull SCVs to repair.",
                         "Plat version with a Reaper opener: Bunker on the high ground, Marines and a Cyclone rallied up there, rally SCVs to the main, MULEs only in the main, continue the build."], style="allin"),
    "t_1basebc": dict(race="terran", vs="t", title="1-base Battlecruisers", tell="No expansion at 3:30; scan their main and you'll see a Fusion Core.",
                      do=["Lift the Barracks and build a new Reactor.", "Swap the Starport onto a Reactor and pump Vikings.", "Cancel tanks and build Cyclones."], style="turtle"),
    "t_cannon": dict(race="terran", vs="p", title="Cannon rush", tell="A probe and a pylon near your base early.",
                     do=["Pull 1–2 workers onto the probe and 4 onto the pylon.",
                         "A second probe or an actual Cannon start means it's real: pull almost everything and overcommit. Blocking it without losing SCVs puts you ahead even after losing mining time.",
                         "Too late or nicely walled off: kill the high-ground probes, build a Bunker, 2nd gas and Factory, and break out with one tank. Watch for a Stargate follow-up (Reactor Vikings and Cyclones)."], style="cheese"),
    "t_ravager420": dict(race="terran", vs="z", title="8 Roach–Ravager pressure at 4:20", tell="Roaches and Ravagers at your natural around 4:20.",
                         do=["Siege the tank on the edge if it isn't already.", "Repair the Bunker and put SCVs on autorepair (Alt + repair hotkey).",
                             "Queue a tank and a Liberator.", "Pull marines to the front, behind the Bunker if possible.", "Rebuild depots in the back of the main."], style="timing"),
    "t_pylonblock": dict(race="terran", vs="p", title="Pylon blocking your natural", tell="A pylon on your expansion spot.",
                         do=["Build the Command Center next to it.", "Move it to the right spot as soon as you can and carry on with the build."], style=None),
    "t_gassteal": dict(race="terran", vs="any", title="Gas steal", tell="An enemy Assimilator or Extractor on your main gas.",
                       do=["Take your gas at the normal time on your natural instead.", "Send marines to kill the stolen gas at some point.", "Continue the build."], style=None),
    "t_1basetank": dict(race="terran", vs="t", title="1-base tank push in TvT", tell="No natural, lots of tanks coming.",
                        do=["Put the Starport on a Reactor and make Vikings to win the air.", "Once the air is yours you can't be broken: use Liberators and tanks to slowly break out."], style="allin"),
    "t_proxyvr": dict(race="terran", vs="p", title="Proxy Void Rays", tell="No Stargate at home, Void Rays arriving early.",
                      do=["Make Vikings, Marines, Cyclones. Bunker on the high ground; fall back there if needed.",
                          "A 2nd Starport next to the Barracks plus the 3rd/4th gas.", "Keep the Vikings grouped back until you can kill the Void Rays in 1–2 volleys.",
                          "Build extra depots in the back if they're being sniped."], style="cheese"),
    "t_dts": dict(race="terran", vs="p", title="Dark Templar", tell="Twilight Council and only 2 Gateways at 3:30–4:00, nothing else. It doesn't add up.",
                  do=["Re-scout with the Reaper for a Dark Shrine.", "Sometimes you just have scans saved by luck; that makes it easy.",
                      "Wall your natural with the Bunker and first depots by default: that stops Dark Templar without a Warp Prism.",
                      "You will lose to it sometimes. Don't change your whole build over 1–2 losses."], style="cheese"),
    "t_proxy3rax": dict(race="terran", vs="t", title="Proxy 3-Barracks marine–SCV all-in", tell="No Barracks at home, SCVs missing.",
                        do=["Cancel the Command Center, or better, don't start it if you scouted it.", "Two Bunkers on the high ground (more than one so one gets up).",
                            "Switch to Marines; cancel a Reaper or Reactor you just started.", "Fight with SCVs on a second army key; mineral-walk to surround them on the ramp."], style="cheese"),
    "t_chargelotprism": dict(race="terran", vs="p", title="2-base Chargelot and Warp Prism attack", tell="Lots of Gateways, low gas, a Prism.",
                             do=["Extra Bunkers, a Viking for the Prism in your main.", "Pull everything into one defensive position around your ramp and Bunkers; don't get split up.",
                                 "Hide behind buildings and in chokes so Zealots can't surround. Try to wall the front.", "Marines over everything; once Stim, Shields and enough mines are out, Zealots fall off hard."], style="allin"),
    "t_ravagerling4": dict(race="terran", vs="z", title="Surprise Ravager–Zergling attack at 4:00", tell="Ravagers and lings before you have much out.",
                           do=["Pull to the high ground, Bunker set back from the ramp, SCVs on autorepair next to it.", "Keep your Hellions alive to fight the lings. Make Liberators and Marauders, anything that fights.",
                               "It's a 23-drone attack: you can drop to 10 SCVs and still be fine thanks to MULEs and your harass."], style="allin"),
    "t_tvt3rax": dict(race="terran", vs="t", title="3-Barracks before the 3rd Command Center", tell="Lots of Barracks, no 3rd CC.",
                      do=["Safe: stay home sieged across your bases, light Raven harass, macro to 3 bases.", "If you hit before their Stim, their marines are weak: attacking is fine.",
                          "If they drop you with nothing home: rally to the high ground, pull SCVs back, lift the Command Center, keep producing, put a tank somewhere safe."], style="timing"),
    "t_storm": dict(race="terran", vs="p", title="High Templar with Storm", tell="Templar Archives, High Templar in their army.",
                    do=["Pre-spread your army and try to EMP the Templar.", "Stutter-step a small group in as bait.",
                        "Once the storms are used, keep attacking steadily so they never get energy back.",
                        "**Patch:** Storm covers a bigger area and lasts twice as long now, so spread wider and move out of it fast; the damage comes more slowly than it used to."], style=None),
    "t_phoenixcolo": dict(race="terran", vs="p", title="Phoenix–Colossus", tell="Very fast Robo plus Stargate (Robo before 3:30 after the Stargate).",
                          do=["Hidden 3rd Command Center. Factory: Widow Mine, Cyclone, Tech Lab, then tanks. Starport: 1–2 Vikings, then Vikings non-stop with 2 Medivacs.",
                              "A Cyclone, a Viking and Marines in the main; 6 Marines and a mine in the natural mineral line.",
                              "2nd and 3rd, then 4th and 5th Barracks, one Engineering Bay, pump bio, tanks and Vikings. Only 12 workers on the 3rd.",
                              "Push a side without a ramp, bringing 6 SCVs for Bunkers or Turrets. Kill at least their 3rd.",
                              "Seen very early: skip the Starport, get 2 Cyclones for anti-air, add the Starport later."], style=None),
    "t_2gate": dict(race="terran", vs="p", title="2-Gate pressure", tell="Two Gateways and no natural.",
                    do=["Bunker on the high ground, Cyclones or a tank.", "MULEs down and SCVs rallied to the main.", "Retake the natural afterwards."], style="allin"),
    "t_masszealot": dict(race="terran", vs="p", title="Mass Zealot styles", tell="Scan shows few gases taken.",
                         do=["Keep your army safe and don't get surrounded; fight for map control only when it's free.",
                             "Drilling Claws and two Widow Mine drops down each edge to punish the lack of detection.",
                             "Once you're bigger, a huge bio–Ghost–mine push. Be patient with Stim: they'll back off a lot."], style=None),
    # Protoss
    "p_cheese": dict(race="protoss", vs="any", title="12 pool or proxy", tell="Pool already finished when your probe arrives, or no buildings in a Terran or Protoss main.",
                     do=["Stop probes at 20 and don't build the Nexus.", "2nd Pylon, 2nd Gateway, Cybernetics Core.", "2 Zealots, then Stalkers, Adepts or Zealots.",
                         "Shield Battery at the natural, 3rd Pylon, then the Nexus and probes again once money is spare. Resume the build."], style="cheese"),
    "p_1base": dict(race="protoss", vs="any", title="No expansion at 3:30", tell="Your hidden probe sees no natural.",
                    do=["Keep warping in units and Immortals non-stop.", "A Shield Battery or two at your natural, extra Pylons.", "Scout with the Observer and react."], style="allin"),
    "p_turtle": dict(race="protoss", vs="any", title="Sky Toss, Battlecruisers or turtling", tell="Lots of tech and static defence, few Gateways or Barracks.",
                     do=["Option 1, kill them: Twilight for Blink and a 2-base Blink all-in; blink onto the capital ships, add Chargelots, maybe warp Zealots into the main.",
                         "Option 2, out-macro them: take the 3rd and 4th right away, 80 probes, 2 Stargates, air upgrades.",
                         "Void Rays wreck Battlecruisers if you ambush them before they Yamato. Tempests are the ultimate anti-capital-ship unit: spot with an Observer or Oracle, shoot, pull back.",
                         "Against many Battlecruisers: more bases and lots of cannons and batteries so teleports into your base get crushed. After they teleport you have about 64 seconds to pick them off."], style="turtle"),
    "p_minedrop": dict(race="protoss", vs="t", title="Widow Mine drop", tell="A Medivac heading for your mineral line.",
                       do=["Best: probes pre-split between mineral lines once drops are common.", "Otherwise box the probes and run, if you react in time.",
                           "If you react late, don't pull probes. Take the hit."], style="harass"),
    "p_therapy": dict(race="protoss", vs="z", title="Roach–Ravager–ling all-in (17 drones)", tell="Adept scout sees Roaches leaving, or few drones at their natural.",
                      do=["Shield Battery and a full wall with buildings (a Gateway if possible).", "Gateway units non-stop.", "Immortals before the Observer."], style="allin"),
    "p_proxyrax": dict(race="protoss", vs="t", title="Proxy Barracks", tell="One gas but no Command Center at 1:50. Advanced: no Orbital and 2 SCVs missing from the mineral line.",
                       do=["Small reaction: make a Shield Battery and play normally.", "Big reaction: scout for proxies with a probe or two, Immortal first, triple chrono on the Gateway."], style="cheese"),
    "p_nexusrush": dict(race="protoss", vs="p", title="Nexus first in PvP", tell="Their Nexus goes down before their Gateway units.",
                        do=["Chrono Zealots and Adepts, Shield Battery straight away.", "Don't forget your 3rd Pylon."], style="macro"),
    "p_cannonpvp": dict(race="protoss", vs="p", title="Cannon rush in PvP", tell="Pylons near your base.",
                        do=["Check whether they actually have a Forge. No Forge: ignore the pylons."], style="cheese"),
    "p_5rax": dict(race="protoss", vs="t", title="Big 2-base Terran push", tell="5 Barracks before a 3rd Command Center.",
                   do=["Stop probes at 2 bases (10 on the 3rd at most). Mass units, Charge and Gateways.",
                       "Use the Colossi to poke: force a siege, pull back, repeat. Track their army with Observers and engage when they're unsieged.",
                       "Charge is huge here: it closes distance and Zealots take little damage from tanks."], style="timing"),
    "p_shnydus": dict(race="protoss", vs="z", title="1-base Swarm Host Nydus", tell="A very early Nydus scream and Locusts in your base.",
                      do=["Send your army across the map to force them home. Run probes and go back to mining every time.",
                          "Rebuild production and Charge in the back of your base, and expand away from the Nydus; spread your infrastructure out.",
                          "Back off when Locusts come and return about 20 seconds later: they last 18 s and the cooldown is 43 s, so there's a 25-second window where they're useless."], style="cheese"),
    "p_pylonblock": dict(race="protoss", vs="any", title="Your expansion is blocked", tell="A pylon or unit on your natural spot.",
                         do=["Chrono a Zealot, build a 2nd Pylon, keep making probes while you clear the spot."], style=None),
    "p_6adept": dict(race="protoss", vs="p", title="6-Adept pressure", tell="Lots of Adepts and shades early.",
                     do=["Wall your base with a Gateway whenever they shade, then cancel it. Gateways are chunky; a Pylon is OK, a Battery is the worst wall.",
                         "Stalkers non-stop. Later, split 4–6 Stalkers to chase the Adepts away. It costs APM, but it costs them their macro too."], style="harass"),
    "p_2gaszealot": dict(race="protoss", vs="p", title="2-gas Chargelot all-in", tell="Charge early, many Gateways.",
                         do=["Wall or semi-wall to buy time; extra Shield Batteries; as many units as you can.",
                             "Chrono the Robos hard: one Colossus changes everything against Zealots.",
                             "**Patch:** keep Nexus energy ready for Energy Recharge on your batteries (it replaced Battery Overcharge).",
                             "Hold-position probes can body-block Zealots."], style="allin"),
    "p_mutas": dict(race="protoss", vs="z", title="Mutalisks", tell="A Spire behind their bases (check at 6:00 with the Observer).",
                    do=["2 Stargates into Phoenix, a Shield Battery in each base. Scouting the Spire at half done is enough time: double chrono gets about 4 Phoenix out, which beat 8 Mutalisks.",
                        "Then scout: still Mutalisks? 3rd Stargate, Fleet Beacon, air upgrades, mass Phoenix. Switched to ground? Stop Phoenix and play your normal game, using Phoenix to pick off units.",
                        "**Patch:** the Spire is cheaper and faster now, so check a bit earlier."], style=None),
    "p_proxyraxpvt": dict(race="protoss", vs="t", title="Proxy Barracks (Diamond response)", tell="As above.",
                          do=["Leave a probe patrolling their base on a 3-point path so it survives.", "Swap the order: Core at 20, Nexus at 20, 2nd Pylon at 21, 2nd gas at 22.",
                              "Chrono a Stalker or Adept straight away (a Zealot first is optional but supply blocks you)."], style="cheese"),
    "p_2gas1base": dict(race="protoss", vs="t", title="2-gas 1-base Terran", tell="Two gases, no natural.",
                        do=["Chrono the first 4 Gateway units (no more probe chronos after the first).", "Confirm with an Adept or hidden probe at 2:30: is the Command Center down, is the Factory on a Reactor?",
                            "Factory on a Reactor: Shield Battery at the natural. Cyclones: Immortals (delay the 2nd Gateway). Otherwise Observer first and the 2nd Gateway right away."], style="allin"),
    # Zerg
    "z_air": dict(race="zerg", vs="any", title="Battlecruisers or heavy air harass", tell="Starport or Stargate tech, air units in your base.",
                  do=["A Spore in each base plus spores between bases (about 5). Blindsided: build several next to the unit and walk Queens under it.",
                      "3–4 more Queens, all Queens on the defence key.", "Spire into Corruptors and 4 more gases, but only against multiple capital ships or mass air. A single Banshee or Void Ray needs only Queens and Spores.",
                      "About 4 Corruptors per Battlecruiser. Every Spore and Extractor costs a drone, so make more drones."], style="turtle"),
    "z_1base": dict(race="zerg", vs="any", title="1-base play", tell="No natural when you check at 3:30.",
                    do=["Switch to army production and build a Baneling Nest.", "A Spore in each base.", "Scout what's coming with an Overlord sacrifice and ling scouts."], style="allin"),
    "z_12pool": dict(race="zerg", vs="any", title="12 pool, proxy Barracks or proxy Gateways", tell="Their buildings aren't in their base, or their pool is already finished.",
                     do=["Stop drones at 19 and make an Overlord. Pull drones off gas.", "When the pool finishes: 2 Queens and as many Zerglings as you can.",
                         "2 Spines, probably in the main (move them down later). One more Overlord, lings non-stop.", "Don't inject: save Queen energy for Transfuse."], style="cheese"),
    "z_lib": dict(race="zerg", vs="t", title="Liberator harass", tell="A Liberator zone on your mineral line.",
                  do=["Pull drones away and build a Spore.", "Move the Queen out of the zone and attack.", "Spores in other bases; Queens behind minerals at the other bases to intercept.", "Drones back to mining, then a macro cycle."], style="harass"),
    "z_1baselingbane": dict(race="zerg", vs="z", title="1-base ling-bane (13 gas / 12 pool)", tell="Very early pool and gas, no natural.",
                            do=["2 Queens and non-stop lings as soon as you can; stop droning at 19 (skip that Overlord if you scouted it early).",
                                "2 Spines: one at the edge of creep (cancel it if they go for the main), one in the main.",
                                "If they hit the natural, pull 10 drones plus your lings, send the drones back, spread lings against banes, and block the ramp with Queens if you can."], style="allin"),
    "z_turtle": dict(race="zerg", vs="any", title="Turtle Battlecruisers, mech or Sky Toss", tell="Slow expansions, lots of static defence, a Planetary Fortress before the 4th, no Warpgate, straight to Fusion Core or Fleet Beacon.",
                     do=["Either be very aggressive, or very greedy: 6 bases and 90 drones, keep smashing ling-bane into their expansions so they never get a 3rd.",
                         "Tech to Ultralisks (they beat Archons, Colossi, mines and Hellbats). Corruptors as needed. With roughly triple their economy it gets easy if you spot it early."], style="turtle"),
    "z_zvpsg": dict(race="zerg", vs="p", title="Stargate in ZvP", tell="Oracle or Phoenix tech.",
                    do=["Spore in the main at 3:40, more about 4:30.", "Creep and defence Queens before the Baneling Nest and 2nd gas (delaying those a full inject cycle is fine).",
                        "Masters version: straight to 6 Queens, back on gas at 4:00, 2 Spores in the other bases when you start droning the 3rd, Baneling Nest + gas + Evolution Chamber at 8 drones on the 3rd.",
                        "Anti-air costs drones and minerals: delay gas and tech a little and keep droning hard."], style="harass"),
    "z_mech": dict(race="zerg", vs="t", title="Mech", tell="Factories, Thors, tanks, few Barracks.",
                   do=["Roach Warren; enough Corruptors for Battlecruisers (4 each; with only 1–2 you can maybe skip them, but have the Spire ready).",
                       "Go to a 4-base economy around 80 drones. Keep attacking with Roach–Ravager–ling–bane to deny their 4th, from several sides.",
                       "If they mega-turtle, add 10–16 Swarm Hosts and grind them down: land Locusts on tanks, away from Hellbats."], style="turtle"),
    "z_no3rdp": dict(race="zerg", vs="p", title="Protoss without a 3rd by 6:00", tell="Two bases at 6:00.",
                     do=["Roach Warren, add Roaches and Ravagers (good against Archons and Colossi). Ling-bane still handles Immortals and Zealots.",
                         "If they take a late 3rd anyway, play Ravager–ling–bane like Hydra–ling–bane.", "Against pure Stalkers you only need ling-bane.",
                         "If the setup just doesn't add up, overseer-scout immediately."], style="timing"),
    "z_zvzlings": dict(race="zerg", vs="z", title="Mass upgraded Zerglings in ZvZ", tell="Lots of lings and melee upgrades.",
                       do=["Pick a side, don't sit in the middle.", "Aggressive: add a Baneling Nest and 10 Banelings, more to bust Spines.",
                           "Defensive: Roaches in your choke on their own key, drone the 3rd while upgrading carapace, then Roach–Hydra or Hive with Lurkers and Vipers."], style="allin"),
    "z_zvzmuta": dict(race="zerg", vs="z", title="Mutalisks in ZvZ", tell="Missing units and drones, 4 gases, no late 3rd: secret Mutalisks.",
                      do=["Kill them, or turtle: drone hard and start 5–6 Spores as the Mutalisks pop (about 1:20 after the Spire starts).",
                          "3 extra Queens on the defence key (6–9 against mass Mutalisk), creep between bases, Roaches against ground attacks.",
                          "Infestation Pit and Hydralisk Den, straight to Lurker–Viper; a few Infestors against mass Mutalisk.",
                          "Hide an Overseer in a corner and send Changelings in to check the follow-up.",
                          "**Patch:** the Spire is cheaper and faster, so the Mutalisks come a bit sooner than in 2023."], style=None),
    "z_minemarine": dict(race="zerg", vs="t", title="Widow Mine–Marine pushes", tell="Marines walking forward with mines.",
                         do=["Spread units forward so mine shots land in their army instead of your clump.",
                             "Better: send 70% of your army to backstab and roll 5–10 Banelings at a time from your rally to stop the push."], style="timing"),
    "z_hellbat": dict(race="zerg", vs="t", title="Hellbat timing", tell="Hellbats with Medivacs early.",
                      do=["Engage as soon as your Queens are together, as far forward as possible, so there's room to back up.",
                          "Spread Queens in an arc; pull back only the weak ones individually. Hellbats can't kill a spread arc of Queens.",
                          "Send lings to backstab their natural, or into the rear of their force. If the Hellbats split up, a-move lings onto lone Hellbats.",
                          "If you can morph Banelings, pulling back and waiting for them is fine."], style="timing"),
    "z_reaper": dict(race="zerg", vs="t", title="2- or 3-Barracks Reaper", tell="A 4th Reaper around 3:00 means 3-Barracks.",
                     do=["Delay the 3rd Hatchery, get 8 lings, straight to Overlord and 4 Queens, keep droning 2 bases, squeeze the 3rd in later.",
                         "Queens together on the defence key at the front; intercept Reapers jumping in; connect bases with creep.",
                         "Against 3-Barracks: once ling speed is nearly done, mass lings and surround them. Then macro."], style="harass"),
    "z_gasfirst": dict(race="zerg", vs="t", title="Gas-first Terran", tell="The Reaper arrives a few seconds late; easier tell: a Factory at 1:55 instead of 2:10.",
                       do=["All Queens together at the front; focus Hellions, not Reapers. Stay on creep and don't spread creep too aggressively.",
                           "Queens before saturating the natural, plus a handful of lings to stop run-bys.",
                           "Can't protect the 3rd yet? Let the natural oversaturate for 20–30 seconds, then transfer."], style="harass"),
    "z_dts": dict(race="zerg", vs="p", title="Twilight or Robo tech in ZvP", tell="Twilight Council or Robo, no Stargate.",
                  do=["Baneling Nest + 2nd gas at 4:00, Spores for Dark Templar plus an Evolution Chamber at 4:40 (one at the natural if greedy, one in each base if safe).",
                      "Better (Masters 2+): one Spore at the natural at 4:20, move it where needed once you confirm DTs while building 2 more."], style="cheese"),
    "z_blocked": dict(race="zerg", vs="p", title="Natural blocked by a Protoss", tell="A pylon or probe on your natural.",
                      do=["6 lings: 4 at the 3rd, 2 in the main. Re-rally drones when the Adept arrives.",
                          "See the Gateway chrono twice? Make up to 12 lings before they arrive; otherwise add them as needed and run drones.",
                          "Sick of it? Go 14 or 15 Hatch every game."], style="harass"),
    "z_basetrade": dict(race="zerg", vs="any", title="Base trade checklist", tell="Armies have passed each other.",
                        do=["Split your army into all of their bases.", "Pull or hide your workers (escaping beats hiding in the main).",
                            "Pull all Overlords to a back corner.", "Rebuild a key tech building at your safest edge base; send drones to start a base on the other side of the map.",
                            "Hunt down their workers: if none escape, you win without fighting their army. Bonus: focus the Nexus before a Recall; get up a Terran ramp before the tanks siege."], style=None),
}

# ----------------------------------------------------------------------------------------------
# How to climb out of each league (all races)
# ----------------------------------------------------------------------------------------------
CLIMB = [
    dict(league="bronze", to="silver", title="Bronze to Silver", why=(
        "You lose mostly to yourself: workers stop, supply blocks, money piles up, and attacks happen at random."), fix=[
        "Pick one build from the Builds tab and play only that build, in the same order, every game.",
        "Never stop making workers. Never get supply blocked.",
        "Run the macro cycle on a timer, even when nothing is happening.",
        "Attack at the build's set timing. If it fails, rebuild and go again.",
    ], practice=["cheese", "allin"]),
    dict(league="silver", to="gold", title="Silver to Gold", why=(
        "Your build works but you don't measure it, and fights fall apart because the army moves as one clump."), fix=[
        "Benchmark every game: worker target time, attack time, what the attack had. Beat your last number.",
        "Watch every loss at 4x from a corner: worker production, floating money, supply blocks.",
        "Set up control groups and camera keys properly, and re-make the army group a few times early on.",
        "Scout the natural at 3:30 every game. No natural means 1-base play: react.",
    ], practice=["allin", "timing"]),
    dict(league="gold", to="platinum", title="Gold to Platinum", why=(
        "You're organised but slow. A Gold player who adds speed to good habits climbs quickly."), fix=[
        "Urgency: bounce between army and home faster, batch actions into one motion, move your hand before you need the key.",
        "Basic micro: stutter step forwards with more units, backwards when outnumbered with range.",
        "Batch buildings; spend floating money in one go.",
        "More scouting with your cheap scout units (Observers, ling scouts, the Viking or Reaper).",
    ], practice=["harass", "timing"]),
    dict(league="platinum", to="diamond", title="Platinum to Diamond", why=(
        "Plat is where opponents start doing weird stuff: drops, run-bys, proxies, pylon blocks. You lose by panicking and throwing away your build."), fix=[
        "Build small set responses for each annoying thing instead of changing your whole build. The Answers tab is a starting list.",
        "Split attention: harass with one unit while your build keeps running.",
        "Take a 3rd base on time and use second and third army groups.",
        "Read every game as greed or aggression from what you scout.",
    ], practice=["harass", "cheese", "macro"]),
    dict(league="diamond", to="masters", title="Diamond to Masters", why=(
        "Your mechanics are fine. You lose games you could read better: you see the tells late, or you freeze in situations you haven't planned for."), fix=[
        "Scout with purpose every game, and scout harder whenever what you see doesn't add up.",
        "Have a written plan per matchup: opener, standard army, attack timings.",
        "In replays, find the exact moments you froze or panicked and write a set play for each.",
        "Hit several places at once; drops and run-bys while the main army holds position.",
    ], practice=["macro", "turtle", "timing"]),
    dict(league="masters", to="grandmaster", title="Masters to Grandmaster", why=(
        "Everyone is good at everything; small edges decide games. Opponents know standard builds and punish predictability."), fix=[
        "Refine one solid style per matchup until it's automatic, then add a variation or two so you can't be hard-countered.",
        "Keep constant pressure that costs you little attention, and never let the opponent play a free game.",
        "Deny scouting, fake builds, and play a lot of games against the best opponents you can find.",
    ], practice=["standard", "macro", "allin"]),
]

PRACTICE = {
    "cheese": "Cheesers: proxies, 12 pools, cannon rushes",
    "allin": "All-ins: one or two bases, hitting hard early",
    "timing": "Timing attacks: early, sharp pushes",
    "harass": "Harassers: drops and small squads at your workers",
    "macro": "Greedy macro players: punish them or get outscaled",
    "turtle": "Turtles: static defence and a late move-out",
    "standard": "Standard players at your level",
}


def all_content():
    return dict(patch=dict(name=PATCH_NAME, note=PATCH_NOTE, changes=PATCH_CHANGES), credit=CREDIT, basics=COMMON_BASICS,
                races=RACES, builds=BUILDS, answers=ANSWERS, climb=CLIMB, practice=PRACTICE)
