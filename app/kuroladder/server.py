"""Local web server behind the app window. Only listens on this PC (127.0.0.1)."""

import json
import mimetypes
import os
import socket
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import discord as discord_mod
from . import update as update_mod
from . import learn as learn_mod
from . import winutil
from .core import LEAGUE_NAMES, MAP_NAMES, REGION_NAMES, MAPS, VERSION, app_root, data_dir
from .game import Ladder
from .online import OnlineLadder, online_wanted, set_online_wanted
from .roster import STYLE_NAMES

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
LADDER = None
PRESENCE = None
LAST_PING = time.time()
STARTED = time.time()
BRAND = "not tried"
DOTA = None


def dota():
    """The Dota 2 ladder, made on first use (its own save file, dota.db)."""
    global DOTA
    if DOTA is None:
        from .dota.ladder import DotaLadder
        DOTA = DotaLadder()
    return DOTA


SC2_SOCIAL = {}


def sc2_social():
    """Chat and bot friends for the StarCraft II ladder that is open right now (private and shared keep separate files)."""
    L = LADDER
    if id(L) not in SC2_SOCIAL:
        from .social_sc2 import Sc2Social
        SC2_SOCIAL.clear()
        s = Sc2Social(L, bool(getattr(L, "online", False)))
        L.on_ranked_result = s.result
        SC2_SOCIAL[id(L)] = s
    return SC2_SOCIAL[id(L)]


def log(*a):
    try:
        os.makedirs(os.path.join(data_dir(), "logs"), exist_ok=True)
        with open(os.path.join(data_dir(), "logs", "app.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except Exception:
        pass


def update_presence():
    """Discord status from what the app is doing right now."""
    if PRESENCE is None:
        return
    try:
        L = LADDER
        if not L.settings().get("discord", True):
            if PRESENCE.last is not None:
                PRESENCE.clear()
            return
        D = DOTA
        if D and D.current and D.current["phase"] in ("launching", "playing"):
            dp = D.profile_view()
            mine = [b for b in D.current["team"]]
            PRESENCE.set("Dota 2 · " + (dp.get("medal_name") or "Uncalibrated"), "With " + ", ".join(b["name"] for b in mine[:2]) + " and co.",
                         None, None, start=D.current.get("launched"))
            return
        pv = L.player_view()
        rank = pv.get("league_name") if pv.get("ranked") else (f"Placements {pv['placements_total'] - pv['placements_left']}/{pv['placements_total']}" if pv.get("onboarded") else "")
        small = discord_mod.SMALL_KEYS.get(pv.get("league")) if pv.get("ranked") else None
        small_text = f"{rank} · {pv['mmr']} MMR" if pv.get("ranked") else rank
        c = L.current
        if c and c["phase"] in ("launching", "playing"):
            mode = {"ranked": "Ranked", "unranked": "Unranked", "event": (c.get("series") or {}).get("event", "Tournament")}[c["mode"]]
            PRESENCE.set(f"{mode} · {rank}" if rank else mode,
                         f"vs {c['card']['name']} ({c['bot_race'].capitalize()}) · {MAP_NAMES.get(c['map'], c['map'])}",
                         small, small_text, start=c.get("launched"))
        elif c and c["phase"] in ("review", "done") and c.get("result_id") and time.time() - c.get("launched", 0) < 7200 and not c.get("presence_done"):
            m = L.match(c["result_id"])
            word = {"win": "Won", "loss": "Lost"}.get(m["outcome"], "Played") if m else "Played"
            PRESENCE.set(f"{word} vs {c['card']['name']}", rank or "KuroLadder", small, small_text)
            if c.get("presence_t") is None:
                c["presence_t"] = time.time()
            elif time.time() - c["presence_t"] > 75:
                c["presence_done"] = True
        else:
            PRESENCE.set(f"In menus · {rank}" if rank else "In menus", "Looking at the ladder", small, small_text)
    except Exception:
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "KuroLadder/" + VERSION

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local_only(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        global LAST_PING
        if not self.local_only():
            return self.send_json(dict(error="local only"), 403)
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = u.path
        if path.startswith("/api/"):
            LAST_PING = time.time()
            try:
                return self.send_json(self.api_get(path[5:], q))
            except ValueError as e:
                return self.send_json(dict(error=str(e)), 400)
            except Exception as e:
                log("GET", path, traceback.format_exc())
                return self.send_json(dict(error=f"Something went wrong: {e}"), 500)
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB, rel))
        if not full.startswith(WEB) or not os.path.isfile(full):
            full = os.path.join(WEB, "index.html")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".js"):
            ctype = "text/javascript"
        with open(full, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global LAST_PING
        if not self.local_only():
            return self.send_json(dict(error="local only"), 403)
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
            return self.send_json(dict(error="local only"), 403)
        LAST_PING = time.time()
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
        except Exception:
            body = {}
        path = urllib.parse.urlparse(self.path).path
        try:
            out = self.api_post(path[5:] if path.startswith("/api/") else path, body)
            update_presence()
            return self.send_json(out)
        except ValueError as e:
            return self.send_json(dict(error=str(e)), 400)
        except Exception as e:
            log("POST", path, traceback.format_exc())
            return self.send_json(dict(error=f"Something went wrong: {e}"), 500)

    # ------------------------------------------------------------------ routes
    def api_get(self, name, q):
        L = LADDER
        if name == "ping":
            return dict(ok=True, version=VERSION, brand=BRAND)
        if name == "state":
            L.tick()
            return L.state()
        if name == "current":
            with L.lock:
                L.poll()
                return dict(current=L.current_view())
        if name == "ladder":
            L.tick()
            return L.ladder_view(league=q.get("league", ""), q=q.get("q", ""), page=int(q.get("page", 0)),
                                 around=q.get("around") == "1", region=q.get("region", ""))
        if name == "profile":
            out = L.profile_view(int(q.get("id", 0)), page=int(q.get("page", 0)))
            if not out:
                raise ValueError("Player not found.")
            if out.get("is_player"):
                out["rivals"] = L.living.rivals()
            else:
                out.update(L.world_view(out.get("id")))
            return out
        if name == "inbox":
            with L.lock:
                out = L.living.inbox()
                L.living.mark_read()
            return out
        if name == "news":
            return dict(items=L.living.news(int(q.get("limit", 40))))
        if name == "matches":
            return L.matches(limit=int(q.get("limit", 30)), offset=int(q.get("offset", 0)), kind=q.get("kind", ""))
        if name == "match":
            out = L.match(int(q.get("id", 0)))
            if not out:
                raise ValueError("Match not found.")
            return out
        if name == "stats":
            return L.stats()
        if name == "learn":
            return learn_mod.CONTENT
        if name == "learn_me":
            return L.learn_view()
        if name == "build_check":
            m = L.match(int(q.get("id", 0)))
            if not m:
                raise ValueError("Match not found.")
            out = L.learn_check(m["score"], q.get("build", ""))
            if not out:
                raise ValueError("Unknown build.")
            return out
        if name == "events":
            return L.events_view()
        if name == "event":
            out = L.event_view(int(q.get("id", 0)))
            if not out:
                raise ValueError("Tournament not found.")
            return out
        if name == "update":
            return update_mod.status()
        if name == "friends":
            return L.friends_view()
        if name == "net_friends":
            return L.net_friends_view() if L.online else dict(off=True)
        if name == "catalog":
            return L.catalog() if L.online else dict(achievements=[])
        if name == "maps":
            return dict(maps=L.maps_view())
        if name == "browsers":
            return dict(installed=[n for n, _ in winutil.browser_paths("auto")])
        if name == "dota":
            D = dota()
            with D.lock:
                D.poll()
                return D.view()
        if name == "dota_match":
            out = dota().match(int(q.get("id", 0)))
            if not out:
                raise ValueError("Match not found.")
            return out
        if name == "dota_matches":
            return dict(matches=dota().matches(int(q.get("limit", 50))))
        if name == "dota_ladder":
            return dota().ladder_view(int(q.get("page", 0) or 0), medal=q.get("medal") or None, q=q.get("q") or None, region=q.get("region") or None)
        if name == "dota_bot":
            out = dota().bot_view(int(q.get("id", 0)))
            if not out:
                raise ValueError("Player not found.")
            return out
        if name == "dota_stats":
            return dota().stats_view()
        if name == "dota_social":
            return dota().social_view(q.get("channel") or None, int(q.get("after", 0) or 0))
        if name == "dota_cup":
            return dota().cups.view()
        if name == "dota_teams":
            out = dota().teams.view(int(q["id"]) if q.get("id") else None)
            if out is None:
                raise ValueError("Team not found.")
            return out
        if name == "dota_learn":
            return dota().learn_view()
        if name == "sc2_orgs":
            from .orgs import Orgs
            return Orgs(L).view()
        if name == "sc2_social":
            if q.get("bot"):
                return sc2_social().bot_state(int(q["bot"]))
            return sc2_social().view(q.get("channel") or None, int(q.get("after", 0) or 0))
        if name == "meta":
            return dict(regions=REGION_NAMES, leagues=LEAGUE_NAMES, maps=[dict(key=m, name=MAP_NAMES[m]) for m in MAPS], styles=STYLE_NAMES,
                        version=VERSION)
        raise ValueError("Unknown request.")

    def api_post(self, name, b):
        L = LADDER
        if name == "onboard":
            L.onboard(b.get("name"), b.get("league"), b.get("race"), b.get("region"))
            return L.state()
        if name == "me":
            L.update_profile(b.get("name"), b.get("race"), b.get("region"))
            return L.state()
        if name == "learn_pick":
            return L.learn_pick(b.get("matchup"), b.get("build"))
        if name == "settings":
            L.save_settings(b)
            return L.state()
        if name == "queue":
            if DOTA and DOTA.current and DOTA.current["phase"] in ("launching", "playing"):
                raise ValueError("Finish your Dota 2 game first.")
            return dict(current=L.find_match(b.get("mode", "ranked"), b.get("race"), b.get("opts") or {}))
        if name == "launch":
            return dict(current=L.launch())
        if name == "cancel":
            return dict(current=L.cancel())
        if name == "dismiss":
            return dict(current=L.dismiss())
        if name == "close_sc2":
            return dict(current=L.close_sc2())
        if name == "show_replay":
            return dict(ok=L.show_replay(int(b.get("id", 0))))
        if name == "open_folder":
            which = {"replays": os.path.join(data_dir(), "replays"), "logs": os.path.join(data_dir(), "logs"),
                     "data": data_dir()}.get(b.get("which"), data_dir())
            os.makedirs(which, exist_ok=True)
            return dict(ok=winutil.open_folder(which))
        if name == "update_check":
            return update_mod.check(force=True)
        if name == "update_apply":
            c = L.current
            if c and c["phase"] in ("found", "launching", "playing"):
                raise ValueError("Finish your game first.")
            with L.lock:
                L.sim.save()
            return update_mod.apply()
        if name == "mode":
            return switch_ladder(bool(b.get("online"))).state()
        if name == "net_friend":
            if not L.online:
                raise ValueError("Turn on the shared ladder first.")
            L.net_friend(b.get("code"), bool(b.get("remove")))
            return L.net_friends_view()
        if name == "friend_add":
            return L.add_friend(b.get("name"), b.get("league", "unsure"))
        if name == "friend_remove":
            return L.remove_friend(int(b.get("id", 0)))
        if name == "friend_mmr":
            return L.set_friend_mmr(int(b.get("id", 0)), b.get("mmr"))
        if name == "friend_scan":
            return L.scan_friend_replays(force=True)
        if name == "shortcut":
            return dict(path=winutil.create_shortcut(app_root(), b.get("where", "desktop")))
        if name == "webhook_test":
            from .game import post_webhook
            url = L.settings().get("discord_webhook", "")
            if not url:
                raise ValueError("Paste a webhook link and save it first.")
            post_webhook(url, f"KuroLadder is linked to this channel. **{L.player()['name']}**'s ranked results will show up here.")
            return dict(ok=True)
        if name == "title":
            if not L.online:
                raise ValueError("Titles are part of the shared ladder.")
            return dict(player=L.set_title(b.get("id")))
        if name == "avatar":
            if not L.online:
                raise ValueError("Profile pictures are part of the shared ladder.")
            return dict(player=L.set_avatar(b.get("mime"), b.get("data"), bool(b.get("clear"))))
        if name == "recap_done":
            with L.lock:
                L.living.recap_done()
            return dict(ok=True)
        if name == "event_start":
            return dict(event=L.start_event(b.get("kind")))
        if name == "event_leave":
            return dict(event=L.leave_event())
        if name == "dota_onboard":
            return dota().onboard(b.get("name") or L.player().get("name"), b.get("start"))
        if name == "dota_teams":
            T = dota().teams
            what = b.get("what")
            if what == "join":
                return T.join(int(b.get("id")))
            if what == "decline":
                return T.decline(int(b.get("id")))
            if what == "leave":
                T.leave()
                return T.view()
            if what == "play":
                T.play(b.get("fixture"))
                return T.view()
            raise ValueError("Unknown action.")
        if name == "dota_cup":
            C = dota().cups
            what = b.get("what")
            if what == "enter":
                return C.enter()
            if what == "play":
                C.play()
                return C.view()
            if what == "leave":
                return C.leave()
            raise ValueError("Unknown action.")
        if name == "sc2_orgs":
            from .orgs import Orgs
            O = Orgs(L)
            if b.get("what") in ("accept", "decline"):
                return O.answer(b.get("what") == "accept")
            if b.get("what") == "leave":
                return O.leave()
            raise ValueError("Unknown action.")
        if name == "sc2_social":
            return sc2_social().do(b.get("what"), channel=b.get("channel"), text=b.get("text"), id=b.get("id"))
        if name == "dota_social":
            return dota().social_do(b.get("what"), channel=b.get("channel"), text=b.get("text"), id=b.get("id"))
        if name == "dota_role":
            return dota().set_role(b.get("role"))
        if name == "dota_find":
            c = L.current
            if c and c["phase"] in ("found", "launching", "playing"):
                raise ValueError("Finish your StarCraft II game first.")
            dota().find_match()
            return dota().view()
        if name == "dota_launch":
            dota().launch()
            return dota().view()
        if name == "dota_cancel":
            dota().cancel()
            return dota().view()
        if name == "dota_dismiss":
            dota().dismiss()
            return dota().view()
        if name == "quit":
            threading.Thread(target=shutdown, daemon=True).start()
            return dict(ok=True)
        raise ValueError("Unknown request.")


def make_ladder():
    """The private ladder (simulated on this PC) or the shared one (kept online), each with its own save."""
    if online_wanted():
        return OnlineLadder(os.path.join(data_dir(), "ladder_online.db"))
    return Ladder()


def switch_ladder(online):
    """Swap between the private and the shared ladder without restarting the app."""
    global LADDER
    old = LADDER
    c = old.current
    if c and c["phase"] in ("found", "launching", "playing"):
        raise ValueError("Finish your game first.")
    if bool(online) == bool(old.online):
        return old
    with old.lock:
        old.close_review()
        old.sim.save()
        settings = old.settings()
        me = old.player()
    set_online_wanted(online)
    new = make_ladder()
    new.store.set("settings", settings)
    p = new.player()
    if not p.get("onboarded"):
        p["name"], p["race"] = me.get("name", "Player"), me.get("race", "terran")
        new.save_player(p)
    LADDER = new
    log("switched to the", "shared" if online else "private", "ladder")
    return new


def background():
    """Keeps the ladder moving and the current game's status fresh, even if the window is hidden."""
    while True:
        time.sleep(5)
        try:
            with LADDER.lock:
                LADDER.poll()
            LADDER.tick()
            LADDER.world_tick()
            LADDER.scan_friend_replays()
            update_presence()
        except Exception:
            log("background", traceback.format_exc())


def shutdown():
    time.sleep(0.3)
    try:
        if PRESENCE:
            PRESENCE.clear()
            time.sleep(0.5)
        with LADDER.lock:
            LADDER.sim.save()
    except Exception:
        pass
    os._exit(0)


def port_file():
    return os.path.join(data_dir(), "app.port")


def already_running():
    """If another copy of the app is running, return its URL."""
    try:
        with open(port_file(), "r") as f:
            port = int(f.read().strip())
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            if json.loads(r.read().decode()).get("ok"):
                return f"http://127.0.0.1:{port}/"
    except Exception:
        pass
    return None


def free_port(preferred=47815):
    for port in [preferred] + list(range(preferred + 1, preferred + 30)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(open_window=True, port=None):
    global LADDER, PRESENCE, LAST_PING
    profile = os.path.join(data_dir(), "window")
    restarted = "--restart" in sys.argv
    if restarted:
        # we were started by an update: wait for the old copy to finish closing, reuse its window
        for _ in range(40):
            if not already_running():
                break
            time.sleep(0.25)
        open_window = False
    url = already_running()
    if url:
        if open_window:
            winutil.open_app_window(url, profile)
        return 0
    # our own identity on the Windows taskbar instead of "Python"
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Kuro.KuroLadder")
    except Exception:
        pass
    log(f"starting KuroLadder {VERSION} python {sys.version.split()[0]} root {app_root()}")
    LADDER = make_ladder()
    if os.environ.get("KL_NO_DISCORD") != "1":
        PRESENCE = discord_mod.Presence()
    if restarted and "--port" in sys.argv:
        # come back on the same address so the window that is already open just reloads
        try:
            port = int(sys.argv[sys.argv.index("--port") + 1])
        except Exception:
            port = None
    httpd = None
    if port:
        for _ in range(40):
            try:
                httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
                break
            except OSError:
                time.sleep(0.25)
    if httpd is None:
        port = free_port()
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    with open(port_file(), "w") as f:
        f.write(str(port))
    threading.Thread(target=background, daemon=True, name="kl-bg").start()

    def updates():
        while True:
            try:
                update_mod.check()
            except Exception:
                pass
            time.sleep(15 * 60)          # one tiny request; a new version shows up within about a quarter of an hour

    threading.Thread(target=updates, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    browser = winutil.open_app_window(url, profile, prefer=LADDER.settings().get("browser", "auto")) if open_window else None
    LAST_PING = time.time()

    def brand():
        # Give the window its own taskbar identity and icon (it is drawn by a browser otherwise).
        # The browser can put its own identity back (after a reload, or when the app restarts for an
        # update and keeps the same window), so this keeps checking for as long as the app runs.
        global BRAND
        if sys.platform != "win32":
            return
        i, errors = 0, 0
        while True:
            time.sleep(1.0 if i < 20 else (5.0 if i < 45 else 20.0))
            try:
                BRAND = winutil.brand_window(browser.pid if browser is not None else None, app_root())
                if BRAND == "window not found" and browser is not None:
                    BRAND = winutil.brand_window(None, app_root())
                errors = 0
            except Exception as e:
                BRAND = f"error: {e!r}"
                errors += 1
            if i in (0, 5, 19, 44) or BRAND.startswith("error"):
                log("window branding:", BRAND)
            if errors > 5:
                break
            i += 1

    threading.Thread(target=brand, daemon=True).start()

    def watchdog():
        # The app ends when its window closes. A game in progress keeps it alive.
        while True:
            time.sleep(2)
            try:
                c = LADDER.current
                busy = bool(c and c["phase"] in ("launching", "playing"))
                if busy:
                    continue
                if browser is not None and browser.poll() is not None and time.time() - LAST_PING > 12:
                    log("window closed, exiting")
                    shutdown()
                if open_window and time.time() - LAST_PING > 15 * 60 and time.time() - STARTED > 120:
                    log("no window for 15 minutes, exiting")
                    shutdown()
                if restarted and time.time() - LAST_PING > 4 * 60 and time.time() - STARTED > 120:
                    log("window gone after an update restart, exiting")
                    shutdown()
            except Exception:
                pass

    threading.Thread(target=watchdog, daemon=True).start()
    update_presence()
    log("listening on", url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
