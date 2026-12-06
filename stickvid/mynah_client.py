"""Use your own cloned voices from Mynah (github.com/kefirman9000/mynah).

Mynah 1.3+ runs a small voice server on this PC (127.0.0.1:47830) while it's
open. If it isn't open, this starts it in the background (no window) and it
closes itself after 30 idle minutes. Nothing goes over the internet.
Standard library + numpy only.
"""

import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave

import numpy as np

BASE = "http://127.0.0.1:47830"
CLIENT = "Explainer app"
# Mynah's speaking styles, by how much emotion they add (exaggeration).
STYLES = {"Calm": 0.35, "Normal": 0.5, "Expressive": 0.75, "Very dramatic": 1.1}

_cache = {"t": 0.0, "status": None}


def _req(method, path, body=None, timeout=5.0, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={"X-Mynah-Client": CLIENT, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as resp:  # noqa: S310 - local only
        out = resp.read()
    return out if raw else json.loads(out or b"{}")


def status(max_age=5.0):
    """Mynah's status, or None when it isn't running. Cached for a few seconds."""
    now = time.time()
    if now - _cache["t"] < max_age:
        return _cache["status"]
    try:
        s = _req("GET", "/api/status", timeout=1.0)
        s = s if s.get("app") == "mynah" else None
    except Exception:  # noqa: BLE001
        s = None
    _cache.update(t=now, status=s)
    return s


def find_dir():
    """Mynah's folder: MYNAH_DIR, or the usual places (Documents, Downloads, Desktop)."""
    env = os.environ.get("MYNAH_DIR")
    if env and _is_mynah(env):
        return env
    home = os.path.expanduser("~")
    roots = [os.path.join(home, d) for d in ("Documents", "Downloads", "Desktop",
                                             os.path.join("OneDrive", "Documents"), os.path.join("OneDrive", "Desktop"))] + [home]
    best, best_v = None, ()
    for r in roots:
        try:
            names = os.listdir(r)
        except OSError:
            continue
        for n in names:
            d = os.path.join(r, n)
            cands = [d]
            if "mynah" in n.lower() and os.path.isdir(d):
                try:
                    cands += [os.path.join(d, x) for x in os.listdir(d)]
                except OSError:
                    pass
            for c in cands:
                if _is_mynah(c):
                    v = _version(c)
                    if best is None or v > best_v:
                        best, best_v = c, v
    return best


def _is_mynah(d):
    return all(os.path.isfile(os.path.join(d, f)) for f in ("launch.py", "engine.py", "VERSION"))


def _version(d):
    try:
        with open(os.path.join(d, "VERSION"), encoding="utf-8") as f:
            return tuple(int(x) for x in f.read().strip().split(".")[:3])
    except (OSError, ValueError):
        return ()


def voices():
    """Your saved voice names: from the running Mynah, or straight from its folder."""
    s = status()
    if s:
        return list(s.get("voices") or [])
    d = find_dir()
    if not d:
        return []
    vd = os.path.join(d, "voices")
    try:
        return sorted(n for n in os.listdir(vd) if os.path.isfile(os.path.join(vd, n, "reference.wav")))
    except OSError:
        return []


def start(cpu=False):
    """Start Mynah's voice server with no window. Returns False if it can't."""
    d = find_dir()
    if not d or not os.path.isfile(os.path.join(d, "voiceserver.py")):
        return False
    py = os.path.join(d, ".venv", "Scripts", "pythonw.exe") if os.name == "nt" else os.path.join(d, ".venv", "bin", "python")
    if not os.path.isfile(py):
        return False
    args = [py, "launch.py", "--server", "--idle-exit", "1800"] + (["--cpu"] if cpu else [])
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    subprocess.Popen(args, cwd=d, creationflags=flags, close_fds=True,  # noqa: S603
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def ensure_running(log=print, wait=240):
    """Make sure Mynah is up and its voice engine is loaded."""
    s = status(0)
    if s and s.get("ready"):
        return True
    if not s:
        d = find_dir()
        if not d:
            raise RuntimeError("Mynah isn't installed (looked in Documents, Downloads and Desktop). "
                               "Get it from github.com/kefirman9000/mynah, or set MYNAH_DIR to its folder.")
        if not os.path.isfile(os.path.join(d, "voiceserver.py")):
            raise RuntimeError("Your Mynah is too old to share its voices. Run update.bat in its folder (needs 1.3+).")
        if not start():
            raise RuntimeError("Mynah's setup isn't finished. Open Mynah once with Start Mynah.bat.")
        log("Starting Mynah's voice engine in the background…")
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(1.0)
        s = status(0)
        if s and s.get("ready"):
            return True
    raise RuntimeError("Mynah didn't start in time. Open Mynah itself to see what's wrong.")


def style_for(exaggeration):
    """The Mynah style closest to an emotion amount (0.25-1.2)."""
    return min(STYLES, key=lambda k: abs(STYLES[k] - float(exaggeration)))


def speak(text, voice, style="Normal", speed=1.0, timeout=600):
    """Say text in one of your voices. Returns (float32 samples, sample rate)."""
    body = {"text": text, "voice": voice, "style": style, "speed": max(0.5, min(2.0, float(speed)))}
    try:
        data = _req("POST", "/api/speak", body, timeout=timeout, raw=True)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error")
        except Exception:  # noqa: BLE001
            msg = None
        raise RuntimeError("Mynah: " + (msg or str(e))) from None
    except urllib.error.URLError:
        raise RuntimeError("Mynah stopped answering. Is it still open?") from None
    with wave.open(io.BytesIO(data), "rb") as w:
        sr, n, width = w.getframerate(), w.getnframes(), w.getsampwidth()
        raw = w.readframes(n)
    if width != 2:
        raise RuntimeError("Mynah sent audio in an unexpected format.")
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0, sr


if __name__ == "__main__":  # quick check: python mynah_client.py "Hello there" VoiceName
    print("status:", status(0))
    print("folder:", find_dir())
    print("voices:", voices())
    if len(sys.argv) > 2:
        ensure_running()
        a, sr = speak(sys.argv[1], sys.argv[2])
        print(f"got {len(a) / sr:.1f}s of audio at {sr} Hz")
