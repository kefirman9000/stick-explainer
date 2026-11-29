"""Lucide icons (ISC / MIT licensed — free for any use, including monetized videos; the license file sits next to
the icon data), drawn with the hand-drawn pen so they match the stick figures.

find("microscopes")  -> "microscope"      draw(pen, "castle", x, y, size, ink, fill)
"""
import json
import math
import os
import re
from functools import lru_cache

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")

# words the writer uses that map to a better icon than a plain name match would
SYNONYMS = {"money": "banknote", "cash": "banknote", "dollar": "dollar-sign", "person": "user", "people": "users",
            "crowd": "users", "man": "user", "woman": "user", "doctor": "stethoscope", "hospital": "hospital",
            "medicine": "pill", "drug": "pill", "pills": "pill", "car": "car", "plane": "plane", "airplane": "plane",
            "ship": "ship", "boat": "sailboat", "train": "train-front", "bus": "bus", "bike": "bike", "bicycle": "bike",
            "computer": "monitor", "pc": "monitor", "laptop": "laptop", "phone": "smartphone", "email": "mail",
            "letter": "mail", "law": "scale", "justice": "scale", "court": "gavel", "judge": "gavel",
            "government": "landmark", "bank": "landmark", "museum": "landmark", "school": "school",
            "university": "graduation-cap", "student": "graduation-cap", "science": "flask-conical",
            "chemistry": "flask-conical", "lab": "flask-conical", "experiment": "flask-conical", "atom": "atom",
            "physics": "atom", "dna": "dna", "gene": "dna", "genetics": "dna", "germ": "bug", "bacteria": "bug",
            "virus": "biohazard", "disease": "biohazard", "health": "heart-pulse", "heartbeat": "heart-pulse",
            "brain": "brain", "idea": "lightbulb", "time": "clock", "history": "scroll", "ancient": "scroll",
            "war": "swords", "battle": "swords", "army": "shield", "soldier": "shield", "king": "crown",
            "queen": "crown", "royal": "crown", "castle": "castle", "church": "church", "religion": "church",
            "weather": "cloud-sun", "climate": "thermometer", "temperature": "thermometer", "heat": "flame",
            "fire": "flame", "energy": "zap", "electricity": "zap", "power": "zap", "battery": "battery",
            "oil": "fuel", "gas": "fuel", "factory": "factory", "industry": "factory", "farm": "tractor",
            "food": "utensils", "eat": "utensils", "water": "droplet", "ocean": "waves", "sea": "waves",
            "wave": "waves", "fish": "fish", "animal": "paw-print", "dog": "dog", "cat": "cat", "bird": "bird",
            "plant": "sprout", "growth": "sprout", "forest": "trees", "mountain": "mountain", "earth": "earth",
            "world": "earth", "planet": "orbit", "space": "rocket", "star": "star", "moon": "moon", "sun": "sun",
            "telescope": "telescope", "map": "map", "travel": "luggage", "home": "house", "city": "building-2",
            "building": "building", "office": "building-2", "work": "briefcase", "job": "briefcase",
            "business": "briefcase", "shop": "store", "store": "store", "shopping": "shopping-cart",
            "trade": "arrow-left-right", "music": "music", "film": "film", "movie": "clapperboard", "camera": "camera",
            "photo": "camera", "game": "gamepad-2", "sport": "trophy", "art": "palette", "paint": "paintbrush",
            "book": "book-open", "read": "book-open", "write": "pen-line", "news": "newspaper", "data": "database",
            "internet": "globe", "web": "globe", "network": "network", "ai": "bot", "robot": "bot", "code": "code",
            "security": "shield-check", "password": "key-round", "lock": "lock", "danger": "triangle-alert",
            "risk": "triangle-alert", "question": "circle-help", "search": "search", "calendar": "calendar",
            "chart": "chart-line", "statistics": "chart-column", "vote": "vote", "election": "vote",
            "family": "users", "baby": "baby", "sleep": "bed", "coffee": "coffee", "tea": "coffee", "wine": "wine",
            "beer": "beer", "pizza": "pizza", "cake": "cake", "gift": "gift", "love": "heart", "heart": "heart",
            "ant": "bug", "insect": "bug", "beetle": "bug", "spider": "bug", "everest": "mountain",
            "peak": "mountain", "hill": "mountain", "volcano": "mountain-snow", "skyscraper": "building-2",
            "pyramid": "pyramid", "whale": "fish", "shark": "fish", "fossil": "bone", "bone": "bone",
            "skeleton": "bone", "tower": None, "eiffel": None}


@lru_cache(maxsize=1)
def _data():
    try:
        with open(os.path.join(HERE, "lucide.json"), encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {"icons": {}, "tags": {}}


def names():
    return list(_data()["icons"])


def _norm(w):
    w = re.sub(r"[^a-z0-9 ]+", " ", str(w).lower().replace("_", " ").replace("-", " ")).strip()
    return w


def find_strict(word):
    """Only a clear match (the icon's own name or a known synonym), for adding pictures nobody asked for."""
    w = _norm(word)
    if not w or " " in w:
        return None
    icons = _data()["icons"]
    sing = w[:-3] + "y" if w.endswith("ies") else w[:-1] if w.endswith("s") and len(w) > 3 else w
    for c in (w, sing):
        if c in SYNONYMS:
            return SYNONYMS[c] if SYNONYMS[c] in icons else None
        if c in icons:
            return c
    return None


@lru_cache(maxsize=2048)
def find(query):
    """Best icon name for a word or short phrase, or None when nothing fits well."""
    d = _data()
    icons, tags = d["icons"], d["tags"]
    q = _norm(query)
    if not q:
        return None
    words = q.split()
    singular = [w[:-3] + "y" if w.endswith("ies") else w[:-1] if w.endswith("s") and len(w) > 3 else w
                for w in words]
    for cand in (q.replace(" ", "-"), "-".join(singular)):
        if cand in icons:
            return cand
    for w in singular[::-1] + words[::-1]:  # the last word is usually the noun ("red apple" -> apple)
        if w in SYNONYMS:
            if SYNONYMS[w] is None:  # known word with no fitting icon: don't guess
                return None
            if SYNONYMS[w] in icons:
                return SYNONYMS[w]
        if w in icons:
            return w
    best, score = None, 0
    for name, tl in tags.items():
        parts = name.split("-")
        s = 0
        for w in set(singular):
            if w in parts:
                s += 3 if parts[0] == w else 2
            elif w in tl:
                s += 1
        if s > score or (s == score and best and len(name) < len(best)):
            best, score = name, s
    return best if score >= 2 else None


# ---------------------------------------------------------------- SVG path -> polylines
_TOK = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def _arc(x0, y0, rx, ry, phi, large, sweep, x1, y1, steps=None):
    if rx == 0 or ry == 0:
        return [(x1, y1)]
    phi = math.radians(phi)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x0 - x1) / 2, (y0 - y1) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0, num / den)) if den else 0
    if large == sweep:
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x0 + x1) / 2, sp * cxp + cp * cyp + (y0 + y1) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = steps or max(4, int(abs(dt) / (math.pi / 12)))
    pts = []
    for k in range(1, n + 1):
        t = t1 + dt * k / n
        pts.append((cx + rx * math.cos(t) * cp - ry * math.sin(t) * sp, cy + rx * math.cos(t) * sp + ry * math.sin(t) * cp))
    return pts


def _bez(p0, p1, p2, p3, n=10):
    return [((1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t ** 2 * p2[0] + t ** 3 * p3[0],
             (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t ** 2 * p2[1] + t ** 3 * p3[1])
            for t in (k / n for k in range(1, n + 1))]


def path_polys(d):
    """SVG path data -> [(points, closed)]."""
    toks = _TOK.findall(d)
    out, cur, closed = [], [], False
    x = y = sx = sy = 0.0
    lc = lq = None  # last control points for S/T
    i, cmd = 0, None

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def flush():
        nonlocal cur
        if len(cur) > 1:
            out.append((cur, closed))
        cur = []
    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    cur.append((sx, sy))
                closed = True
                flush()
                closed = False
                x, y = sx, sy
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "M":
            flush()
            x, y = ox + num(), oy + num()
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"
            lc = lq = None
        elif c == "L":
            x, y = ox + num(), oy + num()
            cur.append((x, y))
            lc = lq = None
        elif c == "H":
            x = ox + num()
            cur.append((x, y))
            lc = lq = None
        elif c == "V":
            y = oy + num()
            cur.append((x, y))
            lc = lq = None
        elif c == "C":
            p1 = (ox + num(), oy + num())
            p2 = (ox + num(), oy + num())
            p3 = (ox + num(), oy + num())
            cur += _bez((x, y), p1, p2, p3)
            lc, lq = p2, None
            x, y = p3
        elif c == "S":
            p1 = (2 * x - lc[0], 2 * y - lc[1]) if lc else (x, y)
            p2 = (ox + num(), oy + num())
            p3 = (ox + num(), oy + num())
            cur += _bez((x, y), p1, p2, p3)
            lc, lq = p2, None
            x, y = p3
        elif c == "Q":
            q1 = (ox + num(), oy + num())
            p3 = (ox + num(), oy + num())
            cur += _bez((x, y), (x + 2 / 3 * (q1[0] - x), y + 2 / 3 * (q1[1] - y)),
                        (p3[0] + 2 / 3 * (q1[0] - p3[0]), p3[1] + 2 / 3 * (q1[1] - p3[1])), p3)
            lq, lc = q1, None
            x, y = p3
        elif c == "T":
            q1 = (2 * x - lq[0], 2 * y - lq[1]) if lq else (x, y)
            p3 = (ox + num(), oy + num())
            cur += _bez((x, y), (x + 2 / 3 * (q1[0] - x), y + 2 / 3 * (q1[1] - y)),
                        (p3[0] + 2 / 3 * (q1[0] - p3[0]), p3[1] + 2 / 3 * (q1[1] - p3[1])), p3)
            lq, lc = q1, None
            x, y = p3
        elif c == "A":
            rx, ry, phi = num(), num(), num()
            large, sweep = int(num()), int(num())
            nx, ny = ox + num(), oy + num()
            cur += _arc(x, y, rx, ry, phi, large, sweep, nx, ny)
            x, y = nx, ny
            lc = lq = None
        else:
            i += 1
    flush()
    return out


@lru_cache(maxsize=512)
def shapes(name):
    """[(points in 0..24 icon space, closed)] for one icon."""
    out = []
    for el in _data()["icons"].get(name, []):
        k = el[0]
        if k == "p":
            out += path_polys(el[1])
        elif k == "c":
            _, cx, cy, r = el
            out.append(([(cx + r * math.cos(a / 24 * 2 * math.pi), cy + r * math.sin(a / 24 * 2 * math.pi))
                         for a in range(25)], True))
        elif k == "e":
            _, cx, cy, rx, ry = el
            out.append(([(cx + rx * math.cos(a / 24 * 2 * math.pi), cy + ry * math.sin(a / 24 * 2 * math.pi))
                         for a in range(25)], True))
        elif k == "r":
            _, x, y, w, h, rx = el
            r = min(rx, w / 2, h / 2)
            if r:
                pts = []
                for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90),
                                   (x + r, y + r, 180)):
                    pts += [(cx + r * math.cos(math.radians(a0 + 90 * t / 6)), cy + r * math.sin(math.radians(a0 + 90 * t / 6)))
                            for t in range(7)]
                out.append((pts + [pts[0]], True))
            else:
                out.append(([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], True))
        elif k == "l":
            _, x1, y1, x2, y2 = el
            out.append(([(x1, y1), (x2, y2)], False))
        elif k in ("pl", "pg"):
            nums = [float(v) for v in re.findall(r"[-+]?(?:\d*\.\d+|\d+)", el[1])]
            pts = list(zip(nums[0::2], nums[1::2]))
            if k == "pg" and pts:
                pts.append(pts[0])
            out.append((pts, k == "pg"))
    return tuple((tuple(p), c) for p, c in out)


def draw(pen, name, x, y, size, ink=None, fill=None):
    """Draw icon `name` centred on (x, y), `size` pixels tall, with the hand-drawn pen.
    Closed shapes get `fill` (big ones only, so details stay crisp)."""
    sh = shapes(name)
    if not sh:
        return False
    k = size / 24.0
    tx = lambda p: (x + (p[0] - 12) * k, y + (p[1] - 12) * k)  # noqa: E731
    if fill:
        for pts, closed in sh:
            if closed and len(pts) > 2:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                if (max(xs) - min(xs)) * (max(ys) - min(ys)) >= 30:
                    pen.d.polygon([tx(p) for p in pts], fill=fill)
    w = max(2, min(size * 2.0 / 24 * 0.9, 22))  # big icons keep a pen-like line, not a marker stroke
    for pts, closed in sh:
        pen.line([tx(p) for p in pts], width=w, color=ink, wob=len(pts) <= 3)
    return True
