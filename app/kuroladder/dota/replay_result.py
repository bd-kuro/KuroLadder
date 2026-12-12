"""Reading a Dota 2 replay (.dem) with gem-dota (MIT, pure Python). Local Host lobbies save one automatically
to game/dota/replays as auto-<date>-<time>-start-<name>.dem, and it grows while the game runs."""

import glob
import os


def newest_replay(replay_dir, after_ts=0.0):
    files = [f for f in glob.glob(os.path.join(replay_dir, "*.dem")) if os.path.getmtime(f) >= after_ts]
    return max(files, key=os.path.getmtime) if files else None


def lh_at(p, minute):
    v = getattr(p, "lh_t_min", None) or []
    return v[minute] if len(v) > minute else None


def read(path):
    """dict(finished, radiant_win, duration_s, players[...]) or dict(error=...). Works on an unfinished replay too."""
    try:
        import gem
    except ImportError:
        return dict(error="replay reader (gem-dota) is not installed")
    try:
        m = gem.parse(path)
    except Exception as e:
        return dict(error="replay could not be read: %s" % e)
    players = []
    for p in m.players or []:
        players.append(dict(hero=p.hero_name, team="radiant" if p.team == 2 else "dire" if p.team == 3 else str(p.team),
                            k=p.kills, d=p.deaths, a=p.assists, lh=p.last_hits, dn=p.denies, lvl=p.level,
                            nw=p.net_worth, gpm=p.gold_per_min, xpm=p.xp_per_min, hero_damage=p.hero_damage,
                            tower_damage=getattr(p, "tower_damage", None), lh10=lh_at(p, 10),
                            wards=(getattr(p, "obs_placed", 0) or 0) + (getattr(p, "sen_placed", 0) or 0),
                            name=p.player_name or "", steam_id=getattr(p, "steam_id", None)))
    finished = m.radiant_win is not None
    return dict(finished=finished, radiant_win=m.radiant_win, duration_s=m.duration_seconds, players=players,
                truncated=bool(getattr(m, "truncated_at_tick", None)), game_mode=m.game_mode)
