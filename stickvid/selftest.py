"""'Check my setup': every moving part checked in plain English, a 20-second test video,
and a diagnostics report that can be pasted into a chat for help."""
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time

from .ffmpeg_util import ffmpeg_exe, nvenc_available, CREATE_NO_WINDOW
from . import updater

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REINSTALL = "Close the app and double-click 'Start Stick Explainer.bat' again — it installs what's missing."

REQUIRED = [("PIL", "Pillow (drawing)"), ("numpy", "numpy (audio maths)"), ("requests", "requests (internet)"),
            ("imageio_ffmpeg", "imageio-ffmpeg (video tool)")]
OPTIONAL = [("kokoro_onnx", "Kokoro voices"), ("onnxruntime", "ONNX runtime (voices)"),
            ("sherpa_onnx", "Piper voices"), ("googleapiclient", "YouTube upload"),
            ("google_auth_oauthlib", "YouTube sign-in")]


def _r(name, status, detail="", fix=""):
    return {"name": name, "status": status, "detail": detail, "fix": fix}


def _run(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return -1, str(e)


# ---------------------------------------------------------------- individual checks
def check_python(s):
    v = sys.version_info
    ok = (3, 10) <= v[:2] <= (3, 13)
    return _r("Python", "ok" if ok else "warn", f"{v.major}.{v.minor}.{v.micro}",
              "" if ok else "Python 3.10-3.13 works best (some voice packages don't support newer versions yet).")


def check_packages(s):
    out = []
    for mod, label in REQUIRED + OPTIONAL:
        try:
            m = importlib.import_module(mod)
            out.append(_r(label, "ok", getattr(m, "__version__", "installed")))
        except Exception as e:
            req = (mod, label) in REQUIRED
            out.append(_r(label, "fail" if req else "warn", f"not available ({e.__class__.__name__})", REINSTALL))
    return out


def check_ffmpeg(s):
    out = []
    try:
        exe = ffmpeg_exe()
    except Exception as e:
        return [_r("ffmpeg (video tool)", "fail", str(e), REINSTALL)]
    code, text = _run([exe, "-hide_banner", "-version"])
    out.append(_r("ffmpeg (video tool)", "ok" if code == 0 else "fail", (text.splitlines() or ["?"])[0][:80],
                  "" if code == 0 else REINSTALL))
    nv = nvenc_available()
    out.append(_r("NVIDIA video encoder", "ok" if nv else "warn",
                  "available — fast encoding" if nv else "not available — using the CPU (slower)",
                  "" if nv else "Update the NVIDIA driver (GeForce Experience / nvidia.com/drivers)."))
    code, text = _run([exe, "-hide_banner", "-filters"])
    has_subs = " subtitles " in text
    out.append(_r("Subtitle support in ffmpeg", "ok" if has_subs else "warn",
                  "yes" if has_subs else "missing — Shorts captions and burned-in subtitles are skipped",
                  "" if has_subs else "Put a full ffmpeg build at tools\\ffmpeg.exe (e.g. from gyan.dev)."))
    return out


def check_gpu(s):
    code, text = _run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.used",
                       "--format=csv,noheader"])
    if code != 0:
        return _r("Graphics card", "warn", "nvidia-smi not found", "Fine without NVIDIA; voices and encoding use "
                                                                     "the CPU instead.")
    return _r("Graphics card", "ok", text.strip().splitlines()[0][:100])


def check_fonts(s):
    from .fonts import FONT_FAMILIES, _candidates
    fam = s.get("font", "Hand (Segoe Print)")
    for p in _candidates(fam, False):
        if os.path.isfile(p):
            hand = any(n in os.path.basename(p).lower() for n in ("segoepr", "comic")) or \
                os.path.dirname(p).endswith("fonts")
            return _r("Slide font", "ok" if hand or fam.startswith(("Clean", "Arial")) else "warn",
                      os.path.basename(p), "" if hand else "Drop a handwriting .ttf into the fonts folder.")
    return _r("Slide font", "warn", "using the basic built-in font", "Drop a .ttf font into the fonts folder.")


def check_disk(s):
    free = shutil.disk_usage(APP_DIR).free / 1e9
    st = "ok" if free >= 10 else "warn" if free >= 3 else "fail"
    return _r("Free disk space", st, f"{free:.0f} GB free",
              "" if st == "ok" else "Long videos and their frames need several GB; free some space.")


def check_write(s):
    d = os.path.join(APP_DIR, "projects")
    try:
        os.makedirs(d, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=d, delete=True) as f:
            f.write(b"ok")
        return _r("Can save projects", "ok", d)
    except Exception as e:
        return _r("Can save projects", "fail", str(e)[:100],
                  "Move the app folder somewhere you own, like Documents or the Desktop (not Program Files).")


def check_internet(s):
    import requests
    try:
        requests.get("https://en.wikipedia.org/w/api.php?action=query&format=json", timeout=8).raise_for_status()
        return _r("Internet", "ok", "Wikipedia reachable")
    except Exception as e:
        return _r("Internet", "warn", f"no connection ({e.__class__.__name__})",
                  "Topics still work offline, but links, real pictures and voice downloads need internet.")


def check_ollama(s, log):
    from .services import OllamaService
    from .script_gen import Ollama
    url = s.get("ollama_url", "http://localhost:11434")
    svc = OllamaService(url)
    if not svc.running():
        if not svc.exe():
            return [_r("Ollama (AI writer)", "fail", "not installed",
                       "Run 'Start Stick Explainer.bat' and say Y to installing Ollama, or get it from ollama.com.")]
        try:
            svc.start(log)
        except Exception as e:
            return [_r("Ollama (AI writer)", "fail", f"installed but won't start: {e}",
                       "Open Ollama from the Start menu, then run the check again.")]
    try:
        models = [m for m in Ollama(url).list_models() if "embed" not in m]
    except Exception as e:
        return [_r("Ollama (AI writer)", "fail", str(e)[:100], "Restart Ollama and try again.")]
    out = [_r("Ollama (AI writer)", "ok", "running")]
    if models:
        out.append(_r("AI writer model", "ok", ", ".join(models[:4]) + ("…" if len(models) > 4 else "")))
    else:
        out.append(_r("AI writer model", "warn", "none downloaded yet",
                      "Nothing to do: the first video downloads one automatically (about 4.7 GB)."))
        return out
    t0 = time.time()
    try:
        llm = Ollama(url)
        llm.auto_model(s.get("ollama_model", ""), log=log)
        llm.chat_json("Reply with JSON only.", 'Return {"ok": true}', retries=2, log=log)
        out.append(_r("AI writer test", "ok", f"{llm.model} answered in {time.time() - t0:.0f}s"))
    except Exception as e:
        out.append(_r("AI writer test", "fail", str(e)[:120], "Try a different model in the Script tab."))
    return out


def check_voice(s, log, out_wav):
    from .tts import make_tts, wav_duration
    vid = s.get("voice", "kokoro:af_heart")
    if vid == "silent":
        return _r("Voice", "warn", "Silent is selected", "Pick a voice on the Easy or Voice tab."), None
    t0 = time.time()
    try:
        make_tts(s, log).synth("Hello! This is a quick voice test for your stick figure videos.", out_wav)
        d = wav_duration(out_wav)
        took = time.time() - t0
        return _r("Voice", "ok", f"{vid} — {d:.1f}s of speech made in {took:.0f}s"), out_wav
    except Exception as e:
        fix = REINSTALL
        if vid.split(":")[0] in ("openai", "elevenlabs", "azure", "google"):
            fix = "Check the API key for that provider in the Voice tab."
        elif vid.startswith("clone"):
            fix = "Run install_voice_clone.bat, or pick a Kokoro voice."
        return _r("Voice", "fail", f"{vid}: {str(e)[:140]}", fix), None


def check_comfy(s):
    used = s.get("image_mode", "code") != "code" or s.get("wan_mode", "off") != "off" or s.get("comfy_dir")
    if not used:
        return [_r("ComfyUI", "skip", "not used (pictures are drawn by the app)")]
    from .services import ComfyService
    svc = ComfyService(s.get("comfy_url", "http://127.0.0.1:8188"), s.get("comfy_dir", ""))
    out = [_r("ComfyUI", "ok" if svc.running() else "warn", "running" if svc.running() else "not running",
              "" if svc.running() else "Press ▶ Start next to ComfyUI in the bar at the top.")]
    for key, label in (("comfy_workflow", "ComfyUI picture workflow"), ("wan_workflow", "ComfyUI video workflow")):
        p = s.get(key)
        if not p:
            continue
        try:
            wf = json.load(open(p, encoding="utf-8"))
            text = json.dumps(wf)
            bad = "nodes" in wf and "links" in wf
            need = "{{IMAGE}}" if key == "wan_workflow" else "{{PROMPT}}"
            ok = not bad and need in text
            out.append(_r(label, "ok" if ok else "fail", os.path.basename(p),
                          "" if ok else ("Export it with Workflow > Export (API)." if bad else
                                         f"Type {need} into the right box before exporting.")))
        except Exception as e:
            out.append(_r(label, "fail", f"can't read: {e}", "Pick the file again in the Look tab."))
    return out


def check_youtube(s):
    from . import youtube
    try:
        importlib.import_module("googleapiclient")
    except Exception:
        return _r("YouTube", "skip", "upload libraries not installed", REINSTALL)
    if not youtube.connected():
        return _r("YouTube", "skip", "not connected (only needed for uploads)")
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        creds = Credentials.from_authorized_user_file(youtube.TOKEN)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        missing = not creds.has_scopes(youtube.SCOPES)
        return _r("YouTube", "warn" if missing else "ok", "connected" + (" (needs analytics permission)" if missing
                                                                        else ""),
                  "Press Connect in the Render tab once more." if missing else "")
    except Exception as e:
        return _r("YouTube", "warn", f"sign-in expired ({e.__class__.__name__})", "Press Connect in the Render tab.")


def test_render(s, log, voice_ok, out_dir, cancel=None):
    from .pipeline import render_project
    proj = {"title": "Setup test", "speakers": ["Narrator"], "slides": [
        {"section": "Test", "speaker": "Narrator", "caption": "Your setup works!",
         "narration": "Hello! If you can see and hear this, your setup works.",
         "figures": [{"pose": "wave", "expression": "happy", "above": "lightbulb"}],
         "props": [{"name": "chart", "type": "bar", "title": "Speed", "data": [{"label": "Before", "value": 3},
                                                                              {"label": "Now", "value": 9}]}]},
        {"section": "Test", "speaker": "Narrator", "caption": "Ready to make videos",
         "narration": "Everything is ready. Go make something great.",
         "figures": [{"pose": "cheer", "expression": "laugh"}], "props": [{"name": "trophy", "position": "right"}]}]}
    settings = dict(s, make_shorts=False, make_thumbnail=True, intro=False, outro=False, wan_mode="off",
                    image_mode="code", real_pictures=False, music_path="builtin:calm_pad")
    if not voice_ok:
        settings["voice"] = "silent"
    t0 = time.time()
    try:
        r = render_project(proj, settings, out_dir, log=log, cancel=cancel)
        return _r("Test video", "ok", f"{r['duration']:.0f}s video made in {time.time() - t0:.0f}s"), r["video"]
    except Exception as e:
        return _r("Test video", "fail", str(e)[-300:], "Copy the diagnostics and send them for help."), None


# ---------------------------------------------------------------- runner
def run_all(s, log=print, on_result=None, cancel=None):
    """Runs every check; calls on_result(result) as each one finishes. Returns (results, test video path)."""
    results = []

    def add(r):
        for x in (r if isinstance(r, list) else [r]):
            results.append(x)
            if on_result:
                on_result(x)
    out_dir = os.path.join(APP_DIR, "projects", "_setup_test")
    os.makedirs(out_dir, exist_ok=True)
    for fn in (check_python, check_packages, check_ffmpeg, check_gpu, check_fonts, check_disk, check_write,
               check_internet):
        if cancel and cancel():
            return results, None
        try:
            add(fn(s))
        except Exception as e:
            add(_r(fn.__name__.replace("check_", "").title(), "fail", str(e)[:120]))
    add(check_ollama(s, log))
    vr, wav = check_voice(s, log, os.path.join(out_dir, "voice_test.wav"))
    add(vr)
    add(check_comfy(s))
    add(check_youtube(s))
    video = None
    if not (cancel and cancel()):
        tr, video = test_render(s, log, vr["status"] == "ok", out_dir, cancel)
        add(tr)
    return results, video


def diagnostics(s, results, log_tail=""):
    secret_keys = {"cloud", "yt_client_secret", "cloud_voice_cache", "channel_lessons"}
    safe = {k: v for k, v in s.items() if k not in secret_keys and "key" not in k.lower()}
    code, gpu = _run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"])
    lines = ["Stick Explainer diagnostics",
             f"version: {updater.local_version().get('commit', '')[:7] or 'dev'}",
             f"system: {platform.platform()}  python {platform.python_version()}",
             f"gpu: {gpu.strip() if code == 0 else 'n/a'}", ""]
    icon = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL", "skip": "SKIP"}
    for r in results:
        lines.append(f"[{icon.get(r['status'], r['status'])}] {r['name']}: {r['detail']}"
                     + (f"  -> {r['fix']}" if r.get("fix") and r["status"] in ("warn", "fail") else ""))
    lines += ["", "settings (no keys):", json.dumps({k: safe[k] for k in sorted(safe)}, default=str)[:3000]]
    if log_tail:
        lines += ["", "recent log:", log_tail[-4000:]]
    return "\n".join(lines)
