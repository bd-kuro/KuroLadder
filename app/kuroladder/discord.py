"""Discord Rich Presence ("Playing KuroLadder"). Runs in its own thread; if Discord isn't open or
the library is missing, it quietly does nothing and tries again later."""

import queue
import threading
import time

CLIENT_ID = "1580769056733139016"
# Pictures for the Discord status come straight from the public GitHub repository, so nothing has
# to be uploaded in the Discord developer portal.
ART = "https://raw.githubusercontent.com/bd-kuro/KuroLadder/main/app/kuroladder/web/"
LOGO = ART + "icon.png"


class Presence:
    def __init__(self):
        self.q = queue.Queue()
        self.enabled = True
        self.last = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def set(self, details, state, small=None, small_text=None, start=None):
        payload = (details, state, small, small_text, start)
        if payload == self.last:
            return
        self.last = payload
        self.q.put(payload)

    def clear(self):
        self.last = None
        self.q.put(None)

    def _run(self):
        rpc = None
        loop = None
        pending = None
        last_send = 0.0
        last_try = 0.0
        while True:
            try:
                item = self.q.get(timeout=5)
                pending = ("clear",) if item is None else item
                while not self.q.empty():           # only the newest state matters
                    item = self.q.get_nowait()
                    pending = ("clear",) if item is None else item
            except queue.Empty:
                pass
            if pending is None or not self.enabled:
                continue
            now = time.time()
            if now - last_send < 15:                # Discord allows an update every 15 s
                continue
            if rpc is None:
                if now - last_try < 30:
                    continue
                last_try = now
                try:
                    import asyncio
                    from pypresence import Presence as P
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    rpc = P(CLIENT_ID, loop=loop)
                    rpc.connect()
                except Exception:
                    rpc = None
                    continue
            try:
                if pending == ("clear",):
                    rpc.clear()
                else:
                    details, state, small, small_text, start = pending
                    kw = dict(details=details[:120] if details else None, state=state[:120] if state else None,
                              large_image=LOGO, large_text="KuroLadder")
                    if small:
                        kw.update(small_image=small, small_text=small_text or "")
                    if start:
                        kw["start"] = int(start)
                    rpc.update(**kw)
                last_send = time.time()
                pending = None
            except Exception:
                try:
                    rpc.close()
                except Exception:
                    pass
                rpc = None


SMALL_KEYS = {k: ART + "league_" + k + ".png" for k in
              ("bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster")}
