"""Narration voices — same line-up as Shelf Reader.

Voice ids (stored in settings as "voice"):
  kokoro:<id>        Kokoro natural voices, free, run on this PC (kokoro-onnx, one ~330 MB download)
  piper:<model id>   Piper voices in 30+ languages, free, each downloads once (~64 MB, via sherpa-onnx)
  openai:<voice>     Premium, your own API key (gpt-4o-mini-tts, follows the narrator style)
  elevenlabs:<id>    Premium, your own API key
  azure:<name>       Premium, your own key + region
  google:<name>      Premium, your own API key (Chirp 3 HD, Studio, Neural2)
  clone:<wav path>   Chatterbox voice cloning from a 10-20 s sample, free, on this PC (optional install)
  silent             No voice, timing only (fast previews)
Every engine writes a 16-bit mono WAV.
"""
import os
import re
import tarfile
import urllib.error
import urllib.request
import wave

import numpy as np
import requests

from . import speechtext
from .ffmpeg_util import ffmpeg_exe, run_quiet

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICE_DIR = os.path.join(APP_DIR, "voices")

# ---------------------------------------------------------------- catalogs
KOKORO_VOICES = [
    ("af_heart", "Heart", "en-US", "Female"), ("af_bella", "Bella", "en-US", "Female"),
    ("af_nicole", "Nicole", "en-US", "Female"), ("af_aoede", "Aoede", "en-US", "Female"),
    ("af_kore", "Kore", "en-US", "Female"), ("af_sarah", "Sarah", "en-US", "Female"),
    ("af_nova", "Nova", "en-US", "Female"), ("af_alloy", "Alloy", "en-US", "Female"),
    ("af_sky", "Sky", "en-US", "Female"), ("am_michael", "Michael", "en-US", "Male"),
    ("am_fenrir", "Fenrir", "en-US", "Male"), ("am_puck", "Puck", "en-US", "Male"),
    ("am_echo", "Echo", "en-US", "Male"), ("am_eric", "Eric", "en-US", "Male"), ("am_liam", "Liam", "en-US", "Male"),
    ("bf_emma", "Emma", "en-GB", "Female"), ("bf_isabella", "Isabella", "en-GB", "Female"),
    ("bf_alice", "Alice", "en-GB", "Female"), ("bf_lily", "Lily", "en-GB", "Female"),
    ("bm_george", "George", "en-GB", "Male"), ("bm_fable", "Fable", "en-GB", "Male"),
    ("bm_lewis", "Lewis", "en-GB", "Male"), ("bm_daniel", "Daniel", "en-GB", "Male"),
    ("af_jessica", "Jessica", "en-US", "Female"), ("af_river", "River", "en-US", "Female"),
    ("am_adam", "Adam", "en-US", "Male"), ("am_onyx", "Onyx", "en-US", "Male"), ("am_santa", "Santa", "en-US", "Male"),
    ("ef_dora", "Dora", "es", "Female"), ("em_alex", "Alex", "es", "Male"),
    ("ff_siwis", "Siwis", "fr-fr", "Female"), ("if_sara", "Sara", "it", "Female"),
    ("im_nicola", "Nicola", "it", "Male"), ("pf_dora", "Dora", "pt-br", "Female"),
    ("pm_alex", "Alex", "pt-br", "Male"), ("hf_alpha", "Alpha", "hi", "Female"), ("hm_omega", "Omega", "hi", "Male"),
    ("hf_beta", "Beta", "hi", "Female"), ("hm_psi", "Psi", "hi", "Male"),
    ("em_santa", "Santa", "es", "Male"), ("pm_santa", "Santa", "pt-br", "Male"),
]
KOKORO_LANG = {v[0]: v[2].lower() for v in KOKORO_VOICES}
# Language -> (first host voice, second host voice). Kokoro where it has the language, else Piper.
LANGUAGE_VOICES = {
    "English": ("kokoro:af_heart", "kokoro:am_michael"),
    "Spanish": ("kokoro:ef_dora", "kokoro:em_alex"),
    "French": ("kokoro:ff_siwis", "piper:vits-piper-fr_FR-siwis-medium"),
    "Italian": ("kokoro:if_sara", "kokoro:im_nicola"),
    "Portuguese": ("kokoro:pf_dora", "kokoro:pm_alex"),
    "Hindi": ("kokoro:hf_alpha", "kokoro:hm_omega"),
    "German": ("piper:vits-piper-de_DE-thorsten-medium", "piper:vits-piper-de_DE-thorsten-medium"),
    "Dutch": ("piper:vits-piper-nl_BE-nathalie-medium", "piper:vits-piper-nl_BE-nathalie-medium"),
    "Polish": ("piper:vits-piper-pl_PL-gosia-medium", "piper:vits-piper-pl_PL-darkman-medium"),
    "Russian": ("piper:vits-piper-ru_RU-irina-medium", "piper:vits-piper-ru_RU-dmitri-medium"),
    "Czech": ("piper:vits-piper-cs_CZ-jirka-medium", "piper:vits-piper-cs_CZ-jirka-medium"),
    "Swedish": ("piper:vits-piper-sv_SE-nst-medium", "piper:vits-piper-sv_SE-nst-medium"),
    "Turkish": ("piper:vits-piper-tr_TR-dfki-medium", "piper:vits-piper-tr_TR-dfki-medium"),
    "Chinese": ("piper:vits-piper-zh_CN-huayan-medium", "piper:vits-piper-zh_CN-huayan-medium"),
    "Danish": ("piper:vits-piper-da_DK-talesyntese-medium", "piper:vits-piper-da_DK-talesyntese-medium"),
    "Norwegian": ("piper:vits-piper-no_NO-talesyntese-medium", "piper:vits-piper-no_NO-talesyntese-medium"),
}
KOKORO_BEST = {"af_heart", "af_bella", "af_nicole", "bf_emma"}
KOKORO_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")

PIPER_BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
# (model id, label, file inside the archive)
PIPER_VOICES = [
    ("vits-piper-en_US-lessac-medium", "Lessac · English (US) · Female", "en_US-lessac-medium.onnx"),
    ("vits-piper-en_US-amy-medium", "Amy · English (US) · Female", "en_US-amy-medium.onnx"),
    ("vits-piper-en_US-ryan-medium", "Ryan · English (US) · Male", "en_US-ryan-medium.onnx"),
    ("vits-piper-en_US-joe-medium", "Joe · English (US) · Male", "en_US-joe-medium.onnx"),
    ("vits-piper-en_GB-alan-medium", "Alan · English (UK) · Male", "en_GB-alan-medium.onnx"),
    ("vits-piper-en_GB-jenny_dioco-medium", "Jenny · English (UK) · Female", "en_GB-jenny_dioco-medium.onnx"),
    ("vits-piper-en_US-kristin-medium", "Kristin · English (US) · Female", "en_US-kristin-medium.onnx"),
    ("vits-piper-en_US-hfc_female-medium", "HFC Female · English (US) · Female", "en_US-hfc_female-medium.onnx"),
    ("vits-piper-en_US-hfc_male-medium", "HFC Male · English (US) · Male", "en_US-hfc_male-medium.onnx"),
    ("vits-piper-en_US-norman-medium", "Norman · English (US) · Male", "en_US-norman-medium.onnx"),
    ("vits-piper-en_US-john-medium", "John · English (US) · Male", "en_US-john-medium.onnx"),
    ("vits-piper-en_US-bryce-medium", "Bryce · English (US) · Male", "en_US-bryce-medium.onnx"),
    ("vits-piper-en_GB-alba-medium", "Alba · English (UK) · Female", "en_GB-alba-medium.onnx"),
    ("vits-piper-en_GB-northern_english_male-medium", "Northern English · English (UK) · Male",
     "en_GB-northern_english_male-medium.onnx"),
    ("vits-piper-de_DE-thorsten-medium", "Thorsten · German · Male", "de_DE-thorsten-medium.onnx"),
    ("vits-piper-es_ES-davefx-medium", "Davefx · Spanish · Male", "es_ES-davefx-medium.onnx"),
    ("vits-piper-fr_FR-siwis-medium", "Siwis · French · Female", "fr_FR-siwis-medium.onnx"),
    ("vits-piper-it_IT-paola-medium", "Paola · Italian · Female", "it_IT-paola-medium.onnx"),
    ("vits-piper-pt_BR-faber-medium", "Faber · Portuguese (BR) · Male", "pt_BR-faber-medium.onnx"),
    ("vits-piper-nl_BE-nathalie-medium", "Nathalie · Dutch · Female", "nl_BE-nathalie-medium.onnx"),
    ("vits-piper-pl_PL-gosia-medium", "Gosia · Polish · Female", "pl_PL-gosia-medium.onnx"),
    ("vits-piper-ru_RU-irina-medium", "Irina · Russian · Female", "ru_RU-irina-medium.onnx"),
    ("vits-piper-ru_RU-dmitri-medium", "Dmitri · Russian · Male", "ru_RU-dmitri-medium.onnx"),
    ("vits-piper-cs_CZ-jirka-medium", "Jirka · Czech · Male", "cs_CZ-jirka-medium.onnx"),
    ("vits-piper-sv_SE-nst-medium", "NST · Swedish", "sv_SE-nst-medium.onnx"),
    ("vits-piper-tr_TR-dfki-medium", "DFKI · Turkish", "tr_TR-dfki-medium.onnx"),
    ("vits-piper-zh_CN-huayan-medium", "Huayan · Chinese · Female", "zh_CN-huayan-medium.onnx"),
    ("vits-piper-pl_PL-darkman-medium", "Darkman · Polish · Male", "pl_PL-darkman-medium.onnx"),
    ("vits-piper-da_DK-talesyntese-medium", "Talesyntese · Danish · Male", "da_DK-talesyntese-medium.onnx"),
    ("vits-piper-no_NO-talesyntese-medium", "Talesyntese · Norwegian · Male", "no_NO-talesyntese-medium.onnx"),
]
OPENAI_VOICES = ["alloy", "ash", "ballad", "cedar", "coral", "echo", "fable", "marin", "nova", "onyx", "sage",
                 "shimmer", "verse"]
CLOUD = {
    "openai": {"name": "OpenAI", "needs": ["key"], "link": "https://platform.openai.com/api-keys"},
    "elevenlabs": {"name": "ElevenLabs", "needs": ["key"], "link": "https://elevenlabs.io/app/settings/api-keys"},
    "azure": {"name": "Microsoft Azure", "needs": ["key", "region"],
              "link": "https://portal.azure.com/#create/Microsoft.CognitiveServicesSpeechServices"},
    "google": {"name": "Google Cloud", "needs": ["key"],
               "link": "https://console.cloud.google.com/apis/library/texttospeech.googleapis.com"},
}

# Narrator styles: pace, pauses, and how premium voices perform (mirrors Shelf Reader's reading styles,
# tuned for explainer videos).
STYLES = {
    "natural": dict(name="Natural", speed=1.0, pause=1.0,
                    openai="Narrate like a skilled explainer-video host: natural, warm and clear, with gentle "
                           "variation in pace and tone.", el=(0.5, 0.15), azure="narration-professional"),
    "documentary": dict(name="Documentary", speed=0.96, pause=1.2,
                        openai="Narrate like a calm, authoritative documentary narrator: rich, measured and "
                               "curious, with a small beat before key facts.", el=(0.65, 0.12),
                        azure="documentary-narration"),
    "lecture": dict(name="Nonfiction / lecture", speed=1.0, pause=1.1,
                    openai="Read like a clear, confident teacher: measured and articulate, engaged, lightly "
                           "emphasizing key ideas.", el=(0.65, 0.1), azure="narration-professional"),
    "youtuber": dict(name="Energetic YouTuber", speed=1.08, pause=0.8,
                     openai="Talk like an upbeat, friendly YouTuber explaining something cool: energetic, "
                            "conversational and expressive, with a smile in the voice.", el=(0.3, 0.5),
                     azure="cheerful"),
    "calm": dict(name="Calm / relaxing", speed=0.92, pause=1.35,
                 openai="Narrate softly and soothingly: unhurried, warm and gentle, with relaxed pauses.",
                 el=(0.75, 0.05), azure="narration-relaxed"),
    "suspense": dict(name="Suspense / mystery", speed=0.95, pause=1.4,
                     openai="Narrate like a gripping mystery or true-crime host: low, intimate and tense, slowing "
                            "down and pausing before each reveal.", el=(0.55, 0.35), azure="narration-professional"),
    "kids": dict(name="Children's / simple", speed=0.93, pause=1.25,
                 openai="Narrate for curious children: bright, warm and playful, very clear, with gentle "
                        "excitement and a smile in the voice.", el=(0.45, 0.4), azure="cheerful"),
    "dramatic": dict(name="Dramatic", speed=0.97, pause=1.3,
                     openai="Narrate like a dramatic storyteller: rich and resonant, with bold emotion and "
                            "weighty pauses before reveals.", el=(0.3, 0.55), azure="narration-professional"),
}


def style(name):
    return STYLES.get(name or "natural", STYLES["natural"])


def lang_label(code):
    return {"en-US": "English (US)", "en-GB": "English (UK)", "es": "Spanish", "fr-fr": "French",
            "it": "Italian", "pt-br": "Portuguese (BR)", "hi": "Hindi"}.get(code, code)


LANG_CODES = {"English": "en", "Spanish": "es", "French": "fr", "Italian": "it", "Portuguese": "pt", "Hindi": "hi",
              "German": "de", "Dutch": "nl", "Polish": "pl", "Russian": "ru", "Czech": "cs", "Swedish": "sv",
              "Turkish": "tr", "Chinese": "zh", "Danish": "da", "Norwegian": "no"}


def voice_lang(vid, settings=None):
    """Language code a voice speaks ("en", "es", …) — decides which reading rules apply."""
    kind, _, rest = (vid or "").partition(":")
    if kind == "kokoro":
        return KOKORO_LANG.get(parse_blend(rest)[0], "en")[:2]
    if kind == "piper":
        m = re.match(r"vits-piper-([a-z]{2})_", rest)
        return m.group(1) if m else "en"
    if kind in ("azure", "google"):
        return rest[:2].lower() or "en"
    return LANG_CODES.get((settings or {}).get("language", "English"), "en")


def parse_blend(v):
    """'af_heart+af_bella@0.3' -> ('af_heart', 'af_bella', 0.3); a plain id -> (id, None, 0)."""
    m = re.match(r"^([a-z]{2}_[a-z]+)\+([a-z]{2}_[a-z]+)@([0-9.]+)$", v or "")
    if not m:
        return v, None, 0.0
    return m.group(1), m.group(2), max(0.0, min(1.0, float(m.group(3))))


def blend_id(a, b, w):
    return f"kokoro:{a}+{b}@{round(float(w), 2)}"


def blend_label(a, b, w):
    na = next((n for v, n, _, _ in KOKORO_VOICES if v == a), a)
    nb = next((n for v, n, _, _ in KOKORO_VOICES if v == b), b)
    return f"Signature · {na} {round((1 - w) * 100)}% + {nb} {round(w * 100)}% · Kokoro blend"


def local_voice_choices():
    """(voice id, readable label) for the free on-PC voices."""
    out = [(f"kokoro:{vid}", f"{name} · {lang_label(lang)} · {g} · Kokoro{' ★' if vid in KOKORO_BEST else ''}")
           for vid, name, lang, g in KOKORO_VOICES]
    for mid, label, _ in PIPER_VOICES:
        mark = "" if piper_installed(mid) else "  (downloads ~64 MB)"
        out.append((f"piper:{mid}", f"{label} · Piper{mark}"))
    return out


def cloud_voice_choices(settings, provider, timeout=15):
    """Live voice list for a premium provider (needs its key)."""
    c = (settings.get("cloud") or {}).get(provider) or {}
    if not all(c.get(k) for k in CLOUD[provider]["needs"]):
        return []
    if provider == "openai":
        return [(f"openai:{v}", f"{v.title()} · OpenAI") for v in OPENAI_VOICES]
    if provider == "elevenlabs":
        r = requests.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": c["key"]}, timeout=timeout)
        r.raise_for_status()
        return [(f"elevenlabs:{v['voice_id']}",
                 f"{v['name']} · {(v.get('labels') or {}).get('accent', '')} {(v.get('labels') or {}).get('gender', '')}"
                 .strip() + " · ElevenLabs") for v in r.json().get("voices", [])]
    if provider == "azure":
        r = requests.get(f"https://{c['region']}.tts.speech.microsoft.com/cognitiveservices/voices/list",
                         headers={"Ocp-Apim-Subscription-Key": c["key"]}, timeout=timeout)
        r.raise_for_status()
        return [(f"azure:{v['ShortName']}", f"{v.get('LocalName') or v['DisplayName']} · {v['Locale']} · "
                                            f"{v.get('Gender', '')} · Azure")
                for v in r.json() if v["Locale"].lower().startswith("en-")]
    if provider == "google":
        r = requests.get("https://texttospeech.googleapis.com/v1/voices",
                         params={"languageCode": "en", "key": c["key"]}, timeout=timeout)
        r.raise_for_status()

        def rank(n):
            return 0 if "Chirp3-HD" in n else 1 if "Studio" in n else 2 if "Neural2" in n else 9
        vs = sorted([v for v in r.json().get("voices", []) if rank(v["name"]) < 9],
                    key=lambda v: (rank(v["name"]), v["name"]))
        return [(f"google:{v['name']}", f"{v['name']} · {v.get('ssmlGender', '').title()} · Google") for v in vs]
    return []


# ---------------------------------------------------------------- utils
def clean_for_speech(text):
    t = speechtext.clean(text).replace("&", " and ")
    return re.sub(r"\s+", " ", t).strip()


def reading_plan(text, lang, smart=True, pause_k=1.0, speed=1.0, max_chars=300, emphasis=True):
    """[(text, pause seconds after)] — narrator-style text with pauses that follow the punctuation (Shelf Reader's
    rules). smart=False: the old plain sentence split with an even short gap."""
    if smart:
        return speechtext.plan(text, lang, pause_k=pause_k, speed=speed, max_chars=max_chars, emphasis=emphasis)
    return [(x, 0.1, 1.0) for x in sentences(clean_for_speech(text), max_chars)]


def _simplify(text):
    """Plainer text for an engine that couldn't read a piece (odd symbols, quotes, dashes)."""
    s = re.sub(r"[\"“”‘’«»()\[\]{}*_#~^|<>]", " ", text)
    s = re.sub(r"[—–-]+", ", ", s)
    s = re.sub(r"[^\w\s.,!?;:']", " ", s)
    return re.sub(r"\s{2,}", " ", s).strip(" ,")


def _render(plan, gen, out_path, default_rate, log=None):
    """gen(text, speed factor) -> (float samples, rate). Joins every piece with its pause.
    A piece an engine can't read (it returns no audio and a sample rate of 0) is tried once more in plainer
    text and otherwise left out, instead of breaking the whole file."""
    parts, rate, lost = [], 0, []
    for text, gap, *rest in plan:
        k = rest[0] if rest else 1.0
        a, r = gen(text, k)
        a = np.asarray(a if a is not None else [], dtype=np.float32).flatten()
        if a.size == 0 or not r:
            plain = _simplify(text)
            if plain and plain != text:
                a, r = gen(plain, k)
                a = np.asarray(a if a is not None else [], dtype=np.float32).flatten()
        if a.size == 0 or not r:
            lost.append(text)
        else:
            rate = rate or int(r)
            parts.append(a)
        parts.append(None if not gap else gap)
    rate = rate or int(default_rate)
    if lost and log:
        log(f"  the voice couldn't read {len(lost)} bit(s) of text, left out: " + " | ".join(x[:40] for x in lost))
    audio = [p if not isinstance(p, float) else np.zeros(int(rate * max(0.0, p)), dtype=np.float32)
             for p in parts if p is not None]
    if lost and len(lost) == len(plan):
        raise RuntimeError("This voice produced no sound for this text. Try another voice, or check the text "
                           "for unusual characters.")
    if not audio:
        audio = [np.zeros(int(rate * 0.3), dtype=np.float32)]
    write_wav(out_path, np.concatenate(audio), rate)
    return out_path


def apply_pronunciations(text, table):
    """table: {"word": "how to say it"} — whole words, case-insensitive."""
    for word, say in (table or {}).items():
        word, say = str(word).strip(), str(say).strip()
        if word and say:
            text = re.sub(r"(?<![\w])" + re.escape(word) + r"(?![\w])", say, text, flags=re.I)
    return text


def parse_pronunciations(text):
    """'GIF = jif' lines -> dict."""
    out = {}
    for line in (text or "").splitlines():
        if "=" in line:
            a, b = line.split("=", 1)
            if a.strip() and b.strip():
                out[a.strip()] = b.strip()
    return out


def write_wav(path, audio, sr):
    if not sr or int(sr) <= 0:
        raise RuntimeError("The voice returned audio without a sample rate.")
    audio = np.clip(np.asarray(audio, dtype=np.float32).flatten(), -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes((audio * 32767).astype(np.int16).tobytes())


def wav_duration(path):
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def mp3_to_wav(data, out_path):
    tmp = out_path + ".src"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        run_quiet([ffmpeg_exe(), "-y", "-i", tmp, "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", out_path])
    finally:
        os.remove(tmp)


def sentences(text, max_chars=350):
    out = []
    for s in re.split(r"(?<=[.!?…])\s+", text):
        while len(s) > max_chars:
            cut = s.rfind(",", 0, max_chars)
            cut = cut if cut > 40 else max_chars
            out.append(s[:cut + 1])
            s = s[cut + 1:].strip()
        if s.strip():
            out.append(s.strip())
    return out


def _download(url, dest, log, label):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    log(f"Downloading {label}…")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, last = 0, -10
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            done += len(b)
            if total and done * 100 // total >= last + 10:
                last = done * 100 // total
                log(f"  {label}: {last}%")
    os.replace(tmp, dest)


def _onnx_providers(device):
    try:
        import onnxruntime as ort
        avail = ort.get_available_providers()
    except Exception:
        return ["CPUExecutionProvider"]
    if device != "cpu" and "CUDAExecutionProvider" in avail:
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


# ---------------------------------------------------------------- engines
class KokoroTTS:
    def __init__(self, voice, speed, device="auto", log=print, smart=True, pause_k=1.0, emphasis=True):
        self.voice, self.speed, self.device, self.log = voice, speed, device, log
        self.smart, self.pause_k, self.emphasis = smart, pause_k, emphasis
        self.k = None

    def _load(self):
        try:
            from kokoro_onnx import Kokoro
        except ImportError as e:
            raise RuntimeError("Kokoro isn't installed. Close the app and double-click 'Start Stick Explainer.bat' again.") from e
        d = os.path.join(VOICE_DIR, "kokoro")
        for f in KOKORO_FILES:
            if not os.path.isfile(os.path.join(d, f)):
                _download(KOKORO_BASE + f, os.path.join(d, f), self.log, "Kokoro " + f)
        model, voices = (os.path.join(d, f) for f in KOKORO_FILES)
        prov = _onnx_providers(self.device)
        try:
            import onnxruntime as ort
            self.k = Kokoro.from_session(ort.InferenceSession(model, providers=prov), voices)
            self.log(f"Kokoro loaded ({'GPU' if prov[0].startswith('CUDA') else 'CPU'})")
        except Exception:
            self.k = Kokoro(model, voices)
            self.log("Kokoro loaded (CPU)")

    def synth(self, text, out_path):
        if self.k is None:
            self._load()
        a, b, w = parse_blend(self.voice)
        lang = KOKORO_LANG.get(a, "en-gb" if a.startswith("b") else "en-us")
        voice = a
        if b and w > 0:
            try:  # a signature voice: mix the two voices' styles (Apache-2.0 voices, fine for monetized videos)
                voice = self.k.get_voice_style(a) * (1 - w) + self.k.get_voice_style(b) * w
            except Exception as e:
                self.log(f"Couldn't blend voices ({e}); using {a}")
        plan = reading_plan(text, lang[:2], self.smart, self.pause_k, self.speed, emphasis=self.emphasis)

        def gen(t, k=1.0):
            nonlocal voice
            sp = float(self.speed) * k
            try:
                return self.k.create(t, voice=voice, speed=sp, lang=lang)
            except TypeError:  # an older kokoro-onnx that only takes voice names
                voice = a
                return self.k.create(t, voice=a, speed=sp, lang=lang)
        return _render(plan, gen, out_path, 24000)


def piper_installed(mid):
    return os.path.isfile(os.path.join(VOICE_DIR, "piper", mid, ".done"))


class PiperTTS:
    def __init__(self, model_id, speed, log=print, smart=True, pause_k=1.0, emphasis=True):
        self.mid, self.speed, self.log = model_id, speed, log
        self.smart, self.pause_k, self.emphasis = smart, pause_k, emphasis
        self.tts = None

    def _load(self):
        try:
            import sherpa_onnx
        except ImportError as e:
            raise RuntimeError("Piper voices need sherpa-onnx. Close the app and double-click 'Start Stick Explainer.bat' again.") from e
        root = os.path.join(VOICE_DIR, "piper")
        d = os.path.join(root, self.mid)
        if not piper_installed(self.mid):
            arc = os.path.join(root, self.mid + ".tar.bz2")
            try:
                _download(PIPER_BASE + self.mid + ".tar.bz2", arc, self.log, "Piper voice " + self.mid)
            except urllib.error.HTTPError as e:
                raise RuntimeError(f"The Piper voice '{self.mid}' couldn't be downloaded (error {e.code}). "
                                   "Pick another voice in the Voice tab.") from e
            with tarfile.open(arc) as t:
                for m in t.getmembers():  # refuse odd paths
                    if m.name.startswith(("/", "..")) or ".." in m.name.split("/"):
                        raise RuntimeError("Unsafe path in voice archive")
                t.extractall(root)
            os.remove(arc)
            open(os.path.join(d, ".done"), "w").close()
        f = next((x[2] for x in PIPER_VOICES if x[0] == self.mid), None) or \
            next(x for x in os.listdir(d) if x.endswith(".onnx"))
        mc = sherpa_onnx.OfflineTtsModelConfig(vits=sherpa_onnx.OfflineTtsVitsModelConfig(
            model=os.path.join(d, f), lexicon="", tokens=os.path.join(d, "tokens.txt"),
            data_dir=os.path.join(d, "espeak-ng-data")), num_threads=4)
        self.tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=mc, max_num_sentences=1))

    def synth(self, text, out_path):
        if self.tts is None:
            self._load()
        plan = reading_plan(text, voice_lang("piper:" + self.mid), self.smart, self.pause_k, self.speed,
                            emphasis=self.emphasis)

        model_rate = int(getattr(self.tts, "sample_rate", 0) or 22050)

        def gen(t, k=1.0):
            a = self.tts.generate(t, sid=0, speed=float(self.speed) * k)
            samples = np.asarray(a.samples if a.samples is not None else [], dtype=np.float32)
            return samples, (a.sample_rate or (model_rate if samples.size else 0))
        return _render(plan, gen, out_path, model_rate, self.log)


class CloudTTS:
    def __init__(self, provider, voice, speed, style_key, settings, log=print):
        self.p, self.voice, self.speed, self.st, self.log = provider, voice, float(speed), style(style_key), log
        self.c = (settings.get("cloud") or {}).get(provider) or {}
        self.openai_extra = settings.get("openai_style", "")
        self.smart = settings.get("smart_reading", True)
        self.lang = voice_lang(f"{provider}:{voice}", settings)
        if not all(self.c.get(k) for k in CLOUD[provider]["needs"]):
            raise RuntimeError(f"Add your {CLOUD[provider]['name']} key in the Voice tab first.")

    def _post(self, url, **kw):
        r = requests.post(url, timeout=120, **kw)
        if r.status_code in (401, 403):
            raise RuntimeError(f"{CLOUD[self.p]['name']} rejected the API key: {r.text[:200]}")
        if not r.ok:
            raise RuntimeError(f"{CLOUD[self.p]['name']} error {r.status_code}: {r.text[:300]}")
        return r

    def synth(self, text, out_path):
        text = speechtext.normalize(text, self.lang) if self.smart else clean_for_speech(text)
        sp = self.speed
        if self.p == "openai":
            r = self._post("https://api.openai.com/v1/audio/speech",
                           headers={"Authorization": "Bearer " + self.c["key"]},
                           json={"model": self.c.get("model") or "gpt-4o-mini-tts", "voice": self.voice,
                                 "input": text[:4000], "response_format": "mp3",
                                 "instructions": self.openai_extra or self.st["openai"],
                                 "speed": max(0.25, min(4.0, sp))})
            data = r.content
        elif self.p == "elevenlabs":
            stab, sty = self.st["el"]
            r = self._post(f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice}?output_format=mp3_44100_128",
                           headers={"xi-api-key": self.c["key"], "Accept": "audio/mpeg"},
                           json={"text": text, "model_id": self.c.get("model") or "eleven_multilingual_v2",
                                 "voice_settings": {"stability": stab, "similarity_boost": 0.75, "style": sty,
                                                    "use_speaker_boost": True,
                                                    "speed": max(0.7, min(1.2, sp))}})
            data = r.content
        elif self.p == "azure":
            from xml.sax.saxutils import escape
            lang = "-".join(self.voice.split("-")[:2])
            pct = round((sp - 1) * 100)
            ssml = (f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
                    f'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="{lang}"><voice name="{escape(self.voice)}">'
                    f'<mstts:express-as style="{self.st["azure"]}"><prosody rate="{pct:+d}%">{escape(text)}'
                    f'</prosody></mstts:express-as></voice></speak>')
            r = self._post(f"https://{self.c['region']}.tts.speech.microsoft.com/cognitiveservices/v1",
                           headers={"Ocp-Apim-Subscription-Key": self.c["key"],
                                    "Content-Type": "application/ssml+xml",
                                    "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
                                    "User-Agent": "StickExplainer"}, data=ssml.encode("utf-8"))
            data = r.content
        elif self.p == "google":
            import base64
            lang = "-".join(self.voice.split("-")[:2])
            r = self._post("https://texttospeech.googleapis.com/v1/text:synthesize",
                           params={"key": self.c["key"]},
                           json={"input": {"text": text}, "voice": {"languageCode": lang, "name": self.voice},
                                 "audioConfig": {"audioEncoding": "MP3", "speakingRate": max(0.25, min(2.0, sp))}})
            data = base64.b64decode(r.json().get("audioContent", ""))
        else:
            raise RuntimeError("Unknown provider " + self.p)
        mp3_to_wav(data, out_path)
        return out_path


class ChatterboxTTS:
    """Clone any voice from a short, clean sample (10-20 s WAV/MP3)."""

    def __init__(self, sample, style_key, device="auto", log=print, smart=True, lang="en", emphasis=True):
        self.sample, self.log, self.smart, self.lang, self.emphasis = sample, log, smart, lang, emphasis
        self.pause_k = style(style_key)["pause"]
        stab, sty = style(style_key)["el"]
        self.exaggeration = 0.35 + sty * 0.6
        self.cfg = 0.3 + stab * 0.4
        self.device = device
        self.model = None

    def synth(self, text, out_path):
        if self.model is None:
            try:
                import torch
                from chatterbox.tts import ChatterboxTTS as CB
            except ImportError as e:
                raise RuntimeError("Voice cloning isn't installed. Run install_voice_clone.bat.") from e
            dev = "cuda" if self.device != "cpu" and torch.cuda.is_available() else "cpu"
            self.log(f"Loading Chatterbox voice cloning on {dev} (first time downloads ~2 GB)…")
            self.model = CB.from_pretrained(device=dev)
        kw = dict(exaggeration=self.exaggeration, cfg_weight=self.cfg)
        if self.sample and os.path.isfile(self.sample):
            kw["audio_prompt_path"] = self.sample
        plan = reading_plan(text, self.lang, self.smart, self.pause_k, 1.0, 280, emphasis=self.emphasis)
        return _render(plan, lambda t, k=1.0: (self.model.generate(t, **kw).squeeze().detach().cpu().numpy(), self.model.sr),
                       out_path, self.model.sr)


class MynahTTS:
    """Your own cloned voices from Mynah (it runs the voice engine; this just asks it to speak)."""

    def __init__(self, voice, style_key, speed=1.0, log=print, smart=True, lang="en", emphasis=True):
        from . import mynah_client
        self.mc, self.voice, self.log, self.smart, self.lang, self.emphasis = mynah_client, voice, log, smart, lang, emphasis
        self.pause_k = style(style_key)["pause"]
        _, sty = style(style_key)["el"]
        self.mstyle = mynah_client.style_for(0.35 + sty * 0.6)
        self.speed = float(speed)
        self.ready = False

    def synth(self, text, out_path):
        if not self.ready:
            self.mc.ensure_running(self.log)
            self.ready = True
        plan = reading_plan(text, self.lang, self.smart, self.pause_k, 1.0, 280, emphasis=self.emphasis)
        return _render(plan, lambda t, k=1.0: self.mc.speak(t, self.voice, self.mstyle, self.speed * k),
                       out_path, 24000, self.log)


def mynah_voice_choices():
    """Your Mynah voices (if Mynah is installed), for the voice list."""
    try:
        from . import mynah_client
        names = mynah_client.voices()
    except Exception:  # noqa: BLE001
        return []
    return [(f"mynah:{n}", f"{n} · Your voice · Mynah 🐦") for n in names]


class SilentTTS:
    def __init__(self, speed=1.0):
        self.wps = 2.5 * float(speed)

    def synth(self, text, out_path):
        write_wav(out_path, np.zeros(int(24000 * max(1.5, len(text.split()) / self.wps))), 24000)
        return out_path


def make_tts(settings, log=print):
    vid = settings.get("voice") or "kokoro:af_heart"
    st = settings.get("voice_style", "natural")
    speed = float(settings.get("tts_speed", 1.0)) * style(st)["speed"]
    smart, pk = settings.get("smart_reading", True), style(st)["pause"]
    emph = settings.get("emphasis", True)
    if emph and settings.get("smart_pacing", True):
        emph = "pace"
    kind, _, rest = vid.partition(":")
    if kind == "kokoro":
        return KokoroTTS(rest or "af_heart", speed, settings.get("device", "auto"), log, smart, pk, emph)
    if kind == "piper":
        return PiperTTS(rest, speed, log, smart, pk, emph)
    if kind in CLOUD:
        return CloudTTS(kind, rest, speed, st, settings, log)
    if kind == "mynah":
        return MynahTTS(rest, st, speed, log, smart, voice_lang(vid, settings), emph)
    if kind == "clone":
        return ChatterboxTTS(rest or settings.get("clone_sample", ""), st, settings.get("device", "auto"), log,
                             smart, voice_lang(vid, settings), emph)
    return SilentTTS(speed)


def preview(settings, text, out_path, log=print):
    """Short sample for the ▶ button."""
    return make_tts(settings, log).synth(text, out_path)
