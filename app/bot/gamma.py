"""Screen gamma for the player's game.

StarCraft II only applies its own gamma slider in true fullscreen. In windowed and windowed
fullscreen it is ignored, which is why those modes look dimmer. For those two modes KuroLadder
sets the gamma of the monitor the game is on while the game is open, and puts the monitor back
exactly as it was when the game closes. If the app or the PC dies in between, the saved original
is put back the next time KuroLadder starts or runs a game."""

import base64
import json
import os
import sys

GAMMA_MIN, GAMMA_MAX = 0.5, 2.8


def clamp_gamma(g):
    try:
        g = float(g)
    except (TypeError, ValueError):
        return 1.0
    return max(GAMMA_MIN, min(GAMMA_MAX, g))


def build_ramp(g):
    """256 steps x 3 colours, 16-bit. gamma 1.0 = no change, above 1 = brighter mid-tones."""
    g = clamp_gamma(g)
    one = [min(65535, max(0, int(round(((i / 255.0) ** (1.0 / g)) * 65535)))) for i in range(256)]
    return one * 3


def _api():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
    gdi32.CreateDCW.restype = wintypes.HDC
    gdi32.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.GetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
    gdi32.SetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
    return ctypes, user32, gdi32, MONITORINFOEXW


def monitor_of(hwnd):
    """Device name of the monitor a window is on, e.g. \\\\.\\DISPLAY1 (the main one if unknown)."""
    ctypes, user32, _gdi32, MONITORINFOEXW = _api()
    mon = user32.MonitorFromWindow(hwnd or 0, 1)          # 1 = primary monitor when there is no window
    info = MONITORINFOEXW()
    info.cbSize = ctypes.sizeof(MONITORINFOEXW)
    if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        return info.szDevice
    return "DISPLAY"


def _set(device, values):
    ctypes, _user32, gdi32, _m = _api()
    dc = gdi32.CreateDCW(device, None, None, None)
    if not dc:
        return False
    try:
        arr = (ctypes.c_ushort * 768)(*values)
        return bool(gdi32.SetDeviceGammaRamp(dc, ctypes.byref(arr)))
    finally:
        gdi32.DeleteDC(dc)


def _get(device):
    ctypes, _user32, gdi32, _m = _api()
    dc = gdi32.CreateDCW(device, None, None, None)
    if not dc:
        return None
    try:
        arr = (ctypes.c_ushort * 768)()
        if not gdi32.GetDeviceGammaRamp(dc, ctypes.byref(arr)):
            return None
        return list(arr)
    finally:
        gdi32.DeleteDC(dc)


def apply(hwnd, g, save_path):
    """Set the gamma of the window's monitor. The original is saved to save_path first (and never
    overwritten by a second call), so restore() can always put it back. Returns a short report."""
    if sys.platform != "win32":
        return dict(ok=False, why="not Windows")
    try:
        device = monitor_of(hwnd)
        if not os.path.isfile(save_path):
            old = _get(device)
            if old is None:
                return dict(ok=False, why="could not read the monitor's current gamma")
            raw = b"".join(int(v).to_bytes(2, "little") for v in old)
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(dict(device=device, ramp=base64.b64encode(raw).decode("ascii")), f)
        ok = _set(device, build_ramp(g))
        return dict(ok=ok, device=device, gamma=round(clamp_gamma(g), 3),
                    why="" if ok else "Windows refused that gamma (too far from normal, or the display driver blocks it)")
    except Exception as e:
        return dict(ok=False, why=repr(e))


def restore(save_path):
    """Put the monitor back the way it was. Safe to call when nothing was changed."""
    if sys.platform != "win32" or not save_path or not os.path.isfile(save_path):
        return False
    ok = False
    try:
        with open(save_path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        raw = base64.b64decode(saved["ramp"])
        values = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
        if len(values) == 768:
            ok = _set(saved.get("device") or "DISPLAY", values)
    except Exception:
        ok = False
    try:
        os.remove(save_path)
    except Exception:
        pass
    return ok
