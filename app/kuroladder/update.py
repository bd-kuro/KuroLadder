"""Updates. On start the app asks GitHub whether a newer KuroLadder has been released. If so it
shows a banner; pressing Update downloads the small update file (just the app's own code, a few
MB at most), unpacks it over the app folder and restarts the app. Your ladder and replays live
elsewhere and are not touched. No internet, no check, no problem."""

import io
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

from .core import VERSION, app_root, data_dir

REPO = "bd-kuro/KuroLadder"
API = os.environ.get("KL_UPDATE_API") or f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
ASSET = "KuroLadder_update.zip"
ALLOWED_HOSTS = ("https://github.com/", "https://objects.githubusercontent.com/", "https://release-assets.githubusercontent.com/")
# an update may only write here (never the Python runtime, never anywhere outside the app folder)
ALLOWED_TOP = ("app/", "maps/", "README.txt", "KuroLadder.bat", "KuroLadder (show errors).bat")

STATE = dict(current=VERSION, latest=None, available=False, notes="", size=0, url=None, checked=0, error=None,
             page=PAGE, busy=False)
_lock = threading.Lock()


def vtuple(v):
    out = []
    for part in str(v).lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out + [0] * (3 - len(out)))


def _get(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "KuroLadder/" + VERSION, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def check(force=False):
    """Ask GitHub for the newest release. Quietly does nothing if offline."""
    with _lock:
        if not force and time.time() - STATE["checked"] < 3 * 3600:
            return dict(STATE)
        STATE["checked"] = time.time()
    try:
        with _get(API) as r:
            rel = json.loads(r.read().decode("utf-8"))
        tag = rel.get("tag_name") or ""
        asset = next((a for a in rel.get("assets", []) if a.get("name") == ASSET), None)
        url = asset.get("browser_download_url") if asset else None
        test = os.environ.get("KL_UPDATE_API")
        ok_url = bool(url) and (url.startswith(ALLOWED_HOSTS) or (test and url.startswith(test.rsplit("/", 1)[0])))
        with _lock:
            STATE.update(latest=tag.lstrip("vV"), notes=(rel.get("body") or "").strip()[:1500], error=None,
                         size=(asset or {}).get("size", 0), url=url if ok_url else None,
                         available=bool(tag) and vtuple(tag) > vtuple(VERSION) and ok_url)
    except Exception as e:
        with _lock:
            STATE.update(error=str(e)[:200])
    return dict(STATE)


def status():
    with _lock:
        return dict(STATE)


def apply(restart=True):
    """Download the update, unpack it over the app folder, restart. Returns a status dict."""
    st = status()
    if not st.get("available") or not st.get("url"):
        raise ValueError("There is no update to install.")
    with _lock:
        if STATE["busy"]:
            raise ValueError("An update is already being installed.")
        STATE["busy"] = True
    try:
        with _get(st["url"], timeout=60) as r:
            data = r.read()
        if len(data) < 1000 or len(data) > 400 * 1024 * 1024:
            raise ValueError("The update file looks wrong (size).")
        z = zipfile.ZipFile(io.BytesIO(data))
        if z.testzip() is not None:
            raise ValueError("The update file is damaged. Try again.")
        root = os.path.realpath(app_root())
        names = [n for n in z.namelist() if not n.endswith("/")]
        if "app/kuroladder/core.py" not in names:
            raise ValueError("The update file is not a KuroLadder update.")
        for n in names:
            dest = os.path.realpath(os.path.join(root, n))
            if ".." in n.replace("\\", "/").split("/") or not n.startswith(ALLOWED_TOP) or not dest.startswith(root + os.sep):
                raise ValueError(f"The update file contains something it should not: {n}")
        # keep a copy of the code being replaced, in case the new version does not start
        backup = os.path.join(data_dir(), "previous_app.zip")
        try:
            with zipfile.ZipFile(backup, "w", zipfile.ZIP_DEFLATED) as bz:
                for dp, _dn, fn in os.walk(os.path.join(root, "app")):
                    if "__pycache__" in dp:
                        continue
                    for f in fn:
                        full = os.path.join(dp, f)
                        bz.write(full, os.path.relpath(full, root))
        except Exception:
            pass
        for n in names:
            dest = os.path.join(root, n)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            tmp = dest + ".kl_new"
            with open(tmp, "wb") as f:
                f.write(z.read(n))
            os.replace(tmp, dest)
        with _lock:
            STATE.update(available=False, installed=st["latest"])
        if restart:
            threading.Thread(target=_restart, daemon=True).start()
        return dict(ok=True, version=st["latest"], files=len(names))
    finally:
        with _lock:
            STATE["busy"] = False


def _restart():
    """Start the new version (it waits for this one to go away), then stop this one."""
    time.sleep(0.8)
    try:
        exe = sys.executable
        flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0        # DETACHED_PROCESS | NEW_PROCESS_GROUP
        port = []
        try:
            with open(os.path.join(data_dir(), "app.port")) as f:
                port = ["--port", f.read().strip()]
        except Exception:
            pass
        subprocess.Popen([exe, "-m", "kuroladder", "--restart"] + port, cwd=app_root(), creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    except Exception:
        pass
    time.sleep(0.4)
    os._exit(0)
