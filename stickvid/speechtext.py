"""Spoken text: turns script text into what a narrator would actually say, and decides where to pause.

Python port of Shelf Reader's speechtext.js (same rules), plus a few explainer-video extras.
  normalize(text)  Roman numerals in context, ordinals, years and decades, money, times, percentages,
                   temperatures, units, abbreviations   (English only; other languages pass through)
  pieces(sentence) splits at ; : — … ( ) so each part gets its own short pause, plus the pause after it
  sentences(text)  sentence split that doesn't break on Dr. / e.g. / 3.5
  clean(text)      removes invisible, control and broken characters that make voices stumble
  vary(ms)         a little natural variation for pause lengths
"""
import random
import re

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
ORD_IRR = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth",
           "twelve": "twelfth"}


def words(n):
    n = int(n)
    if n < 0:
        return "minus " + words(-n)
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" " + words(n % 100) if n % 100 else "")
    for v, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= v:
            return words(n // v) + " " + name + (" " + words(n % v) if n % v else "")
    return str(n)


def ordinal(n):
    w = words(n)
    last = re.search(r"([a-z]+)$", w).group(1)
    o = ORD_IRR.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return w[: len(w) - len(last)] + o


def year(y):
    y = int(y)
    if 2000 <= y < 2010:
        return words(y)
    if y % 100 == 0:
        return words(y // 100) + " hundred"
    hi, lo = divmod(y, 100)
    return words(hi) + " " + ("oh " + words(lo) if lo < 10 else words(lo))


def plural(w):
    return w[:-1] + "ies" if w.endswith("y") else w + "s"


def _cap_words(s):
    return re.sub(r"(^|-)(\w)", lambda m: m.group(1) + m.group(2).upper(), s)


# ---------------------------------------------------------------- Roman numerals
ROMAN_OK = re.compile(r"^(?=[MDCLXVI])M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")
_RV = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def roman(s):
    s = s.upper().rstrip(".")
    if not ROMAN_OK.match(s):
        return 0
    n = 0
    for i, ch in enumerate(s):
        a, b = _RV[ch], _RV.get(s[i + 1], 0) if i + 1 < len(s) else 0
        n += -a if a < b else a
    return n


KEYWORDS = (r"chapter|chap\.?|book|part|volume|vol\.?|act|scene|section|sect\.?|canto|letter|appendix|psalm|article|"
            r"stave|plate|figure|fig\.?|lesson|lecture|hymn|sonnet|ode|epistle|essay|tome|movement|episode|season|"
            r"phase|stage|level|title|amendment|class|type|grade|super bowl|apollo|vatican")
KW_ROMAN = re.compile(r"\b(" + KEYWORDS + r")(\s+)([MDCLXVI]+|[mdclxvi]+)\b(?!['’]\w)", re.I)
REGNAL = ("Henry|Edward|George|William|Charles|James|Elizabeth|Mary|Louis|Richard|John|Peter|Catherine|Alexander|"
          "Frederick|Napoleon|Philip|Pius|Leo|Gregory|Innocent|Clement|Benedict|Boniface|Urban|Paul|Ferdinand|Ludwig|"
          "Gustav|Gustavus|Christian|Wilhelm|Francis|Nicholas|Ivan|Ramesses|Ramses|Thutmose|Amenhotep|Ptolemy|"
          "Antiochus|Darius|Cyrus|Xerxes|Artaxerxes|Constantine|Justinian|Otto|Rudolf|Conrad|Victor|Emmanuel|Umberto|"
          "Carlos|Juan|Alfonso|Sancho|Pedro|Manuel|Afonso|Joseph|Leopold|Albert|Baldwin|Robert|David|Malcolm|Basil|"
          "Michael|Selim|Mehmed|Murad|Suleiman|Henri|Jean|Harold|Canute|Olaf|Magnus|Haakon|Eric|Erik|Sigismund|"
          "Casimir|Vasily|Fyodor|Anne|Victoria|Matilda|Isabella|Isabel|Margaret|Jane|Maximilian|Rameses|Seti|"
          "Hatshepsut|Tutankhamun|Cleopatra|Antony|Mithridates|Herod|Sargon|Nebuchadnezzar|Shalmaneser|Tiglath")
REGNAL_RE = re.compile(r"^(" + REGNAL + r")$")
REGNAL_I = re.compile(r"\b(" + REGNAL + r")\s+(I)\b(?!['’])")
REGNAL_ANY = re.compile(r"\b([A-Z][a-zà-ÿ]+)\s+([IVX]{2,6}|V|X)\b(?!['’])")


def roman_in_text(t):
    t = re.sub(r"\bWorld War (I{1,2})\b", lambda m: "World War " + ("One" if m.group(1) == "I" else "Two"), t)
    t = re.sub(r"\bWW(I{1,2}|1|2)\b", lambda m: "World War " + ("One" if m.group(1) in ("I", "1") else "Two"), t)

    def kw(m):
        k, sp, r = m.groups()
        n = roman(r)
        if not n or (len(r) == 1 and r.islower() and r not in "ivx"):
            return m.group(0)
        if r in ("I", "i") and k[0].islower():  # "the book I bought", "take part I think"
            return m.group(0)
        if len(r) == 1 and r in "iI" and k.lower() in ("class", "type", "grade", "title", "level", "stage", "phase"):
            return m.group(0) if r == "i" else k + sp + ("One" if k[0].isupper() else "one")
        w = words(n)
        return k + sp + (_cap_words(w) if k[0].isupper() else w)
    t = KW_ROMAN.sub(kw, t)
    t = REGNAL_I.sub(lambda m: m.group(1) + " the First", t)

    def reg(m):
        name, r = m.groups()
        if not REGNAL_RE.match(name):
            return m.group(0)
        n = roman(r)
        if not n or n > 39:
            return m.group(0)
        o = ordinal(n)
        return name + " the " + o[0].upper() + o[1:]
    return REGNAL_ANY.sub(reg, t)


# ---------------------------------------------------------------- numbers, money, time, abbreviations
CUR = {"$": ("dollar", "cent"), "£": ("pound", "penny"), "€": ("euro", "cent"), "¥": ("yen", "")}
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_A = lambda p, r, f=0: (re.compile(p, f), r)  # noqa: E731
ABBR = [
    _A(r"\bMr\.(?=\s)", "Mister"), _A(r"\bMrs\.(?=\s)", "Missus"), _A(r"\bMs\.(?=\s)", "Miz"),
    _A(r"\bDr\.(?=\s+[A-Z])", "Doctor"), _A(r"\bDr\.(?=[\s,;]|$)", "Drive"),
    _A(r"\bSt\.(?=\s+[A-Z])", "Saint"), _A(r"\bSt\.(?=[,;]|\s+[a-z]|$)", "Street"),
    _A(r"\bMt\.(?=\s+[A-Z])", "Mount"), _A(r"\bFt\.(?=\s+[A-Z])", "Fort"), _A(r"\bCapt\.(?=\s)", "Captain"),
    _A(r"\bGen\.(?=\s+[A-Z])", "General"), _A(r"\bCol\.(?=\s+[A-Z])", "Colonel"),
    _A(r"\bLt\.(?=\s+[A-Z])", "Lieutenant"), _A(r"\bSgt\.(?=\s+[A-Z])", "Sergeant"),
    _A(r"\bProf\.(?=\s+[A-Z])", "Professor"), _A(r"\bRev\.(?=\s+[A-Z])", "Reverend"),
    _A(r"\bGov\.(?=\s+[A-Z])", "Governor"), _A(r"\bSen\.(?=\s+[A-Z])", "Senator"),
    _A(r"\bRep\.(?=\s+[A-Z])", "Representative"), _A(r"\bPres\.(?=\s+[A-Z])", "President"),
    _A(r",?\s+Jr\.(?=[\s,;]|$)", " Junior"), _A(r",?\s+Sr\.(?=[\s,;]|$)", " Senior"),
    _A(r"\be\.g\.,?", "for example,", re.I), _A(r"\bi\.e\.,?", "that is,", re.I),
    _A(r"\betc\.(?=\s+[a-z])", "et cetera,"), _A(r"\betc\.", "et cetera."),
    _A(r"\bvs?\.(?=\s)", "versus"), _A(r"\bNo\.(?=\s*\d)", "number"), _A(r"\bnos\.(?=\s*\d)", "numbers", re.I),
    _A(r"\bapprox\.(?=\s)", "approximately", re.I),
    _A(r"\bpp\.(?=\s*\d)", "pages"), _A(r"\bp\.(?=\s*\d)", "page"), _A(r"\bch\.(?=\s*\d)", "chapter", re.I),
    _A(r"\bA\.M\.|\ba\.m\.(?=\s|$|[,;])", "A M"), _A(r"\bP\.M\.|\bp\.m\.(?=\s|$|[,;])", "P M"),
    _A(r"\bU\.S\.A\.", "U S A"), _A(r"\bU\.S\.(?=\s|$|[,;])", "U S"), _A(r"\bU\.K\.(?=\s|$|[,;])", "U K"),
    _A(r"\bU\.N\.(?=\s|$|[,;])", "U N"), _A(r"\bD\.C\.(?=\s|$|[,;])", "D C"),
    _A(r"\s&\s", " and "), _A(r"\s\+\s", " plus "), _A(r"\s=\s", " equals "),
    _A(r"(\d)\s?°\s?F\b", r"\1 degrees Fahrenheit"), _A(r"(\d)\s?°\s?C\b", r"\1 degrees Celsius"),
    _A(r"(\d)\s?°", r"\1 degrees"),
]
UNITS = {"km/h": "kilometers per hour", "mph": "miles per hour", "km²": "square kilometers",
         "m²": "square meters", "km": "kilometers", "kg": "kilograms", "cm": "centimeters", "mm": "millimeters",
         "mg": "milligrams", "lbs": "pounds", "lb": "pounds", "ft": "feet", "mi": "miles", "kW": "kilowatts",
         "MW": "megawatts", "GW": "gigawatts", "kWh": "kilowatt hours", "GB": "gigabytes", "MB": "megabytes",
         "TB": "terabytes", "GHz": "gigahertz", "MHz": "megahertz", "Hz": "hertz", "ms": "milliseconds"}
UNIT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s?(" + "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) +
                     r")(?![\w/²])")


def _money(m):
    c, whole, frac, big = m.groups()
    unit, sub = CUR[c]
    n = int(whole.replace(",", ""))
    if big:
        f = " point " + " ".join(ONES[int(d)] for d in frac) if frac else ""
        return f"{words(n)}{f}{big} {plural(unit) if unit != 'yen' else unit}"
    s = f"{words(n)} {unit if n == 1 or unit == 'yen' else ('pounds' if unit == 'pound' else plural(unit))}"
    if frac and int(frac) and sub:
        f = int(frac if len(frac) == 2 else frac + "0")
        s += f" and {words(f)} {sub if f == 1 else ('pence' if sub == 'penny' else plural(sub))}"
    return s


def _time(m):
    h, mm, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    s = (words(h) if ap else words(h) + " o'clock") if mm == 0 else \
        f"{words(h)} {'oh ' + words(mm) if mm < 10 else words(mm)}"
    return f"{s} {ap.upper()} M" if ap else s


def _decade(m):
    y = int(m.group(1) + m.group(2) + "0")
    if y % 100 == 0:
        return words(y // 100) + " hundreds"
    s = year(y)
    return re.sub(r"ty$", "ties", s) if s.endswith("ty") else plural(s)


def _era(m):
    y, era = m.group(1), m.group(2)
    said = (year(y) if int(y) >= 1000 else words(y)) + " " + " ".join(era.replace(".", ""))
    after = m.string[m.end():]
    ends = m.group(0).endswith(".") and (not after.strip() or re.match(r"\s+[\"“(]?[A-Z]", after))
    return said + ("." if ends else "")


def numbers(t):
    t = re.sub(r"\bca?\.\s*(?=\d)", "circa ", t)
    t = re.sub(r"([$£€¥])\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(\s+(?:million|billion|trillion|thousand))?\b",
               _money, t)
    t = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)(?:\s?([ap])\.?\s?m\.?\b)?", _time, t, flags=re.I)
    # ranges of years: 1939–1945, 1990-2000 -> "to"
    t = re.sub(r"\b(1[0-9]\d\d|20\d\d)\s?[–—-]\s?(1[0-9]\d\d|20\d\d)\b",
               lambda m: f"{year(m.group(1))} to {year(m.group(2))}", t)
    t = re.sub(r"\b(1[1-9]|20)(\d)0['’]?s\b", _decade, t)
    t = re.sub(r"(?<!\w)['’](\d)0s\b", lambda m: re.sub(r"ys$", "ies", plural(TENS[int(m.group(1))])), t)
    t = re.sub(r"\b(in|of|since|by|from|until|till|to|year|around|circa|before|after|during|summer|winter|spring|"
               r"autumn|fall|early|late|mid|" + MONTHS + r"|\d{1,2},?)\s+(1[0-9]\d\d|20\d\d)\b(?![,.]\d)",
               lambda m: f"{m.group(1)} {year(m.group(2))}", t, flags=re.I)
    t = re.sub(r"\b(\d{1,4})\s?(A\.?D|B\.?C\.?E?|C\.?E)\b\.?(?=\s|$|[,;])", _era, t)
    t = re.sub(r"\b(\d{1,4})(st|nd|rd|th)\b", lambda m: ordinal(m.group(1)), t, flags=re.I)
    t = re.sub(r"(\d)\s?%", r"\1 percent", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)x\b", r"\1 times", t)
    t = UNIT_RE.sub(lambda m: f"{m.group(1)} " + (re.sub(r"s$", "", UNITS[m.group(2)]).replace("feet", "foot")
                                                  if m.group(1) == "1" else UNITS[m.group(2)]), t)
    # plain number ranges "5–10 minutes"
    t = re.sub(r"\b(\d+)\s?[–—]\s?(\d+)\b", r"\1 to \2", t)
    return t


LETTER_NAMES = {"A": "Ay", "B": "Bee", "C": "See", "D": "Dee", "E": "Ee", "F": "Eff", "G": "Gee", "H": "Aitch",
                "I": "Eye", "J": "Jay", "K": "Kay", "L": "Ell", "M": "Em", "N": "En", "O": "Oh", "P": "Pee",
                "Q": "Cue", "R": "Ar", "S": "Ess", "T": "Tee", "U": "You", "V": "Vee", "W": "Double-you",
                "X": "Ex", "Y": "Why", "Z": "Zee"}
# words that start a new sentence rather than being a surname ("Plan A. Then…", "World War I. The…")
_SENT_START = set("""a an and as at but by for from he her his how i if in is it its my no not now of on once or
our she so some that the their then there these they this those to we what when where which while who why
with yet you after before during since until although because however meanwhile still today later soon
next first finally also many most one two three""".split())
_INITIALS = re.compile(r"(?<![\w.])((?:[A-Z]\.\s?){1,3})(?=\s*([A-Z][a-z'’]+))")


def initials(t):
    """'John F. Kennedy' -> 'John Eff Kennedy', 'J. R. R. Tolkien' -> 'Jay Ar Ar Tolkien'. Without this the
    voice stops at the dot as if the sentence ended, and a middle 'I.' or 'V.' is read as a Roman numeral."""
    def rep(m):
        nxt = m.group(2)
        if nxt.lower() in _SENT_START:
            return m.group(0)
        letters = re.findall(r"[A-Z]", m.group(1))
        before = t[:m.start()].rstrip()
        prev = re.search(r"([A-Za-z'’]+)$", before)
        # one initial needs a first name before it ("John F. Kennedy"); two or more are clearly initials
        if len(letters) == 1 and not (prev and prev.group(1)[:1].isupper()
                                      and prev.group(1).lower() not in _SENT_START):
            return m.group(0)
        return " ".join(LETTER_NAMES[x] for x in letters) + " "
    return re.sub(r"\s{2,}", " ", _INITIALS.sub(rep, t))


def normalize(text, lang="en"):
    """Text as a narrator would say it (English rules; other languages only get clean())."""
    t = clean(text)
    if not str(lang or "en").lower().startswith("en"):
        return t
    t = initials(t)
    t = roman_in_text(t)
    t = numbers(t)
    for rx, to in ABBR:
        t = rx.sub(to, t)
    return re.sub(r"\s{2,}", " ", t).strip()


# ---------------------------------------------------------------- pauses
def end_pause(s):
    """Pause after a sentence, by how it ends (milliseconds at normal speed)."""
    t = re.sub(r"[\"”’»)\]]+$", "", s.strip())
    if re.search(r"(…|\.\.\.)$", t):
        return 650
    if re.search(r"[—–-]$", t):
        return 90
    if t.endswith("?"):
        return 430
    if t.endswith("!"):
        return 400
    if re.search(r"[:;]$", t):
        return 330
    if t.endswith("."):
        return 320
    return 260


_CLAUSE = re.compile(r"([;:]\s+|\s[—–]\s|(?<=\w)[—–](?=\w)|…\s+|\.\.\.\s+|\s\(|\)\s)")


def _gap_for(mark):
    if ";" in mark:
        return 260
    if ":" in mark:
        return 240
    if "—" in mark or "–" in mark:
        return 170
    if "…" in mark or "..." in mark:
        return 380
    if "(" in mark or ")" in mark:
        return 140
    return 120


def pieces(s, min_len=18):
    """[(text, pause_ms)] — a sentence split at clause marks so voices that rush through them get a real pause."""
    out, last = [], 0
    for m in _CLAUSE.finditer(s):
        opens = m.group(0).lstrip().startswith("(")
        end = m.start() + (0 if opens else len(m.group(0).rstrip()))
        part = s[last:end].strip()
        rest = s[m.end():].strip()
        if len(part) >= min_len and len(rest) >= min_len:
            # a clause that carries on ends like a comma, so the voice keeps a "more to come" tone
            part = re.sub(r"\s*[;:—–]$", ",", re.sub(r"^\)\s*", "", part)).rstrip()
            out.append((part, _gap_for(m.group(0))))
            last = m.start() + m.group(0).index("(") if opens else m.end()
    tail = s[last:].strip()
    if tail:
        out.append((tail, end_pause(tail)))
    elif out:
        out[-1] = (out[-1][0], end_pause(s))
    return out or [(s.strip(), end_pause(s))]


def vary(ms, amount=0.08):
    """A little variation (±8%) so pauses don't feel machine-even."""
    return max(0, round(ms * (1 + (random.random() * 2 - 1) * amount)))


_NO_SPLIT = (r"(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bvs\.)(?<!\be\.g\.)(?<!\bi\.e\.)"
             r"(?<!\bNo\.)(?<!\b[A-Z]\.)")


def sentences(text, max_chars=300):
    """Sentences, never broken after Dr. / e.g. / initials; long ones split at commas."""
    out = []
    for s in re.split(r"(?<=[.!?…])" + _NO_SPLIT + r"[\"”’)]?\s+(?=[\"“(]?[A-Z0-9¿¡])", text):
        s = s.strip()
        for c in chunks(s, max_chars):
            out.append(c)
    return [s for s in out if has_words(s)]


# ---------------------------------------------------------------- cleaning
INVISIBLE = re.compile("[­͏؜ᅟᅠ឴឵᠋-᠎​-‏‪-‮"
                       "⁠-⁯︀-️﻿￹-￼]")
ODD_SPACE = re.compile("[   -     　\t\r\n]")
JUNK = re.compile("[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F�-\uD800-\uDFFF]")
RUNS = re.compile(r"([^\w\s])\1{3,}")
MARKDOWN = re.compile(r"[*_#`>\[\]{}|~^]")
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿]")


def clean(s):
    """Text made safe for any voice: no invisible, control, broken, markdown or emoji characters; one kind of space."""
    t = INVISIBLE.sub("", str(s))
    t = JUNK.sub(" ", t)
    t = ODD_SPACE.sub(" ", t)
    t = EMOJI.sub(" ", t)
    t = MARKDOWN.sub("", t)
    t = RUNS.sub(r"\1", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    return re.sub(r" {2,}", " ", t).strip()


def has_words(s):
    return bool(re.search(r"[^\W_]", s))


def chunks(text, max_len=300):
    """Splits long text at commas, semicolons or spaces into parts no longer than max_len."""
    t = re.sub(r"\s+", " ", str(text)).strip()
    if not has_words(t):
        return []
    if len(t) <= max_len:
        return [t]
    out, rest = [], t
    while len(rest) > max_len:
        w = rest[:max_len]
        cut = max(w.rfind(", "), w.rfind("; "), w.rfind(": "), w.rfind(" — "))
        if cut < max_len / 3:
            cut = w.rfind(" ")
        if cut < max_len / 3:
            cut = max_len - 1
        out.append(rest[:cut + 1].strip())
        rest = rest[cut + 1:].strip()
    if rest:
        out.append(rest)
    return [c for c in out if has_words(c)]


TURN = re.compile(r"^[\"“(]?(?:but|however|yet|and yet|still|instead|meanwhile|surprisingly|in fact|it turns out|"
                  r"the (?:answer|truth|catch|twist|problem|result|reason|secret) (?:is|was)|"
                  r"here'?s (?:the (?:thing|catch|twist|problem|kicker|trick)|why|what)|so why|now,|then,|finally)\b",
                  re.I)
KEY_NUMBER = re.compile(r"\d|\b(?:percent|hundred|thousand|million|billion|trillion|times|twice|half|"
                        r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)\b", re.I)


TRANSITION = re.compile(r"^[\"“(]?(?:so|now|next|okay|ok|alright|all right|anyway|first|second|third|then|"
                        r"also|plus|and|let'?s|moving on|on top of that|another|after that|before that|"
                        r"in other words|basically)\b[ ,]", re.I)
REVEAL = re.compile(r"(?:[:—–]|\.\.\.|…)\s*$")
KEY_FACT = re.compile(r"\b(?:largest|biggest|smallest|fastest|slowest|oldest|youngest|first ever|only|never|"
                      r"always|most|least|record|exactly|actually|really|every single|no one|nobody|all of)\b",
                      re.I)


def plan(text, lang="en", pause_k=1.0, speed=1.0, max_chars=300, emphasis=True):
    """[(text to speak, pause seconds after it, speed factor)] for a whole narration. The last pause is short —
    the video adds its own beat between slides.
    emphasis: a beat before a turn ("But…", "Here's the thing…", "It turns out…"), key numbers and exclamations
    read a little slower so they land.
    emphasis="pace" (smart pacing) also: key facts and the answer after a question slower, quick transitions
    ("So,", "Next,") a little faster, and a longer beat before a reveal (after a question, a colon or a dash)."""
    out = []
    sp = max(0.5, float(speed))
    pace = emphasis == "pace"
    for s in sentences(normalize(text, lang), max_chars):
        for t, ms in pieces(s):
            k = 1.0
            if emphasis:
                if out and TURN.search(t):
                    prev = out[-1]
                    out[-1] = (prev[0], prev[1] + 0.28 * pause_k / sp, prev[2])
                if KEY_NUMBER.search(t) or t.rstrip('"”’)').endswith("!"):
                    k = 0.92
            if pace:
                prev_t = out[-1][0].rstrip('"”’) ') if out else ""
                after_question = prev_t.endswith("?")
                if out and (after_question or REVEAL.search(prev_t)):
                    p0 = out[-1]  # a beat before the answer / the reveal
                    out[-1] = (p0[0], p0[1] + 0.32 * pause_k / sp, p0[2])
                if after_question:
                    k = min(k, 0.93)          # the answer lands a little slower
                elif KEY_FACT.search(t):
                    k = min(k, 0.95)
                elif TRANSITION.search(t) and len(t) < 90 and k == 1.0 and not t.rstrip('"”’) ').endswith("?"):
                    k = 1.05                  # "So, next…" doesn't need to be slow
                if t.rstrip('"”’) ').endswith("?"):
                    ms = ms * 1.15            # let a question hang for a moment
            out.append((t, vary(ms) * pause_k / sp / 1000.0, k))
    if out:
        out[-1] = (out[-1][0], 0.05, out[-1][2])
    return out
