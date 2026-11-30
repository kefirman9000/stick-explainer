"""Background music made by Studio Lab (github.com/kefirman9000/studio-lab), your own music generator.

Every video gets new, original music, so there's nothing to license and nothing for Content ID to match.
Stick Explainer runs Studio Lab's command line:
    <Studio Lab>\\runtime\\python\\python.exe studiolab.py generate --style lofi --mood chill ... --out <folder>
(the installer's own Python), or the Python you run Studio Lab with if it isn't installed with the installer.

Tracks are made to cover the whole video: one long track, or a few joined with crossfades for long videos, so
the music never stops and restarts.
"""
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import time
import wave

# label -> (style id, mood, energy, leave out the lead melody?)
PRESETS = {
    "lofi": ("Lo-fi chill", "lofi", "chill", 0.3, True),
    "ambient": ("Calm ambient", "ambient", "dreamy", 0.2, False),
    "cinematic": ("Cinematic documentary", "cinematic", "mysterious", 0.35, True),
    "piano": ("Soft piano", "film_piano", "melancholic", 0.25, False),
    "uplifting": ("Uplifting", "hopecore", "happy", 0.4, True),
    "downtempo": ("Downtempo", "downtempo", "chill", 0.3, True),
    "jazzhop": ("Jazz hop", "jazz_hop", "chill", 0.3, True),
    "synthwave": ("Retro synthwave", "synthwave", "dreamy", 0.35, True),
    "neoclassical": ("Neoclassical strings", "neoclassical", "romantic", 0.3, False),
    "bossa": ("Bossa nova", "bossa_nova", "chill", 0.3, True),
}
AUTO = "auto"
_TOPIC_HINTS = [  # words in the title/topic -> preset, for "Auto (fits the topic)"
    (("war", "battle", "empire", "ancient", "history", "medieval", "king", "queen", "revolution", "mystery",
      "unsolved", "disaster", "titanic", "pyramid"), "cinematic"),
    (("space", "planet", "galaxy", "universe", "star", "black hole", "ocean", "deep sea", "quantum", "brain",
      "sleep", "dream", "physics"), "ambient"),
    (("money", "invest", "business", "productivity", "habit", "career", "economy", "tech", "ai ", "startup",
      "success", "learn"), "uplifting"),
    (("art", "painting", "music", "poet", "love", "life of", "biography"), "neoclassical"),
    (("food", "travel", "coffee", "city", "culture"), "bossa"),
]
SECONDS_PER_LENGTH = 240.0  # roughly: --length 0.5 ran 131 s, 2.0 ran 464 s (lo-fi, 75 bpm)


def choose(preset, title=""):
    if preset != AUTO:
        return preset if preset in PRESETS else "lofi"
    t = f" {title.lower()} "
    for words, key in _TOPIC_HINTS:
        if any(w in t for w in words):
            return key
    return "lofi"


def candidates(custom=""):
    """Folders where Studio Lab may be (the one you chose first)."""
    home = os.path.expanduser("~")
    out = [custom] if custom else []
    la = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    out += [os.path.join(la, "Programs", "Studio Lab")]
    for base in ("Desktop", "Downloads", "Documents", ""):
        root = os.path.join(home, base) if base else home
        out += sorted(glob.glob(os.path.join(root, "studio-lab*"))) + sorted(glob.glob(os.path.join(root, "Studio Lab*")))
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # next to this app
    out += sorted(glob.glob(os.path.join(here, "studio-lab*")))
    return out


def find(custom=""):
    """The Studio Lab folder (with studiolab.py), or ''."""
    for d in candidates(custom):
        if d and os.path.isfile(os.path.join(d, "studiolab.py")):
            return os.path.abspath(d)
        if d and os.path.isdir(d):  # a zip unpacked one level deeper (studio-lab-main\studio-lab-main)
            inner = [x for x in glob.glob(os.path.join(d, "*", "studiolab.py"))]
            if inner:
                return os.path.dirname(os.path.abspath(inner[0]))
    return ""


def python_for(folder):
    """The Python that runs Studio Lab: its own (installer), its venv, or the system one."""
    for p in (os.path.join(folder, "runtime", "python", "python.exe"),
              os.path.join(folder, ".venv", "Scripts", "python.exe"), os.path.join(folder, "venv", "Scripts", "python.exe"),
              os.path.join(folder, ".venv", "bin", "python"), os.path.join(folder, "venv", "bin", "python")):
        if os.path.isfile(p):
            return [p]
    if sys.platform == "win32" and shutil.which("py"):
        return ["py", "-3"]
    for name in ("python", "python3"):
        if shutil.which(name):
            return [shutil.which(name)]
    return [sys.executable]


def _duration(path):
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def generate(folder, preset, seconds, out_dir, seed, log=print, cancel=None, timeout=1800):
    """One track (WAV) from Studio Lab. Returns its path."""
    label, style, mood, energy, no_lead = PRESETS[preset]
    length = max(0.3, min(2.0, seconds / SECONDS_PER_LENGTH))
    tmp = os.path.join(out_dir, f"_studiolab_{seed}")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    cmd = python_for(folder) + [os.path.join(folder, "studiolab.py"), "generate", "--style", style, "--mood", mood,
                                "--seed", str(seed), "--length", f"{length:.2f}", "--energy", str(energy),
                                "--ending", "fade", "--builds", "subtle", "--out", tmp, "--formats", "wav"]
    if no_lead:
        cmd += ["--mute", "lead"]  # the melody would fight the voice; chords, bass and drums stay
    log(f"Studio Lab: making {label.lower()} music (about {int(seconds // 60)}:{int(seconds % 60):02d})…")
    flags = 0x08000000 if sys.platform == "win32" else 0  # no console window
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.Popen(cmd, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", creationflags=flags, env=env)
    t0, tail = time.time(), []
    for line in p.stdout:
        tail = (tail + [line.rstrip()])[-15:]
        if cancel and cancel():
            p.kill()
            raise RuntimeError("stopped")
        if time.time() - t0 > timeout:
            p.kill()
            raise RuntimeError("Studio Lab took too long")
    p.wait()
    wavs = [w for w in glob.glob(os.path.join(tmp, "*.wav")) if "_stem" not in os.path.basename(w).lower()]
    if p.returncode != 0 or not wavs:
        raise RuntimeError("Studio Lab couldn't make the music:\n" + "\n".join(tail[-8:]))
    wav = max(wavs, key=os.path.getsize)
    log(f"  Studio Lab: {os.path.basename(wav)} ({_duration(wav):.0f}s, {time.time() - t0:.0f}s to make)")
    return wav


def music_for_video(folder, preset, total, out_dir, title="", log=print, cancel=None, max_tracks=4):
    """Music covering the whole video (cached in the project folder). Returns (wav path, credit line)."""
    from .ffmpeg_util import ffmpeg_exe, run_quiet
    key = choose(preset, title)
    seed = int(hashlib.sha1((title or "video").encode()).hexdigest()[:6], 16) % 100000
    need = total + 3
    dst = os.path.join(out_dir, f"music_studiolab_{key}_{seed}.wav")
    if os.path.isfile(dst) and _duration(dst) >= need - 0.5:
        return dst, credit(key)
    tracks, have = [], 0.0
    while have < need and len(tracks) < max_tracks:  # tracks run longer or shorter than asked: measure as we go
        left = need - have + (6 if tracks else 0)
        tracks.append(generate(folder, key, min(left + 8, 2.0 * SECONDS_PER_LENGTH), out_dir,
                               seed + len(tracks) * 101, log, cancel))
        have += _duration(tracks[-1]) - (6 if len(tracks) > 1 else 0)
    if len(tracks) == 1:
        shutil.copyfile(tracks[0], dst)
    else:  # join with 6 s crossfades
        ins = sum((["-i", t] for t in tracks), [])
        chain, last = [], "[0:a]"
        for k in range(1, len(tracks)):
            out = f"[x{k}]" if k < len(tracks) - 1 else "[out]"
            chain.append(f"{last}[{k}:a]acrossfade=d=6:c1=tri:c2=tri{out}")
            last = out
        run_quiet([ffmpeg_exe(), "-y", "-hide_banner"] + ins + ["-filter_complex", ";".join(chain), "-map", "[out]",
                                                              "-c:a", "pcm_s16le", dst])
    for t in tracks:
        shutil.rmtree(os.path.dirname(t), ignore_errors=True)
    got = _duration(dst)
    if got < need - 1:
        log(f"  the music is {got:.0f}s for a {total:.0f}s video — it will repeat once it ends")
    return dst, credit(key)


def credit(key):
    return f"Music: original {PRESETS[key][0].lower()} track made with Studio Lab"
