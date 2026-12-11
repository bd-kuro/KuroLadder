"""Reads a .SC2Replay and returns both players' numbers for the score screen:
per-10-second stats, APM, supply blocks and a build order. Best effort: returns None on any failure."""

import collections

SKIP_BUILD = {"Larva", "Egg", "MULE", "Broodling", "BroodlingEscort", "CreepTumor", "CreepTumorQueen", "CreepTumorBurrowed",
              "AutoTurret", "Locust", "LocustMP", "LocustMPFlying", "Interceptor", "AdeptPhaseShift", "KD8Charge",
              "ForceField", "Changeling", "ChangelingMarine", "ChangelingZealot", "ChangelingZergling", "InvisibleTargetDummy",
              "SupplyDepotLowered", "BanelingCocoon", "RavagerCocoon", "OverlordCocoon", "TransportOverlordCocoon",
              "BeaconArmy", "BeaconDefend", "BeaconAttack", "BeaconHarass", "BeaconIdle", "BeaconAuto", "BeaconDetect",
              "BeaconScout", "BeaconClaim", "BeaconExpand", "BeaconRally", "BeaconCustom1", "BeaconCustom2",
              "BeaconCustom3", "BeaconCustom4", "ParasiticBombDummy", "PurificationNovaTargetted", "DisruptorPhased"}
STRUCTS = {"CommandCenter", "SupplyDepot", "Refinery", "Barracks", "EngineeringBay", "MissileTurret", "Bunker", "Factory",
           "Starport", "Armory", "FusionCore", "GhostAcademy", "SensorTower", "BarracksTechLab", "BarracksReactor",
           "FactoryTechLab", "FactoryReactor", "StarportTechLab", "StarportReactor", "OrbitalCommand", "PlanetaryFortress",
           "Hatchery", "Extractor", "SpawningPool", "EvolutionChamber", "RoachWarren", "BanelingNest", "SpineCrawler",
           "SporeCrawler", "HydraliskDen", "Lair", "Hive", "InfestationPit", "Spire", "GreaterSpire", "NydusNetwork",
           "UltraliskCavern", "LurkerDenMP", "Nexus", "Pylon", "Assimilator", "Gateway", "WarpGate", "Forge",
           "CyberneticsCore", "PhotonCannon", "ShieldBattery", "RoboticsFacility", "Stargate", "TwilightCouncil",
           "RoboticsBay", "FleetBeacon", "TemplarArchive", "DarkShrine", "RefineryRich", "ExtractorRich", "AssimilatorRich"}
ACTION_EVENTS = {"NNet.Game.SCmdEvent", "NNet.Game.SSelectionDeltaEvent", "NNet.Game.SControlGroupUpdateEvent",
                 "NNet.Game.SCmdUpdateTargetPointEvent", "NNet.Game.SCmdUpdateTargetUnitEvent",
                 "NNet.Game.STriggerMouseClickedEvent", "NNet.Game.SSelectionSyncCheckEvent"}
APM_EVENTS = {"NNet.Game.SCmdEvent", "NNet.Game.SSelectionDeltaEvent", "NNet.Game.SControlGroupUpdateEvent"}


def _dec(v):
    return v.decode("utf-8", "replace") if isinstance(v, (bytes, bytearray)) else v


def parse(path):
    try:
        return _parse(path)
    except Exception as e:      # replay from a game build this reader doesn't know, damaged file, ...
        return dict(error=repr(e))


def _ensure_imp():
    """s2protocol still imports the old 'imp' module, which Python 3.12 removed. Give it the two
    functions it needs."""
    import sys
    try:
        import imp  # noqa: F401
        return
    except ImportError:
        pass
    import importlib.util
    import os
    import types
    shim = types.ModuleType("imp")

    def find_module(name, path=None):
        for base in path or sys.path:
            f = os.path.join(base, name + ".py")
            if os.path.isfile(f):
                return None, f, None
        raise ImportError(name)

    def load_module(name, fp, pathname, description):
        spec = importlib.util.spec_from_file_location(name, pathname)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod

    shim.find_module, shim.load_module = find_module, load_module
    sys.modules["imp"] = shim


def peek(path):
    """Fast look at a replay: who played, who won, how long. No event decoding. None on failure."""
    try:
        _ensure_imp()
        import mpyq
        from s2protocol import versions
        arch = mpyq.MPQArchive(path)
        header = versions.latest().decode_replay_header(arch.header["user_data_header"]["content"])
        try:
            proto = versions.build(header["m_version"]["m_baseBuild"])
        except Exception:
            proto = versions.latest()
        details = proto.decode_replay_details(arch.read_file("replay.details"))
        def toon(p):
            # the same handle StarCraft II uses for your account folder, e.g. 1-S2-1-1234567
            t = p.get("m_toon") or {}
            try:
                return f"{t['m_region']}-{_dec(t.get('m_programId', b'S2')).strip(chr(0)) or 'S2'}-{t['m_realm']}-{t['m_id']}"
            except Exception:
                return ""
        players = [dict(name=_dec(p["m_name"]).split(">")[-1], race=_dec(p["m_race"]),
                        result={1: "win", 2: "loss"}.get(p["m_result"], "unknown"),
                        human=p.get("m_control") == 2, observer=bool(p.get("m_observe")), toon=toon(p))
                   for p in details["m_playerList"]]
        seed = None
        try:
            # the game's random seed: identical in both players' copies of the replay, different every game
            init = proto.decode_replay_initdata(arch.read_file("replay.initData"))
            seed = int(init["m_syncLobbyState"]["m_gameDescription"]["m_randomValue"])
        except Exception:
            seed = None
        return dict(players=[p for p in players if not p["observer"]], duration=round(header["m_elapsedGameLoops"] / 22.4),
                    map=_dec(details.get("m_title", b"")), time_utc=details.get("m_timeUTC"), seed=seed)
    except Exception:
        return None


def _fix_build_supply(pl):
    """Each build step first got the supply of the last stats sample before it, which trails by a few
    seconds. Read it between the samples on either side instead, so it matches the in-game counter."""
    smp = pl["samples"]
    if len(smp) < 2:
        return
    j = 0
    for x in pl["build"]:
        t = x[0]
        while j + 1 < len(smp) and smp[j + 1]["t"] <= t:
            j += 1
        a = smp[j]
        b = smp[j + 1] if j + 1 < len(smp) else None
        if b is None or a["t"] > t or b["t"] - a["t"] > 20:
            continue
        f = (t - a["t"]) / max(1e-6, b["t"] - a["t"])
        x[2] = int(round(a["sup"] + (b["sup"] - a["sup"]) * f))


def _parse(path):
    _ensure_imp()
    import mpyq
    from s2protocol import versions
    arch = mpyq.MPQArchive(path)
    header = versions.latest().decode_replay_header(arch.header["user_data_header"]["content"])
    try:
        proto = versions.build(header["m_version"]["m_baseBuild"])
    except Exception:
        proto = versions.latest()
    details = proto.decode_replay_details(arch.read_file("replay.details"))
    players = {}
    for i, p in enumerate(details["m_playerList"]):
        pid = i + 1
        players[pid] = dict(pid=pid, name=_dec(p["m_name"]).split(">")[-1], race=_dec(p["m_race"]),
                            result={1: "win", 2: "loss"}.get(p["m_result"], "unknown"),
                            samples=[], build=[], actions=0, blocked=0.0, blocks=[], _last=None, _bstart=None,
                            _types=set(), ups=[])
    duration = header["m_elapsedGameLoops"] / 22.4
    tags = {}
    for e in proto.decode_replay_tracker_events(arch.read_file("replay.tracker.events")):
        n, t = e["_event"], e["_gameloop"] / 22.4
        if n in ("NNet.Replay.Tracker.SUnitInitEvent", "NNet.Replay.Tracker.SUnitBornEvent"):
            pid = e["m_controlPlayerId"]
            nm = _dec(e["m_unitTypeName"])
            tags[(e["m_unitTagIndex"], e["m_unitTagRecycle"])] = (pid, nm)
            pl = players.get(pid)
            if pl is None or t < 1 or nm in SKIP_BUILD or len(pl["build"]) >= 70:
                continue
            is_struct = nm in STRUCTS
            if is_struct or nm not in pl["_types"]:
                sup = pl["samples"][-1]["sup"] if pl["samples"] else 12
                pl["build"].append([round(t), nm, sup, "s" if is_struct else "u"])
            pl["_types"].add(nm)
        elif n == "NNet.Replay.Tracker.SUnitTypeChangeEvent":
            k = (e["m_unitTagIndex"], e["m_unitTagRecycle"])
            if k in tags:
                pid, _old = tags[k]
                nm = _dec(e["m_unitTypeName"])
                tags[k] = (pid, nm)
                pl = players.get(pid)
                if pl and nm in ("OrbitalCommand", "PlanetaryFortress", "Lair", "Hive", "WarpGate", "GreaterSpire") \
                        and (nm != "WarpGate" or "WarpGate" not in pl["_types"]) and len(pl["build"]) < 70:
                    sup = pl["samples"][-1]["sup"] if pl["samples"] else 12
                    pl["build"].append([round(t), nm, sup, "s"])
                    pl["_types"].add(nm)
        elif n == "NNet.Replay.Tracker.SUpgradeEvent":
            pl = players.get(e["m_playerId"])
            nm = _dec(e["m_upgradeTypeName"])
            if pl and t > 1 and "Spray" not in nm and "Reward" not in nm and len(pl["build"]) < 70:
                sup = pl["samples"][-1]["sup"] if pl["samples"] else 12
                pl["build"].append([round(t), nm, sup, "r"])
        elif n == "NNet.Replay.Tracker.SPlayerStatsEvent":
            pl = players.get(e["m_playerId"])
            if pl is None:
                continue
            s = e["m_stats"]
            used, cap = s["m_scoreValueFoodUsed"] / 4096, s["m_scoreValueFoodMade"] / 4096
            if pl["_last"] is not None and used >= cap and cap < 200 and t > 30:
                pl["blocked"] += t - pl["_last"]
                if pl["_bstart"] is None:
                    pl["_bstart"] = pl["_last"]
            elif pl["_bstart"] is not None:
                if t - pl["_bstart"] >= 9:
                    pl["blocks"].append([round(pl["_bstart"]), round(pl["_last"] - pl["_bstart"])])
                pl["_bstart"] = None
            pl["_last"] = t
            lost = s["m_scoreValueMineralsLostArmy"] + s["m_scoreValueVespeneLostArmy"]
            army = s["m_scoreValueMineralsUsedCurrentArmy"] + s["m_scoreValueVespeneUsedCurrentArmy"]
            lost_all = lost + s["m_scoreValueMineralsLostEconomy"] + s["m_scoreValueVespeneLostEconomy"] \
                + s["m_scoreValueMineralsLostTechnology"] + s["m_scoreValueVespeneLostTechnology"]
            killed = s["m_scoreValueMineralsKilledArmy"] + s["m_scoreValueVespeneKilledArmy"]
            killed_all = killed + s["m_scoreValueMineralsKilledEconomy"] + s["m_scoreValueVespeneKilledEconomy"] \
                + s["m_scoreValueMineralsKilledTechnology"] + s["m_scoreValueVespeneKilledTechnology"]
            pl["samples"].append(dict(
                t=round(t), sup=int(used), cap=int(cap), wrk=int(s["m_scoreValueWorkersActiveCount"]),
                min=int(s["m_scoreValueMineralsCurrent"]), gas=int(s["m_scoreValueVespeneCurrent"]),
                inc_m=int(s["m_scoreValueMineralsCollectionRate"]), inc_g=int(s["m_scoreValueVespeneCollectionRate"]),
                army=int(army), built=int(army + lost), lost=int(lost), killed=int(killed),
                lost_all=int(lost_all), killed_all=int(killed_all)))
    # APM from the game events (user ids are 0-based slots; map them to players in order)
    try:
        counts = collections.Counter()
        bins = collections.defaultdict(collections.Counter)
        for e in proto.decode_replay_game_events(arch.read_file("replay.game.events")):
            if e["_event"] in APM_EVENTS:
                uid = e["_userid"]["m_userId"]
                counts[uid] += 1
                bins[uid][int(e["_gameloop"] / 22.4 // 60)] += 1
        uids = sorted(counts)
        pids = sorted(players)
        # in a 2-player game the user ids are in the same order as the players
        for uid, pid in zip(uids if len(uids) == len(pids) else range(len(pids)), pids):
            players[pid]["actions"] = counts.get(uid, 0)
            players[pid]["apm_by_min"] = [bins[uid].get(m, 0) for m in range(int(duration // 60) + 1)]
    except Exception:
        pass
    minutes = max(duration / 60.0, 0.5)
    out = []
    for pid in sorted(players):
        pl = players[pid]
        _fix_build_supply(pl)
        if pl["_bstart"] is not None and pl["_last"] is not None and pl["_last"] - pl["_bstart"] >= 9:
            pl["blocks"].append([round(pl["_bstart"]), round(pl["_last"] - pl["_bstart"])])
        unsp = [s["min"] + s["gas"] for s in pl["samples"] if s["t"] > 60]
        out.append(dict(pid=pid, name=pl["name"], race=pl["race"], result=pl["result"], samples=pl["samples"],
                        build=pl["build"], actions=pl["actions"], apm=round(pl["actions"] / minutes) if pl["actions"] else None,
                        apm_by_min=pl.get("apm_by_min", []), supply_block_s=round(pl["blocked"]), supply_blocks=pl["blocks"][:40],
                        avg_unspent=round(sum(unsp) / len(unsp)) if unsp else 0))
    return dict(duration=round(duration), players=out, map=_dec(details.get("m_title", b"")),
                build=header["m_version"]["m_baseBuild"])
