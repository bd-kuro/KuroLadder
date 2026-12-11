"""Updates. On start the app asks GitHub whether a newer KuroLadder is out. If so it
shows a banner; pressing Update downloads the small update file (just the app's own code, a few
MB at most), unpacks it over the app folder and restarts the app. Your ladder and replays live
elsewhere and are not touched. No internet, no check, no problem."""

import hashlib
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
# The repository holds version.json (newest version, notes, size and checksum of the update file)
# and the update file itself. KL_UPDATE_API points somewhere else for testing.
BASE = f"https://raw.githubusercontent.com/{REPO}/main/"
API = os.environ.get("KL_UPDATE_API") or BASE + "version.json"
PAGE = f"https://github.com/{REPO}"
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
    req = urllib.request.Request(url, headers={"User-Agent": "KuroLadder/" + VERSION, "Cache-Control": "no-cache"})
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
        tag = str(rel.get("version") or "")
        name = str(rel.get("file") or "")
        ok_name = bool(name) and ".." not in name and not name.startswith("/") and ":" not in name
        url = API.rsplit("/", 1)[0] + "/" + name if ok_name else None
        with _lock:
            STATE.update(latest=tag.lstrip("vV"), notes=str(rel.get("notes") or "").strip()[:1500], error=None,
                         size=int(rel.get("size") or 0), url=url, sha256=str(rel.get("sha256") or "").lower(),
                         available=bool(tag) and vtuple(tag) > vtuple(VERSION) and bool(url))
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
        if not st.get("sha256") or hashlib.sha256(data).hexdigest() != st["sha256"]:
            raise ValueError("The update file does not match its checksum. Try again in a few minutes.")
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
