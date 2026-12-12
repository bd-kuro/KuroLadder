"""
KuroLadder match runner. Started by the app as its own process for every game:

    python match_runner.py <config.json>

It starts two StarCraft II clients (the bot's small hidden one first, then the player's in
true fullscreen), plays the game, records the player's numbers for the score screen, saves a
dated replay, and writes a result file the app picks up.

Modes (config["mode"]):
    human      the real thing
    idle_test  the "human" seat is an API client that does nothing (tests the whole flow headless)
    bot_test   bot vs bot, not realtime (tuning / regression tests)
"""

import asyncio
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CFG = {}
STATUS = {"phase": "starting", "message": "", "game_time": 0, "updated": 0}


def write_json(path, data):
    if not path:
        return
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:
        pass


def set_status(phase=None, message=None, **extra):
    if phase:
        STATUS["phase"] = phase
    if message is not None:
        STATUS["message"] = message
    STATUS.update(extra)
    STATUS["updated"] = time.time()
    STATUS["pid"] = os.getpid()
    write_json(CFG.get("status_path"), STATUS)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# --------------------------------------------------------------------------- Windows helpers
_U32 = None


def _user32():
    """user32 with proper 64-bit argument types (window handles must not be truncated)."""
    global _U32
    if _U32 is None:
        import ctypes
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindowVisible.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = wintypes.HWND
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
        u.keybd_event.restype = None
        u.IsIconic.argtypes = [wintypes.HWND]
        u.IsIconic.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.BringWindowToTop.restype = wintypes.BOOL
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        u.AttachThreadInput.restype = wintypes.BOOL
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetWindowRect.restype = wintypes.BOOL
        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        u.GetSystemMetrics.restype = ctypes.c_int
        u.SetActiveWindow.argtypes = [wintypes.HWND]
        u.SetActiveWindow.restype = wintypes.HWND
        u.ClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
        u.ClipCursor.restype = wintypes.BOOL
        u.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.c_void_p]
        u.GetWindowPlacement.restype = wintypes.BOOL
        _U32 = u
    return _U32


def win_windows_of(pid):
    """Top-level visible windows that belong to a process id."""
    import ctypes
    from ctypes import wintypes
    user32 = _user32()
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        wpid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid and user32.IsWindowVisible(hwnd):
            out.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return out


def win_tuck_away(pid, x, y):
    """Push the bot's window to the bottom of the window stack without ever focusing it."""
    try:
        user32 = _user32()
        HWND_BOTTOM, SWP_NOSIZE, SWP_NOACTIVATE = 1, 0x0001, 0x0010
        for hwnd in win_windows_of(pid):
            user32.SetWindowPos(hwnd, HWND_BOTTOM, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)
        return True
    except Exception as e:
        log("tuck window failed:", e)
        return False


def win_main_window(pid):
    """The biggest visible window of a process (the game itself). A minimized window reports a tiny
    rectangle far off screen, so for those the size it will have when restored is what counts."""
    import ctypes
    from ctypes import wintypes

    class WINDOWPLACEMENT(ctypes.Structure):
        _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                    ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT), ("rcNormalPosition", wintypes.RECT)]

    user32 = _user32()
    best, area = None, -1
    for hwnd in win_windows_of(pid):
        r = wintypes.RECT()
        ok = False
        if user32.IsIconic(hwnd):
            wp = WINDOWPLACEMENT()
            wp.length = ctypes.sizeof(WINDOWPLACEMENT)
            if user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
                r, ok = wp.rcNormalPosition, True
        if not ok:
            ok = bool(user32.GetWindowRect(hwnd, ctypes.byref(r)))
        if ok:
            a = max(0, r.right - r.left) * max(0, r.bottom - r.top)
            if a > area:
                best, area = hwnd, a
    return best


def win_has_game(pid):
    """True only when the player's game is the foreground window AND is not minimized. A fullscreen
    game can be minimized and still count as the foreground window; that state used to pass for
    'has focus', so nothing put the game back on screen until you clicked it on the taskbar."""
    try:
        user32 = _user32()
        hwnd = win_main_window(pid)
        return bool(hwnd) and win_foreground_pid() == pid and not user32.IsIconic(hwnd)
    except Exception:
        return False


def win_clip_cursor(pid=None):
    """Keep the mouse inside the player's game (pid) or let it go (None). Windows drops the limit by
    itself whenever another window comes to the front, so this is put back on every look."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = _user32()
        if pid is None:
            return bool(user32.ClipCursor(None))
        hwnd = win_main_window(pid)
        r = wintypes.RECT()
        if not hwnd or user32.IsIconic(hwnd) or not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return False
        if r.right - r.left < 320 or r.bottom - r.top < 200:
            return False
        return bool(user32.ClipCursor(ctypes.byref(r)))
    except Exception:
        return False


def win_focus(pid):
    """Give the player's game the keyboard and mouse. A fullscreen game that starts without focus
    sits there half-alive until you alt+enter out and back in, so this is done properly: restore
    it if minimized, join the foreground window's input queue (the only way Windows lets a
    background program hand over focus), then bring it to the front."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = _user32()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        hwnd = win_main_window(pid)
        if not hwnd:
            return False
        fg = user32.GetForegroundWindow()
        if fg == hwnd and not user32.IsIconic(hwnd):
            return True
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)                      # SW_RESTORE
        me = kernel32.GetCurrentThreadId()
        fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        target_thread = user32.GetWindowThreadProcessId(hwnd, None)
        attached = []
        for t in {fg_thread, target_thread}:
            if t and t != me and user32.AttachThreadInput(me, t, True):
                attached.append(t)
        try:
            user32.keybd_event(0x12, 0, 0, None)            # Alt tap unlocks SetForegroundWindow
            user32.keybd_event(0x12, 0, 2, None)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetActiveWindow(hwnd)
        finally:
            for t in attached:
                user32.AttachThreadInput(me, t, False)
        return user32.GetForegroundWindow() == hwnd
    except Exception as e:
        log("focus failed:", e)
        return False


def win_diag(pid):
    """What the player's game window looks like right now (for the setup test and the log)."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = _user32()
        hwnd = win_main_window(pid)
        if not hwnd:
            return dict(window=False)
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        w, h = r.right - r.left, r.bottom - r.top
        return dict(window=True, size=[w, h], pos=[r.left, r.top], screen=[sw, sh], minimized=bool(user32.IsIconic(hwnd)),
                    focused=(win_foreground_pid() == pid), covers_screen=(w >= sw and h >= sh))
    except Exception as e:
        return dict(error=str(e))


def win_foreground_name():
    """Which program has the keyboard right now ("Discord.exe: #general"), for the log: when the game
    starts without focus this says what took it."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = _user32()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "nothing"
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        title = ctypes.create_unicode_buffer(200)
        ctypes.windll.user32.GetWindowTextW(hwnd, title, 200)
        exe = ""
        h = kernel32.OpenProcess(0x1000, False, pid.value)        # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            try:
                buf = ctypes.create_unicode_buffer(520)
                n = wintypes.DWORD(520)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                    exe = os.path.basename(buf.value)
            finally:
                kernel32.CloseHandle(h)
        return f"{exe or pid.value}: {title.value[:60]}"
    except Exception as e:
        return f"unknown ({e})"


def win_foreground_pid():
    try:
        import ctypes
        from ctypes import wintypes
        user32 = _user32()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        return pid.value
    except Exception:
        return None


def win_mute(pid, mute=True):
    """Mute (or unmute) one process in the Windows volume mixer. Windows remembers a mute per
    program, not per window, and both game clients are the same program - so the player's own
    client can come up muted because the bot's client was muted last time. The player's client is
    therefore always switched back on, and the bot's is unmuted again just before it closes."""
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities
        comtypes.CoInitialize()
        done = False
        for session in AudioUtilities.GetAllSessions():
            if session.Process and session.Process.pid == pid:
                vol = session.SimpleAudioVolume
                if bool(vol.GetMute()) != bool(mute):
                    vol.SetMute(1 if mute else 0, None)
                done = True
        return done
    except Exception as e:
        log("mute skipped:", e)
        return False


def display_mode():
    """'fullscreen' (true, exclusive), 'borderless' (windowed fullscreen) or 'windowed'."""
    if CFG.get("mode", "human") != "human":
        return "windowed"
    dm = CFG.get("display_mode") or ("fullscreen" if CFG.get("fullscreen", True) else "windowed")
    return dm if dm in ("fullscreen", "borderless", "windowed") else "fullscreen"


def set_variable(path, key, value):
    """Change one line of the StarCraft II settings file (used for the game's own gamma)."""
    try:
        if not (path and os.path.isfile(path)):
            return False
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        hit = False
        for i, line in enumerate(lines):
            if line.split("=", 1)[0] == key:
                lines[i] = f"{key}={value}"
                hit = True
        if not hit:
            lines.append(f"{key}={value}")
        tmp = path + ".kl_tmp"
        with open(tmp, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, path)
        return True
    except Exception as e:
        log("could not set", key, e)
        return False


def gamma_plan(var_path):
    """What to do about gamma for this game. True fullscreen: the game applies its own gamma, so a
    chosen value is written into its settings. Windowed modes: the game ignores gamma, so the
    monitor is adjusted while the game is open - to the chosen value, or to the game's own."""
    if CFG.get("mode", "human") != "human" or sys.platform != "win32":
        return None
    try:
        chosen = float(CFG.get("gamma") or 0)
    except (TypeError, ValueError):
        chosen = 0.0
    dm = display_mode()
    if dm == "fullscreen":
        if chosen > 0 and set_variable(var_path, "gamma", f"{chosen:.6f}"):
            log("gamma: wrote", chosen, "to the game's settings")
            return dict(how="game", gamma=chosen)
        return None
    own = 0.0
    try:
        own = float(read_vars(var_path)[0].get("gamma") or 0) if var_path and os.path.isfile(var_path) else 0.0
    except Exception:
        own = 0.0
    g = chosen or own
    if g <= 0 or abs(g - 1.0) < 0.005:
        return None
    return dict(how="monitor", gamma=g, save=CFG.get("gamma_save"), done=False)


GAMMA = {"plan": None}


async def window_keeper(bot_pid, human_pid, bot_xy):
    """For the whole game: keep the bot's window buried and muted, and keep the player's game on
    screen with the keyboard and mouse. Three things can go wrong, all seen in real logs:
      - the game starts minimized (still 'the foreground window', but off screen);
      - something else takes focus while it loads (the browser, a taskbar pop-up, the bot's client);
      - the mouse is not held inside the game after either of those, so it slides off the window.
    So: 'has the game' means foreground AND not minimized; until that has held for a while the game is
    handed focus on every look (fast at first); and while it has focus the mouse is kept inside it
    unless the player turned that off (setting confine_cursor) or plays in a plain window."""
    if sys.platform != "win32":
        return
    muted = False
    t0 = time.time()
    held = 0            # consecutive looks at which the player's game has been on screen with focus
    settled = False
    diag = []
    clip = bool(CFG.get("confine_cursor", True)) and display_mode() != "windowed"
    clipped = False
    tried = 0.0
    try:
        while True:
            try:
                win_tuck_away(bot_pid, *bot_xy)
                if not muted and CFG.get("mute_bot", True):
                    muted = win_mute(bot_pid)
                if human_pid:
                    win_mute(human_pid, False)          # the player's game must never be the silent one
                plan = GAMMA.get("plan")
                if human_pid and plan and plan.get("how") == "monitor" and not plan["done"] and plan.get("save"):
                    hwnd = win_main_window(human_pid)
                    if hwnd:
                        import gamma
                        plan["done"] = True
                        plan["report"] = gamma.apply(hwnd, plan["gamma"], plan["save"])
                        STATUS["gamma"] = plan["report"]
                        log("gamma:", plan["report"])
                if human_pid:
                    fg = win_foreground_pid()
                    has = win_has_game(human_pid)
                    if not settled:
                        # Until the game has clearly been on screen with focus (or 75 s pass), keep handing it over.
                        front = ""
                        if has:
                            held += 1
                        else:
                            held = 0
                            front = win_foreground_name()
                            if time.time() - tried >= 0.3:      # looks are fast, attempts are not: each one taps Alt
                                tried = time.time()
                                win_focus(human_pid)
                                has = win_has_game(human_pid)
                        d = win_diag(human_pid)
                        d["t"] = round(time.time() - t0, 1)
                        if front:
                            d["taken_by"] = front
                            d["got_back"] = has
                        d["on_screen"] = has
                        if not diag or any(diag[-1].get(k) != d.get(k) for k in ("focused", "minimized", "size", "window", "on_screen")):
                            diag.append(d)
                            STATUS["diag"] = diag[-12:]
                            log("game window:", d)
                        if (held >= 20 and STATUS.get("phase") == "in_game") or time.time() - t0 > 75:
                            settled = True
                    elif fg == bot_pid or (fg == human_pid and not has):
                        # later in the game: only step in when the bot's client took focus or the game is
                        # minimized while still being the foreground window. If you alt-tab to something
                        # else yourself, that is left alone.
                        log("game window: lost mid-game to", win_foreground_name(), "- handing it back")
                        win_focus(human_pid)
                        has = win_has_game(human_pid)
                    if clip:
                        if has:
                            clipped = win_clip_cursor(human_pid) or clipped
                        elif clipped and fg != human_pid:
                            win_clip_cursor(None)
                            clipped = False
            except Exception:
                pass
            # fast looks while the game comes up (that is when focus gets lost), then once a second
            await asyncio.sleep(0.15 if not settled and time.time() - t0 < 30 else (0.5 if not settled else 1.0))
    finally:
        if clipped:
            win_clip_cursor(None)


DISPLAY_KEYS = ("displaymode", "width", "height", "windowstate", "windowx", "windowy", "refreshrate",
                "windowwidth", "windowheight", "allowwindowrestore")


def read_vars(path):
    out, order = {}, []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f.read().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k] = v
                order.append(k)
    return out, order


def backup_variables(path, backup):
    try:
        if path and os.path.isfile(path):
            with open(path, "rb") as f:
                data = f.read()
            with open(backup, "wb") as f:
                f.write(data)
            return True
    except Exception as e:
        log("settings backup failed:", e)
    return False


def restore_display_settings(path, backup, force=None):
    """After the game: keep whatever the player changed in the options menu, but put the display
    lines (fullscreen, resolution, refresh rate) back exactly as they were before the bot's small
    windowed client ran. If the file vanished or got truncated, put the whole backup back."""
    try:
        if not (path and backup and os.path.isfile(backup)):
            return "no backup"
        old, _ = read_vars(backup)
        if not os.path.isfile(path) or os.path.getsize(path) < 200:
            with open(backup, "rb") as f:
                data = f.read()
            with open(path, "wb") as f:
                f.write(data)
            return "restored whole file"
        new, order = read_vars(path)
        changed = []
        for k in DISPLAY_KEYS:
            if k in old and new.get(k) != old[k]:
                new[k] = old[k]
                changed.append(k)
                if k not in order:
                    order.append(k)
        for k, v in (force or {}).items():
            if new.get(k) != v:
                new[k] = v
                changed.append(k)
                if k not in order:
                    order.append(k)
        # settings the player has but the game dropped while running windowed
        for k, v in old.items():
            if k not in new:
                new[k] = v
                order.append(k)
                changed.append(k)
        if changed:
            order = sorted(set(order), key=str.lower)
            with open(path + ".kl_tmp", "w", encoding="utf-8", newline="\r\n") as f:
                for k in order:
                    f.write(f"{k}={new[k]}\n")
            os.replace(path + ".kl_tmp", path)
            return "fixed: " + ", ".join(changed)
        return "unchanged"
    except Exception as e:
        log("settings restore failed:", e)
        return f"error: {e}"


# --------------------------------------------------------------------------- player stats
class Collector:
    """Builds the player's side of the score screen from what their own client reports."""

    def __init__(self, game_data=None):
        self.samples = []
        self.last_sample = -99.0
        self.last_t = 0.0
        self.actions = 0
        self.action_bins = {}
        self.blocked = 0.0
        self.blocks = []
        self._block_start = None
        self.unspent_sum = 0.0
        self.unspent_n = 0
        self.seen_tags = set()
        self.seen_types = set()
        self.seen_upgrades = set()
        self.build = []
        self.energy = {"orbital": [0.0, 0.0], "nexus": [0.0, 0.0], "queen": [0.0, 0.0]}   # [seconds with spare energy, seconds seen]
        self.inject = [0.0, 0.0]
        self.idle_prod = 0.0
        self.idle_worker = 0.0
        self.race = None
        self.structure_types = set()
        self.names = {}
        self.upgrade_names = {}
        if game_data is not None:
            try:
                for uid, u in game_data.units.items():
                    self.names[uid] = u.name
                    if 8 in list(u._proto.attributes):
                        self.structure_types.add(uid)
                for uid, up in game_data.upgrades.items():
                    self.upgrade_names[uid] = up.name
            except Exception:
                pass
        self.final = {}

    def feed(self, response):
        ob = response.observation.observation
        t = ob.game_loop / 22.4
        dt = max(0.0, min(5.0, t - self.last_t))
        self.last_t = t
        pc = ob.player_common
        sd = ob.score.score_details
        # actions since the last look (camera moves are not actions)
        try:
            n = 0
            for a in response.observation.actions:
                if a.HasField("action_raw"):
                    r = a.action_raw
                    if r.HasField("unit_command") or r.HasField("toggle_autocast"):
                        n += 1
                elif a.HasField("action_ui") or a.HasField("action_feature_layer") or a.HasField("action_render"):
                    n += 1
            if n:
                self.actions += n
                m = int(t // 60)
                self.action_bins[m] = self.action_bins.get(m, 0) + n
        except Exception:
            pass
        # supply blocks
        blocked = pc.food_cap < 200 and pc.food_used >= pc.food_cap and t > 30
        if blocked:
            self.blocked += dt
            if self._block_start is None:
                self._block_start = t
        elif self._block_start is not None:
            if t - self._block_start >= 4:
                self.blocks.append([round(self._block_start), round(t - self._block_start)])
            self._block_start = None
        if t > 60:
            self.unspent_sum += (pc.minerals + pc.vespene) * dt
            self.unspent_n += dt
        self.idle_prod = sd.idle_production_time
        self.idle_worker = sd.idle_worker_time
        # units: build order + macro energy
        try:
            hatch_buffed = 0
            hatches = 0
            for u in ob.raw_data.units:
                if u.alliance != 1:
                    continue
                name = self.names.get(u.unit_type, str(u.unit_type))
                if u.tag not in self.seen_tags:
                    self.seen_tags.add(u.tag)
                    is_struct = u.unit_type in self.structure_types
                    if t > 1 and (is_struct or u.unit_type not in self.seen_types) and len(self.build) < 60:
                        if name not in ("Larva", "Egg", "MULE", "Broodling", "CreepTumorQueen", "CreepTumor", "CreepTumorBurrowed", "AutoTurret", "Locust", "LocustMP"):
                            self.build.append([round(t), name, int(pc.food_used), "s" if is_struct else "u"])
                    self.seen_types.add(u.unit_type)
                if u.build_progress < 1:
                    continue
                if name in ("OrbitalCommand", "OrbitalCommandFlying"):
                    self.energy["orbital"][1] += dt
                    if u.energy >= 50:
                        self.energy["orbital"][0] += dt
                elif name == "Nexus":
                    self.energy["nexus"][1] += dt
                    if u.energy >= 100:
                        self.energy["nexus"][0] += dt
                elif name == "Queen":
                    self.energy["queen"][1] += dt
                    if u.energy >= 50:
                        self.energy["queen"][0] += dt
                elif name in ("Hatchery", "Lair", "Hive"):
                    hatches += 1
                    if 11 in u.buff_ids or 12 in u.buff_ids:      # queen spawn larva (queued / active)
                        hatch_buffed += 1
            if hatches and "queen" in self.energy and self.energy["queen"][1] > 0:
                self.inject[1] += dt * hatches
                self.inject[0] += dt * hatch_buffed
            for up in ob.raw_data.player.upgrade_ids:
                if up not in self.seen_upgrades:
                    self.seen_upgrades.add(up)
                    self.build.append([round(t), self.upgrade_names.get(up, f"Upgrade {up}"), int(pc.food_used), "r"])
        except Exception:
            pass
        if t - self.last_sample >= 5:
            self.last_sample = t
            lost = sd.lost_minerals.army + sd.lost_vespene.army
            self.samples.append(dict(
                t=round(t), sup=int(pc.food_used), cap=int(pc.food_cap), wrk=int(pc.food_workers),
                min=int(pc.minerals), gas=int(pc.vespene),
                inc_m=int(sd.collection_rate_minerals), inc_g=int(sd.collection_rate_vespene),
                army=int(sd.used_minerals.army + sd.used_vespene.army),
                built=int(sd.used_minerals.army + sd.used_vespene.army + lost),
                lost=int(lost),
                killed=int(sd.killed_minerals.army + sd.killed_vespene.army),
                lost_all=int(sum(getattr(sd.lost_minerals, k) + getattr(sd.lost_vespene, k) for k in ("army", "economy", "technology", "none"))),
                killed_all=int(sum(getattr(sd.killed_minerals, k) + getattr(sd.killed_vespene, k) for k in ("army", "economy", "technology", "none"))),
            ))

    def summary(self):
        t = max(1.0, self.last_t)
        real_min = t / 60.0
        if self._block_start is not None and t - self._block_start >= 4:
            self.blocks.append([round(self._block_start), round(t - self._block_start)])
            self._block_start = None

        def pct(pair):
            return round(100.0 * pair[0] / pair[1], 1) if pair[1] > 5 else None

        return dict(
            duration=round(t),
            actions=self.actions,
            apm=round(self.actions / real_min) if self.actions else None,
            apm_by_min=[self.action_bins.get(m, 0) for m in range(int(real_min) + 1)],
            supply_block_s=round(self.blocked),
            supply_blocks=self.blocks[:40],
            avg_unspent=round(self.unspent_sum / self.unspent_n) if self.unspent_n else 0,
            idle_production_s=round(self.idle_prod),
            idle_worker_s=round(self.idle_worker),
            mule_energy_banked_pct=pct(self.energy["orbital"]),
            chrono_energy_banked_pct=pct(self.energy["nexus"]),
            queen_energy_banked_pct=pct(self.energy["queen"]),
            inject_uptime_pct=pct(self.inject),
            build=self.build,
            samples=self.samples,
        )


# --------------------------------------------------------------------------- game
BOT_FROZEN = "bot frozen"
FREEZE_AFTER = 40.0     # seconds of real time with the game running and the bot's client not answering


async def play_human(client, player_id, collector, realtime, bot_ai=None):
    """The player's seat: we only watch their client and wait for the game to end.
    Also watches the bot: if its hidden game client stops answering while the game goes on (seen on a
    friend's PC: the bot stood still for 13 minutes and the game counted as a win), the game is
    called off instead of being rated."""
    last_status = 0.0
    while True:
        state = await client.observation()
        if client._game_result:
            return client._game_result[player_id]
        if realtime and bot_ai is not None and collector.last_t > 15 and not getattr(bot_ai, "left_game", False):
            beat = getattr(bot_ai, "last_step_wall", None)
            if beat is None:
                bot_ai.last_step_wall = time.time()     # start counting once the game is under way
            elif time.time() - beat > FREEZE_AFTER:
                log(f"bot client frozen: no step for {time.time() - beat:.0f}s at game time {collector.last_t:.0f}")
                try:
                    await asyncio.wait_for(client.chat_send("KuroLadder: your opponent's game froze. This game will not count; you can leave.", False), timeout=5)
                except Exception:
                    pass
                return BOT_FROZEN
        try:
            collector.feed(state)
        except Exception:
            log("collector error:", traceback.format_exc())
        if time.time() - last_status > 3:
            last_status = time.time()
            set_status("in_game", "Game in progress", game_time=round(collector.last_t))
        limit = CFG.get("time_limit")
        if limit and collector.last_t > limit:
            from sc2.data import Result
            return Result.Tie
        if realtime:
            await asyncio.sleep(0.4)
        else:
            await client.step()


async def run_match():
    from pathlib import Path

    from sc2.client import Client
    from sc2.data import Race, Result
    from sc2.main import _play_game_ai
    from sc2.maps import Map
    from sc2.player import Bot, Human
    from sc2.portconfig import Portconfig
    from sc2.sc2process import SC2Process, KillSwitch

    from kurobot import KuroBot

    races = {"terran": Race.Terran, "zerg": Race.Zerg, "protoss": Race.Protoss, "random": Race.Random}
    mode = CFG.get("mode", "human")
    realtime = mode != "bot_test"
    hcfg, bcfg = CFG["human"], CFG["bot"]
    profile = dict(bcfg.get("profile") or {})
    profile.setdefault("name", bcfg.get("name", "KuroBot"))
    profile["log_dir"] = CFG.get("log_dir") or os.path.join(HERE, "data")
    bot_ai = KuroBot(str(int(bcfg.get("mmr", 3000))), profile=profile)
    bot_player = Bot(races[bcfg.get("race", "random")], bot_ai, name=bcfg.get("name", "KuroBot"))
    if mode == "bot_test":
        hp = dict(hcfg.get("profile") or {})
        hp["log_dir"] = profile["log_dir"]
        seat_ai = KuroBot(str(int(hcfg.get("mmr", 3000))), profile=hp)
        seat_player = Bot(races[hcfg.get("race", "random")], seat_ai, name=hcfg.get("name", "Player"))
    else:
        seat_ai = None
        seat_player = Human(races[hcfg.get("race", "terran")], name=hcfg.get("name", "Player"))

    game_map = Map(Path(CFG["map_path"]))
    bw = CFG.get("bot_window") or {}
    bot_xy = (bw.get("x", 0), bw.get("y", 0))
    dm = display_mode()
    fullscreen = dm != "windowed"
    result = dict(match_id=CFG.get("match_id"), outcome="void", reason="", duration=0, replay=None,
                  human=None, bot=None, bot_errors=0, started=time.time())

    set_status("starting_bot", "Starting the opponent's game client")
    bot_proc = SC2Process(fullscreen=False, resolution=(bw.get("w", 640), bw.get("h", 480)), placement=bot_xy)
    human_proc = SC2Process(fullscreen=fullscreen,
                            resolution=None if fullscreen else CFG.get("window_size"),
                            placement=None)
    if fullscreen:
        # StarCraft II display modes: 0 windowed, 1 windowed fullscreen, 2 true (exclusive) fullscreen.
        # The library asks for 1; true fullscreen (the one that applies the game's own gamma) is 2.
        human_proc._arguments["-displayMode"] = "2" if dm == "fullscreen" else "1"
    keeper = None
    human_started = False
    try:
        bot_ctrl = await bot_proc.__aenter__()
        await bot_ctrl.ping()
        bot_pid = bot_proc._process.pid if bot_proc._process else None
        if sys.platform == "win32" and bot_pid:
            win_tuck_away(bot_pid, *bot_xy)

        set_status("starting_game", "Starting your game")
        human_ctrl = await human_proc.__aenter__()
        await human_ctrl.ping()
        human_started = True
        human_pid = human_proc._process.pid if human_proc._process else None
        if sys.platform == "win32" and bot_pid:
            keeper = asyncio.ensure_future(window_keeper(bot_pid, human_pid if mode == "human" else None, bot_xy))
            if mode == "human" and human_pid:
                win_focus(human_pid)

        set_status("creating", "Loading the map")
        r = await human_ctrl.create_game(game_map, [seat_player, bot_player], realtime, None, None)
        if r.create_game.HasField("error"):
            raise RuntimeError(f"Could not create game: {r.create_game.error} {r.create_game.error_details}")

        portconfig = Portconfig()
        human_client = Client(human_ctrl._ws)
        bot_client = Client(bot_ctrl._ws)
        bot_client.raw_affects_selection = True
        collector_box = {}

        async def human_side():
            if seat_ai is not None:
                human_client.raw_affects_selection = True
            pid = await human_client.join_game(seat_player.name, seat_player.race, portconfig=portconfig)
            if seat_ai is not None:
                return await _play_game_ai(human_client, pid, seat_ai, realtime, CFG.get("time_limit"))
            game_data = None
            try:
                game_data = await human_client.get_game_data()
            except Exception:
                pass
            collector_box["c"] = Collector(game_data)
            set_status("in_game", "Game in progress", game_time=0)
            return await play_human(human_client, pid, collector_box["c"], realtime, bot_ai)

        async def bot_side():
            pid = await bot_client.join_game(bot_player.name, bot_player.race, portconfig=portconfig)
            return await _play_game_ai(bot_client, pid, bot_ai, realtime, CFG.get("time_limit"))

        h_task = asyncio.ensure_future(human_side())
        b_task = asyncio.ensure_future(bot_side())
        done, pending = await asyncio.wait({h_task, b_task}, return_when=asyncio.FIRST_COMPLETED)
        # one side finished: give the other up to 20s to see the end of the game too
        if pending:
            done2, pending = await asyncio.wait(pending, timeout=20)
        for t in pending:
            t.cancel()

        def outcome_of(task):
            if task.cancelled() or not task.done():
                return None, "did not finish"
            if task.exception() is not None:
                return None, repr(task.exception())
            return task.result(), ""

        h_res, h_err = outcome_of(h_task)
        b_res, b_err = outcome_of(b_task)
        frozen = h_res == BOT_FROZEN
        if frozen:
            h_res, h_err = None, "bot frozen"
        log("results: human", h_res, h_err, "| bot", b_res, b_err)
        result["bot_errors"] = getattr(bot_ai, "error_count", 0)
        c = collector_box.get("c")
        dur = c.last_t if c else (bot_ai.samples[-1]["t"] if bot_ai.samples else 0)
        if seat_ai is not None and seat_ai.samples:
            dur = max(dur, seat_ai.samples[-1]["t"])
        result["duration"] = round(dur)

        if h_res == Result.Victory or (h_res is None and b_res == Result.Defeat and not h_err.startswith("did not")):
            result["outcome"], result["reason"] = "win", ("opponent left" if getattr(bot_ai, "left_game", False) else "victory")
        elif h_res == Result.Defeat or b_res == Result.Victory:
            result["outcome"], result["reason"] = "loss", "defeat"
        elif h_res == Result.Tie or b_res == Result.Tie:
            result["outcome"], result["reason"] = "tie", "tie"
        elif h_res is None and b_res is None:
            result["outcome"], result["reason"] = "void", f"game broke: {h_err} / {b_err}"
        elif h_res is None:
            # the player's client went away (Alt+F4 / crash). Counts as leaving if the game was under way.
            if dur >= 60:
                result["outcome"], result["reason"] = "loss", "left the game"
            else:
                result["outcome"], result["reason"] = "void", "game closed before it started"
        if frozen:
            result["outcome"], result["reason"] = "void", "your opponent's game froze, so this game did not count"
        if result["outcome"] == "win" and b_res is None and b_err and not getattr(bot_ai, "left_game", False):
            result["outcome"], result["reason"] = "void", f"opponent's client failed: {b_err}"

        # replay (from the player's client; it holds the whole game)
        set_status("saving", "Saving the replay")
        replay_path = CFG.get("replay_path")
        if replay_path:
            for cl in (human_client, bot_client):
                try:
                    os.makedirs(os.path.dirname(replay_path), exist_ok=True)
                    await asyncio.wait_for(cl.save_replay(replay_path), timeout=20)
                    if os.path.getsize(replay_path) > 1000:
                        result["replay"] = replay_path
                        break
                except Exception as e:
                    log("replay save failed on one client:", e)

        if c:
            result["human"] = c.summary()
        elif seat_ai is not None:
            result["human"] = dict(samples=seat_ai.samples, duration=result["duration"], bot_seat=True)
        result["bot"] = dict(samples=bot_ai.samples, race=bot_ai.race.name if bot_ai.race else None,
                             cheese=getattr(bot_ai, "cheese_used", None), chat=bot_ai.chat_sent,
                             left=bool(getattr(bot_ai, "left_game", False)))
        result["bot"]["ragequit"] = bool(getattr(bot_ai, "ragequit", False))
        # The app gets the result right away...
        result["finished"] = time.time()
        write_json(CFG.get("result_path"), result)
        # ...the bot's hidden client closes...
        if keeper:
            keeper.cancel()
            keeper = None
        try:
            if sys.platform == "win32" and bot_proc._process:
                win_mute(bot_proc._process.pid, False)      # do not leave "muted" remembered for StarCraft II
            bot_proc._clean(verbose=False)
        except Exception as e:
            log("closing the bot client failed:", e)
        # ...and the player's game stays open so they can look at the end of the game for as long
        # as they like. It closes when they quit SC2, or when the app asks (next match / app closed).
        hp = human_proc._process
        if mode == "human" and CFG.get("keep_open", True) and hp is not None and hp.poll() is None:
            set_status("review", "Game over - your StarCraft II window stays open until you close it", outcome=result["outcome"])
            signal_path = CFG.get("close_signal_path")
            deadline = time.time() + float(CFG.get("keep_open_max_s", 3 * 3600))
            while hp.poll() is None and time.time() < deadline:
                if signal_path and os.path.exists(signal_path):
                    break
                await asyncio.sleep(1.0)
        # close the player's game politely (it saves its settings)
        try:
            if hp is None or hp.poll() is None:
                await asyncio.wait_for(human_client.quit(), timeout=5)
        except Exception:
            pass
    except Exception as e:
        log("match failed:\n" + traceback.format_exc())
        result["outcome"] = "void"
        result["reason"] = f"could not run the game: {e}"
        if not human_started:
            result["reason"] = f"StarCraft II did not start: {e}"
    finally:
        if keeper:
            keeper.cancel()
        for proc in (bot_proc, human_proc):
            try:
                await asyncio.wait_for(proc._close_connection(), timeout=3)
            except Exception:
                pass
        try:
            if sys.platform == "win32":
                for proc in (bot_proc, human_proc):
                    if proc._process and proc._process.poll() is None:
                        win_mute(proc._process.pid, False)
        except Exception:
            pass
        try:
            await asyncio.sleep(0.5)
            KillSwitch.kill_all()
        except Exception:
            pass
    return result


def main():
    global CFG
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        CFG = json.load(f)
    if CFG.get("sc2_path"):
        os.environ["SC2PATH"] = CFG["sc2_path"]
    if sys.platform == "win32":
        # Some installs have StarCraft II flagged "run as administrator", which makes Windows refuse
        # to start it from a normal program (error 740). This tells Windows to start it normally.
        os.environ["__COMPAT_LAYER"] = "RunAsInvoker"
    log_dir = CFG.get("log_dir")
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
        out = open(os.path.join(log_dir, "match_runner.log"), "a", buffering=1, encoding="utf-8")
        sys.stdout = out
        sys.stderr = out
    log(f"===== match {CFG.get('match_id')} mode={CFG.get('mode')} python={sys.version.split()[0]} =====")
    try:
        from loguru import logger
        logger.remove()
        logger.add(sys.stderr, level="INFO")
    except Exception:
        pass
    var_path, backup = CFG.get("variables_path"), CFG.get("variables_backup")
    backed_up = backup_variables(var_path, backup) if var_path and backup else False
    try:
        import gamma
        gamma.restore(CFG.get("gamma_save"))            # left over from a game that never got to clean up
        GAMMA["plan"] = gamma_plan(var_path)
    except Exception as e:
        log("gamma setup skipped:", e)
    result = dict(match_id=CFG.get("match_id"), outcome="void", reason="runner crashed", duration=0)
    try:
        result = asyncio.run(run_match())
    except BaseException as e:
        log("runner crashed:\n" + traceback.format_exc())
        result["reason"] = f"runner crashed: {e!r}"
    finally:
        try:
            import gamma
            if gamma.restore(CFG.get("gamma_save")):
                log("gamma: monitor put back")
            if GAMMA.get("plan"):
                result["gamma"] = {k: v for k, v in GAMMA["plan"].items() if k in ("how", "gamma", "report")}
        except Exception as e:
            log("gamma restore failed:", e)
        if backed_up:
            time.sleep(1.5)
            # in true fullscreen mode, leave StarCraft II set to true fullscreen for normal games too
            force = {"displaymode": "2"} if display_mode() == "fullscreen" and CFG.get("mode") == "human" else None
            result["settings"] = restore_display_settings(var_path, backup, force)
            log("settings:", result["settings"])
            try:
                os.remove(backup)
            except Exception:
                pass
        result.setdefault("finished", time.time())
        write_json(CFG.get("result_path"), result)
        try:
            if CFG.get("close_signal_path") and os.path.exists(CFG["close_signal_path"]):
                os.remove(CFG["close_signal_path"])
        except Exception:
            pass
        set_status("done", result.get("reason", ""), outcome=result.get("outcome"))
        log("done:", result.get("outcome"), result.get("reason"))


if __name__ == "__main__":
    main()
