"""Finding things on the player's PC: the real Documents folder (it may live in OneDrive),
StarCraft II itself, its settings file, and a browser to show the app window in."""

import os
import subprocess
import sys


def documents_dir() -> str:
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

            # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
            fid = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) == 0:
                path = out.value
                ctypes.windll.ole32.CoTaskMemFree(out)
                if path and os.path.isdir(path):
                    return path
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def sc2_user_dir() -> str:
    """Documents\\StarCraft II (holds Variables.txt, ExecuteInfo.txt, hotkeys, Accounts)."""
    if os.environ.get("KL_SC2_USER_DIR"):
        return os.environ["KL_SC2_USER_DIR"]
    cands = [os.path.join(documents_dir(), "StarCraft II"),
             os.path.join(os.path.expanduser("~"), "Documents", "StarCraft II"),
             os.path.join(os.path.expanduser("~"), "OneDrive", "Documents", "StarCraft II")]
    for c in cands:
        if os.path.isdir(c):
            return c
    return cands[0]


def find_sc2(override: str = "") -> str:
    """Folder StarCraft II is installed in ('' if not found)."""
    cands = []
    if override:
        cands.append(override)
    if os.environ.get("SC2PATH"):
        cands.append(os.environ["SC2PATH"])
    info = os.path.join(sc2_user_dir(), "ExecuteInfo.txt")
    try:
        with open(info, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        if " = " in txt and "Versions" in txt:
            cands.append(txt.split(" = ", 1)[1].split("Versions")[0].strip().rstrip("\\/"))
    except Exception:
        pass
    for drive in "CDEFGH":
        cands.append(f"{drive}:\\Program Files (x86)\\StarCraft II")
        cands.append(f"{drive}:\\Program Files\\StarCraft II")
        cands.append(f"{drive}:\\StarCraft II")
        cands.append(f"{drive}:\\Games\\StarCraft II")
        cands.append(f"{drive}:\\Battle.net\\StarCraft II")
    for c in cands:
        if c and os.path.isdir(os.path.join(c, "Versions")):
            return c
    return ""


def variables_path() -> str:
    return os.path.join(sc2_user_dir(), "Variables.txt")


def read_variables() -> dict:
    out = {}
    try:
        with open(variables_path(), "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if "=" in line:
                    k, v = line.rstrip("\r\n").split("=", 1)
                    out[k] = v
    except Exception:
        pass
    return out


def python_exe() -> str:
    """python.exe next to whatever runs us (we may be running as pythonw.exe)."""
    exe = sys.executable or "python"
    d, name = os.path.split(exe)
    if name.lower().startswith("pythonw"):
        cand = os.path.join(d, "python.exe")
        if os.path.isfile(cand):
            return cand
    return exe


def no_window_flags() -> int:
    return 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW


def pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        if sys.platform == "win32":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))     # QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return bool(ok) and code.value == 259
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


BROWSERS = {
    "brave": ("BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
    "chrome": ("Google", "Chrome", "Application", "chrome.exe"),
    "edge": ("Microsoft", "Edge", "Application", "msedge.exe"),
}


def browser_paths(prefer="auto"):
    """Installed browsers that can show the app window, preferred one first. [(name, exe)]"""
    order = ["brave", "chrome", "edge"]
    if prefer in order:
        order = [prefer] + [b for b in order if b != prefer]
    out = []
    if sys.platform == "win32":
        for name in order:
            for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("LocalAppData", "")):
                exe = os.path.join(base, *BROWSERS[name]) if base else ""
                if exe and os.path.isfile(exe) and name not in [n for n, _ in out]:
                    out.append((name, exe))
    else:
        for exe in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
            if os.path.isfile(exe):
                out.append(("chrome", exe))
    return out


def open_app_window(url: str, profile_dir: str, size=(1360, 860), prefer="auto"):
    """Show the app in its own window: a Chromium browser (Brave, Chrome or Edge) in app mode, with
    no tabs or address bar and its own separate profile. Returns the browser process, or None if we
    fell back to the default browser."""
    for name, exe in browser_paths(prefer):
        if os.path.isfile(exe):
            try:
                profile_dir = profile_dir.rstrip("\\/") + "_" + name if not profile_dir.endswith("_" + name) else profile_dir
                os.makedirs(profile_dir, exist_ok=True)
                return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile_dir}", "--no-first-run",
                                         "--no-default-browser-check", f"--window-size={size[0]},{size[1]}",
                                         "--disable-features=Translate", "--disable-sync"])
            except Exception:
                continue
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass
    return None


APP_ID = "Kuro.KuroLadder"


def brand_window(pid, root: str, title: str = "KuroLadder"):
    """Tell Windows that the app window (drawn by a browser) is KuroLadder, not the browser:
    its own taskbar identity, its own icon, and what to run when a pin of it is clicked.
    After this, pinning the running window gives a proper KuroLadder pin. Returns a status string.
    pid is the browser process that drew the window; None means "find it by its title" (after an
    update the app restarts but keeps the window that was already open)."""
    if sys.platform != "win32":
        return "not windows"
    import ctypes
    from ctypes import wintypes
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                    ("pwszVal", ctypes.c_wchar_p), ("pad", ctypes.c_void_p)]

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], ctypes.POINTER(wintypes.DWORD), "n")),
            COMMETHOD([], HRESULT, "GetAt", (["in"], wintypes.DWORD, "i"), (["out"], ctypes.POINTER(PROPERTYKEY), "k")),
            COMMETHOD([], HRESULT, "GetValue", (["in"], ctypes.POINTER(PROPERTYKEY), "k"), (["out"], ctypes.POINTER(PROPVARIANT), "v")),
            COMMETHOD([], HRESULT, "SetValue", (["in"], ctypes.POINTER(PROPERTYKEY), "k"), (["in"], ctypes.POINTER(PROPVARIANT), "v")),
            COMMETHOD([], HRESULT, "Commit"),
        ]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long

    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        wpid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        if pid is not None and wpid.value == pid:
            if title.lower() in buf.value.lower():
                found.append(hwnd)
        elif buf.value.strip().lower() == title.lower():
            # not our own child process: only an app-mode browser window with exactly our title
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value.startswith("Chrome_WidgetWin"):
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    if not found:
        return "window not found"
    icon = os.path.join(root, "app", "kuroladder", "web", "icon.ico")
    relaunch = '"' + os.path.join(root, "runtime", "pythonw.exe") + '" -m kuroladder'
    fmtid = GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}")
    try:
        comtypes.CoInitialize()
    except Exception:
        pass
    done = 0
    for hwnd in found:
        raw = ctypes.c_void_p()
        hr = shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(IPropertyStore._iid_), ctypes.byref(raw))
        if hr != 0 or not raw.value:
            continue
        store = ctypes.cast(raw, ctypes.POINTER(IPropertyStore))
        # relaunch details first, identity last (Windows reads them when the identity is set)
        for pid_, val in ((2, relaunch), (4, "KuroLadder"), (3, icon), (5, APP_ID)):
            key = PROPERTYKEY(fmtid, pid_)
            pv = PROPVARIANT()
            pv.vt = 31                                   # VT_LPWSTR
            pv.pwszVal = val
            store.SetValue(ctypes.byref(key), ctypes.byref(pv))
        store.Commit()
        # the window's own icon (title bar + taskbar button)
        for which, size in ((1, 256), (0, 32)):          # ICON_BIG, ICON_SMALL
            h = user32.LoadImageW(None, icon, 1, size, size, 0x10)      # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                user32.SendMessageW(hwnd, 0x80, which, h)                # WM_SETICON
        done += 1
    return f"ok ({done} window{'s' if done != 1 else ''})"


def create_shortcut(root: str, where: str = "desktop"):
    """Make a KuroLadder shortcut with the app's own icon (so a pin shows the right logo).
    where: 'desktop' or 'folder' (next to KuroLadder.bat). Returns the shortcut path or raises."""
    if sys.platform != "win32":
        raise ValueError("Shortcuts are a Windows thing.")
    target = os.path.join(root, "runtime", "pythonw.exe")
    icon = os.path.join(root, "app", "kuroladder", "web", "icon.ico")
    dest = "[Environment]::GetFolderPath('Desktop')" if where == "desktop" else "'" + root.replace("'", "''") + "'"
    q = lambda s: s.replace("'", "''")
    script = (f"$d = {dest}; $p = Join-Path $d 'KuroLadder.lnk'; "
              f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
              f"$s.TargetPath = '{q(target)}'; $s.Arguments = '-m kuroladder'; $s.WorkingDirectory = '{q(root)}'; "
              f"$s.IconLocation = '{q(icon)}'; $s.Description = 'KuroLadder'; $s.Save(); Write-Output $p")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, timeout=30, creationflags=no_window_flags())
    if r.returncode != 0 or not r.stdout.strip():
        raise ValueError("Could not create the shortcut: " + (r.stderr.strip()[:200] or "unknown error"))
    return r.stdout.strip().splitlines()[-1]


def open_folder(path: str, select: str = ""):
    try:
        if sys.platform == "win32":
            if select and os.path.exists(select):
                subprocess.Popen(["explorer", "/select,", select])
            else:
                os.startfile(path)      # noqa
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False
