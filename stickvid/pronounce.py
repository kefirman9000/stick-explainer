"""Mispronunciation catcher: a speech-to-text model (Whisper, run locally by faster-whisper) listens to each
slide's recorded voice, and words that came out as something clearly different from the script are flagged —
usually names, places and unusual terms. Fix them once in the pronunciation list (Voice tab).

Whisper can mishear too, so only clear differences on longer or capitalised words are flagged, and spelling
variants of the same sound ("Galileo" / "Galilao") are ignored.
"""
import difflib
import importlib.util
import re
import subprocess
import sys

from . import speechtext

COMMON = set("""about above after again against almost along also although always among another around
because become before being below between both bring called could different during each either enough every
example first following found given great having however important instead itself later least little might
never number often other others people perhaps place point quite rather really right second should since
small something sometimes still their them themselves there these thing things think third those though
three through today together under until usually various video where whether which while whole within without
world would years""".split())


def available():
    return importlib.util.find_spec("faster_whisper") is not None


def install(log=print):
    """pip install faster-whisper into the app's own Python (about 100 MB; the model downloads on first use)."""
    log("Installing the pronunciation checker (faster-whisper)…")
    flags = 0x08000000 if sys.platform == "win32" else 0
    r = subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install",
                        "faster-whisper>=1.0", "truststore"], capture_output=True, text=True, creationflags=flags)
    if r.returncode != 0:
        raise RuntimeError("Couldn't install faster-whisper:\n" + (r.stderr or r.stdout)[-800:])
    importlib.invalidate_caches()
    log("Pronunciation checker installed.")
    return True


class Listener:
    """Loads Whisper once; .hear(wav, lang) -> text."""

    def __init__(self, size="small", lang="en", device="auto", log=print):
        try:  # the model download uses another web library: make it trust Windows' certificates too
            import truststore
            truststore.inject_into_ssl()
        except Exception:
            pass
        from faster_whisper import WhisperModel
        name = f"{size}.en" if lang == "en" and size in ("tiny", "base", "small", "medium") else size
        self.lang = lang
        last = None
        for dev, ct in ([("cuda", "float16"), ("cpu", "int8")] if device in ("auto", "cuda") else [("cpu", "int8")]):
            try:
                log(f"Loading the pronunciation checker (Whisper {name}, {dev})… first time downloads it")
                self.model = WhisperModel(name, device=dev, compute_type=ct)
                return
            except Exception as e:
                last = e
        raise RuntimeError(f"Couldn't load Whisper: {last}")

    def hear(self, wav):
        segs, _ = self.model.transcribe(wav, language=self.lang, beam_size=5, vad_filter=False,
                                        condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs)


def _words(text, lang, starts=None):
    """Words of the text as it is spoken; starts (a set) gets the indexes of sentence-first words."""
    t = speechtext.normalize(text or "", lang)
    out, new = [], True
    for tok in re.findall(r"[A-Za-zÀ-ÿ']+|[.!?]", t):
        if tok in ".!?":
            new = True
            continue
        if new and starts is not None:
            starts.add(len(out))
        new = False
        out.append(tok)
    return out


def _key(w):
    return re.sub(r"[^a-zà-ÿ]", "", w.lower())


def _interesting(word, first):
    k = _key(word)
    if len(k) < 4 or k in COMMON:
        return False
    return word[:1].isupper() or len(k) >= 6 or first


def sound(k):
    """A rough sound-alike key, so 'Kokoro' and 'coco row' or 'Galileo' and 'Galilao' count as the same."""
    k = k.lower()
    for a, b in (("ph", "f"), ("ck", "k"), ("gh", "g"), ("sch", "sk"), ("sh", "s"), ("ch", "k"), ("th", "t"),
                 ("qu", "kw"), ("x", "ks"), ("z", "s"), ("q", "k"), ("y", "i"), ("dg", "j")):
        k = k.replace(a, b)
    k = re.sub(r"c(?=[eiy])", "s", k).replace("c", "k")
    k = re.sub(r"(?<=[^aeiou])h", "", k)
    k = re.sub(r"[aeiou]+", "a", k)
    k = re.sub(r"(.)\1+", r"\1", k)
    k = re.sub(r"(?<=a)w(?=$|[^a])", "", k)
    return k


def _similar(x, y):
    return max(difflib.SequenceMatcher(a=x, b=y).ratio(), difflib.SequenceMatcher(a=sound(x), b=sound(y)).ratio())


def compare(script, heard, lang="en", threshold=0.66):
    """[(script word, what was heard)] for words that came out wrong: either clearly different, or a name /
    long word the listener could only hear as pieces ("Her my one" for Hermione) — a voice that says a word
    right is normally heard as that one word."""
    starts = set()
    a, b = _words(script, lang, starts), _words(heard, lang)
    ka, kb = [_key(w) for w in a], [_key(w) for w in b]
    out = []
    sm = difflib.SequenceMatcher(a=ka, b=kb, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        lo, hi = max(0, j1 - 1), min(len(kb), j2 + 1)
        near = kb[lo:hi]
        singles = [c for c in near if c]
        joins = [("".join(near[x:x + n]), " ".join(b[lo + x:lo + x + n])) for n in (2, 3)
                 for x in range(len(near) - n + 1)]
        for i in range(i1, i2):
            w = a[i]
            if not _interesting(w, i in starts):
                continue
            one = max((_similar(ka[i], c) for c in singles), default=0.0)
            two = max(((_similar(ka[i], c), txt) for c, txt in joins), default=(0.0, ""))
            said = " ".join(b[j1:j2]) or "(skipped)"
            if max(one, two[0]) < threshold:
                bad = said
            elif two[0] > one and two[0] >= 0.75 and len(ka[i]) >= 5 and \
                    _key(two[1]) != ka[i]:     # "sun light" for "sunlight" is just spelling
                bad = two[1]           # only heard as pieces
            else:
                continue
            if (w, bad) not in out:
                out.append((w, bad))
    return out


def check(slides, wavs, lang="en", size="small", device="auto", log=print, cancel=None, listener=None):
    """[{slide, word, heard}] for the whole video."""
    lis = listener or Listener(size, lang, device, log)
    issues = []
    for i, (sl, wav) in enumerate(zip(slides, wavs)):
        if cancel and cancel():
            break
        nar = sl.get("narration") or ""
        if not nar.strip():
            continue
        try:
            heard = lis.hear(wav)
        except Exception as e:
            log(f"  couldn't listen to slide {i + 1}: {e.__class__.__name__}")
            continue
        for w, said in compare(nar, heard, lang):
            issues.append({"slide": i, "word": w, "heard": said, "line": nar})
    return issues


def report(issues):
    if not issues:
        return "Pronunciation check: every word sounded like the script.\n"
    rows = [f"Slide {x['slide'] + 1}: \"{x['word']}\" sounded like \"{x['heard']}\"" for x in issues]
    return ("Pronunciation check — words that came out differently from the script.\n"
            "Fix one by adding it to the pronunciation list in the Voice tab (e.g.  Nguyen = win ).\n"
            "The listener can mishear too, so play the slide before changing anything.\n\n" + "\n".join(rows) + "\n")


def suggest(word):
    """A first guess at a respelling to start from (the person edits it)."""
    w = word.lower()
    for a, b in (("ph", "f"), ("tion", "shun"), ("ough", "off"), ("eau", "oh"), ("ae", "ee"), ("ei", "eye"),
                 ("x", "ks"), ("qu", "kw")):
        w = w.replace(a, b)
    return w
