"""Data visuals for slides: reads the numbers the AI wrote, picks a picture that actually fits them, draws it.

Kinds (chosen by pick_kind, whatever type the script asked for):
  stat      one number                     -> a big number card
  versus    two numbers                    -> two cards side by side + "about 3× more"
  cards     3-4 numbers too far apart for one scale (Everest vs an ant) -> a row of number cards
  timeline  the values are years/dates (founded, born, invented …)     -> dates on a time line
  line      a trend over time (years, months, quarters …)              -> line with a shaded area
  donut     parts of a whole (shares, %, only positive)                -> donut with percentages
  hbar      categories with long names or many of them                 -> sorted horizontal bars
  bar       everything else                                            -> clean vertical bars
"""
import math
import re

from .fonts import get_font

PALETTE = ["#4361ee", "#f3722c", "#2a9d8f", "#f9c74f", "#9b5de5", "#f15bb5", "#43aa8b", "#577590"]
YEAR_HINTS = re.compile(r"\b(year|years|founded|born|built|invented|discovered|when|date|dates|began|begin|"
                        r"started|start|died|death|established|created|launched|opened|first|timeline|history|"
                        r"era|age|century|reign|ruled|introduced|released|happened|signed)\b", re.I)
TIME_LABEL = re.compile(r"^(\d{3,4}s?|'\d\d|\d{1,2}(st|nd|th|rd)? century|q[1-4]( ?\d{2,4})?|"
                        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\.?( ?\d{2,4})?|"
                        r"(mon|tue|wed|thu|fri|sat|sun)\w*|\d{1,2} ?(am|pm)|"
                        r"(week|day|month|year|stage|step|phase|round|age|hour|minute)s? ?\d+|\d{4}[-–/]\d{2,4})$",
                        re.I)
MULT = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9,
        "trillion": 1e12, "t": 1e12, "tn": 1e12}


# ---------------------------------------------------------------- reading the data
def parse_value(v):
    """'20 million' -> 2e7, '$1.2B' -> 1.2e9, '45%' -> 45, '70-85 million' -> 7.75e7 (shown as '70–85M').
    Returns (value or None, display text or None)."""
    if isinstance(v, bool):
        return None, None
    if isinstance(v, (int, float)):
        return (float(v), None) if math.isfinite(v) else (None, None)
    s = str(v or "").strip().lower().replace(",", "").replace("~", "").replace("≈", "")
    s = re.sub(r"^(about|around|approx\.?|approximately|over|under|nearly|almost|roughly|more than|less than)\s+",
               "", s)
    m = re.match(r"^([-+]?)[$£€¥]?\s*(\d+(?:\.\d+)?)(?:\s*[-–to]+\s*[$£€¥]?(\d+(?:\.\d+)?))?\s*"
                 r"(thousand|million|billion|trillion|bn|mn|tn|k|m|b|t)?\b", s)
    if not m:
        return None, None
    sign = -1 if m.group(1) == "-" else 1
    a = float(m.group(2))
    b = float(m.group(3)) if m.group(3) else None
    mult = MULT.get(m.group(4) or "", 1)
    if b is not None and b >= a:
        disp = f"{_short(a * mult)}–{_short(b * mult)}"
        return sign * (a + b) / 2 * mult, disp
    return sign * a * mult, None


def clean_data(items, limit=8):
    """[{label, value, display?}] from whatever the AI wrote (dicts, [label, value] pairs, strings)."""
    out = []
    for it in (items or [])[: limit * 2]:
        if isinstance(it, dict):
            lab, raw = it.get("label", it.get("name", "")), it.get("value", it.get("y"))
            disp = it.get("display")
        elif isinstance(it, (list, tuple)) and len(it) >= 2:
            lab, raw, disp = it[0], it[1], None
        else:
            continue
        v, d2 = parse_value(raw)
        if v is None:
            continue
        lab = re.sub(r"\s+", " ", str(lab or "")).strip()[:22]
        row = {"label": lab, "value": v}
        if disp or d2:
            row["display"] = str(disp or d2)[:14]
        out.append(row)
        if len(out) >= limit:
            break
    return out


def _is_year_values(vals):
    return all(float(v).is_integer() and -5000 <= v <= 2100 for v in vals)


def pick_kind(data, requested="bar", title="", unit=""):
    n = len(data)
    if n == 0:
        return None
    vals = [d["value"] for d in data]
    labels = [d["label"] for d in data]
    requested = (requested or "bar").lower()
    hint = f"{title} {unit}"
    unit_l = (unit or "").strip().lower()
    years_as_values = _is_year_values(vals) and (
        bool(YEAR_HINTS.search(hint)) or unit_l in ("year", "years", "yr", "ad", "bc", "ce", "bce")
        or (any(v < 0 for v in vals) and not unit_l) or requested == "timeline")
    if years_as_values and n >= 2:
        return "timeline"
    if n == 1:
        return "stat"
    pos = [v for v in vals if v > 0]
    spread = (max(pos) / min(pos)) if len(pos) == n else 1
    if n == 2:
        return "versus"
    time_like = sum(bool(TIME_LABEL.match(l.strip())) for l in labels) >= n - 1
    if requested == "pie" or requested == "donut" or (unit_l == "%" and 85 <= sum(vals) <= 115 and not time_like):
        if all(v > 0 for v in vals) and n <= 7:
            return "donut"
    if n <= 4 and spread > 150 and not time_like:
        return "cards"
    if time_like and (n >= 5 or requested == "line"):
        return "line"
    if requested == "line" and n >= 3:
        return "line"
    if not time_like and (max(len(l) for l in labels) > 10 or n >= 6):
        return "hbar"
    return "bar"


# ---------------------------------------------------------------- formatting
def _short(v):
    a = abs(v)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if a >= div:
            t = f"{v / div:.1f}".rstrip("0").rstrip(".")
            return t + suf
    if a >= 1e4:
        return f"{v / 1e3:.0f}k"
    if float(v).is_integer():
        return f"{int(v):,}"
    if a >= 10:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    if a >= 0.01:
        return f"{v:.2f}".rstrip("0").rstrip(".")
    return f"{v:.2g}"


def fmt(v, unit="", display=None, full=False):
    unit = (unit or "").strip()
    t = display or (f"{int(v):,}" if full and float(v).is_integer() and abs(v) < 1e6 else _short(v))
    if unit in ("$", "€", "£", "¥"):
        return ("-" if v < 0 and not display else "") + unit + t.lstrip("-")
    if unit == "%":
        return t + "%"
    if unit.lower() in ("year", "years") and not display:
        return t
    return t + (" " + unit if unit else "")


def fmt_year(v):
    v = int(v)
    if v < 0:
        return f"{-v} BC"
    return str(v)


def nice_ticks(lo, hi, n=4):
    span = hi - lo
    if span <= 0:
        span = abs(hi) or 1
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.floor(lo / step) * step
    ticks, t = [], start
    while t <= hi + step * 0.5 and len(ticks) < 12:
        ticks.append(round(t, 10))
        t += step
    return ticks


def mix(a, b, t):
    ha, hb = a.lstrip("#"), b.lstrip("#")
    ca = [int(ha[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(hb[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def _dark(hexc):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 140


def palette(theme):
    acc = theme["accent"]
    cols = [acc] + [c for c in PALETTE if c.lower() != acc.lower()]
    return cols


# ---------------------------------------------------------------- drawing
class _Ctx:
    def __init__(self, d, pen, theme, family, S):
        self.d, self.pen, self.theme, self.family, self.S = d, pen, theme, family, S
        dark_bg = _dark(theme["bg"])
        self.panel = mix(theme["bg"], "#000000", 0.25) if dark_bg else "#ffffff"
        self.ink = theme["ink"]
        self.sub = theme.get("sub", "#777777")
        self.grid = mix(self.panel, self.ink, 0.12)
        self.shadow = mix(theme["bg"], "#000000", 0.35 if dark_bg else 0.13)

    def font(self, size, bold=False):
        return get_font(int(size * self.S), self.family, bold)

    def fit(self, text, max_w, size, min_size=18, bold=False):
        f = self.font(size, bold)
        while size > min_size and self.d.textlength(text, font=f) > max_w:
            size *= 0.92
            f = self.font(size, bold)
        if self.d.textlength(text, font=f) > max_w:
            while len(text) > 3 and self.d.textlength(text + "…", font=f) > max_w:
                text = text[:-1]
            text = text.rstrip() + "…"
        return f, text

    def card(self, x0, y0, x1, y1, fill=None, radius=28, outline=True):
        S = self.S
        r = radius * S
        self.d.rounded_rectangle([x0 + 12 * S, y0 + 14 * S, x1 + 12 * S, y1 + 14 * S], radius=r, fill=self.shadow)
        self.d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill or self.panel,
                                 outline=self.ink if outline else None,
                                 width=max(2, int(self.pen.w * 0.45)) if outline else 0)


def ease(t):
    t = max(0.0, min(1.0, float(t)))
    return 1 - (1 - t) ** 3


def _count(v, e, display):
    """Count-up value while a chart animates in (ranges and text values just appear at the end)."""
    if e >= 0.999 or display:
        return v
    return round(v * e) if float(v).is_integer() else v * e


def draw_chart(pen, d, x, cy, p, family, theme, S, W, wide=False, t=1.0):
    data = clean_data(p.get("data"))
    title = str(p.get("title") or p.get("label") or "").strip()
    unit = str(p.get("unit") or "").strip()
    kind = pick_kind(data, p.get("type"), title, unit)
    if not kind:
        return None
    c = _Ctx(d, pen, theme, family, S)
    bw = (1240 if wide else 900) * S
    bh = 620 * S
    if kind in ("stat", "versus", "cards"):
        bw = min(bw, (560 if kind == "stat" else 900 if kind == "versus" else 1100) * S)
    x0 = max(40 * S, min(W - bw - 40 * S, x - bw / 2))
    y0 = cy - bh / 2
    box = (x0, y0, x0 + bw, y0 + bh)
    {"stat": _stat, "versus": _versus, "cards": _cards, "timeline": _timeline, "line": _line, "donut": _donut,
     "hbar": _hbar, "bar": _bar}[kind](c, box, data, title, unit, ease(t))
    return kind


def _title(c, box, title, y_off=52):
    if not title:
        return box[1] + 30 * c.S
    x0, y0, x1, _ = box
    f, t = c.fit(title, x1 - x0 - 70 * c.S, 46, 28, bold=True)
    c.d.text(((x0 + x1) / 2, y0 + y_off * c.S), t, font=f, fill=c.ink, anchor="mm")
    return y0 + (y_off + 44) * c.S


def _stat(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    it = data[0]
    c.card(x0, y0 + 60 * S, x1, y1 - 60 * S)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    big = fmt(_count(it["value"], e, it.get("display")), unit, it.get("display") if e >= 0.999 else None, full=True)
    f, big = c.fit(big, x1 - x0 - 80 * S, 150, 60, bold=True)
    c.d.text((cx, cy - 20 * S), big, font=f, fill=c.theme["accent"], anchor="mm")
    lab = it["label"] or title
    if lab:
        fl, lab = c.fit(lab, x1 - x0 - 80 * S, 44, 26)
        c.d.text((cx, cy + 90 * S), lab, font=fl, fill=c.ink, anchor="mm")
    if title and it["label"] and title.lower() != it["label"].lower():
        ft, t = c.fit(title, x1 - x0 - 80 * S, 34, 22, bold=True)
        c.d.text((cx, y0 + 115 * S), t.upper(), font=ft, fill=c.sub, anchor="mm")


def _ratio_text(a, b):
    lo, hi = sorted([abs(a), abs(b)])
    if lo == 0:
        return ""
    r = hi / lo
    if r < 1.15:
        return "about the same"
    if r < 2:
        return f"{round((r - 1) * 100)}% more"
    if r < 10:
        return f"about {r:.1f}× as much".replace(".0×", "×")
    if r < 1e6:
        return f"about {round(r):,}× as much"
    t = _short(r).replace("M", " million").replace("B", " billion").replace("T", " trillion")
    return f"about {t} times as much"


def _versus(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    ty = _title(c, box, title, 40)
    a, b = data[0], data[1]
    gap = 110 * S
    cw = (x1 - x0 - gap) / 2
    top, bot = ty + 10 * S, y1 - 90 * S
    cols = palette(c.theme)
    big_one = 0 if abs(a["value"]) >= abs(b["value"]) else 1
    for k, it in enumerate((a, b)):
        cx0 = x0 + k * (cw + gap)
        col = cols[0] if k == big_one else cols[3 if cols[0] != PALETTE[3] else 1]
        c.card(cx0, top, cx0 + cw, bot, fill=mix(c.panel, col, 0.12))
        mid = cx0 + cw / 2
        fl, lab = c.fit(it["label"], cw - 50 * S, 40, 24, bold=True)
        c.d.text((mid, top + 55 * S), lab, font=fl, fill=c.ink, anchor="mm")
        fv, val = c.fit(fmt(_count(it["value"], e, it.get("display")), unit,
                            it.get("display") if e >= 0.999 else None, full=True), cw - 40 * S, 96, 40, bold=True)
        c.d.text((mid, top + (bot - top) * 0.47), val, font=fv, fill=col, anchor="mm")
        # proportional bar when the two are on a comparable scale
        mx = max(abs(a["value"]), abs(b["value"])) or 1
        if min(abs(a["value"]), abs(b["value"])) / mx > 0.02:
            bl = (cw - 80 * S) * abs(it["value"]) / mx * e
            by = bot - 60 * S
            c.d.rounded_rectangle([cx0 + 40 * S, by - 14 * S, cx0 + cw - 40 * S, by + 14 * S], radius=14 * S,
                                  fill=c.grid)
            c.d.rounded_rectangle([cx0 + 40 * S, by - 14 * S, cx0 + 40 * S + max(28 * S, bl), by + 14 * S],
                                  radius=14 * S, fill=col)
    vx, vy = x0 + cw + gap / 2, (top + bot) / 2
    r = 46 * S
    c.d.ellipse([vx - r, vy - r, vx + r, vy + r], fill=c.ink)
    c.d.text((vx, vy), "vs", font=c.font(36, True), fill=c.panel, anchor="mm")
    rt = _ratio_text(a["value"], b["value"])
    if rt and a["value"] * b["value"] > 0 and e >= 0.999:
        who = (a, b)[big_one]["label"]
        f, t = c.fit(f"{who}: {rt}" if who else rt, x1 - x0 - 60 * S, 40, 24, bold=True)
        c.d.text(((x0 + x1) / 2, y1 - 30 * S), t, font=f, fill=c.ink, anchor="mm")


def _cards(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    ty = _title(c, box, title, 40)
    n = len(data)
    gap = 36 * S
    cw = (x1 - x0 - gap * (n - 1)) / n
    top, bot = ty + 20 * S, y1 - 40 * S
    cols = palette(c.theme)
    for k, it in enumerate(sorted(data, key=lambda r: -abs(r["value"]))):
        cx0 = x0 + k * (cw + gap)
        col = cols[k % len(cols)]
        c.card(cx0, top, cx0 + cw, bot, fill=mix(c.panel, col, 0.12))
        mid = cx0 + cw / 2
        if k >= math.ceil(n * e - 1e-9) and e < 0.999:
            continue
        fv, val = c.fit(fmt(it["value"], unit, it.get("display"), full=True), cw - 40 * S, 80, 30, bold=True)
        c.d.text((mid, (top + bot) / 2 - 20 * S), val, font=fv, fill=col, anchor="mm")
        fl, lab = c.fit(it["label"], cw - 40 * S, 36, 20, bold=True)
        c.d.text((mid, (top + bot) / 2 + 60 * S), lab, font=fl, fill=c.ink, anchor="mm")


def _timeline(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    c.card(x0, y0, x1, y1)
    ty = _title(c, box, title)
    items = sorted(data, key=lambda r: r["value"])
    n = len(items)
    lx0, lx1 = x0 + 90 * S, x1 - 90 * S
    ly = (ty + y1) / 2 + 10 * S
    lo, hi = items[0]["value"], items[-1]["value"]
    span = (hi - lo) or 1
    # even spacing reads better than true scale when dates bunch up
    xs = [lx0 + (lx1 - lx0) * (k / (n - 1) if n > 1 else 0.5) for k in range(n)]
    if n > 2:
        true = [lx0 + (lx1 - lx0) * (r["value"] - lo) / span for r in items]
        if min(b - a for a, b in zip(true, true[1:])) > 150 * S:
            xs = true
    c.pen.line([(lx0 - 40 * S, ly), (lx1 + 40 * S, ly)], width=c.pen.w * 0.7, color=c.ink, wob=False)
    c.d.polygon([(lx1 + 60 * S, ly), (lx1 + 30 * S, ly - 18 * S), (lx1 + 30 * S, ly + 18 * S)], fill=c.ink)
    cols = palette(c.theme)
    fy = c.font(44, True)
    shown = n if e >= 0.999 else math.ceil(n * e - 1e-9)
    for k, (it, x) in enumerate(zip(items, xs)):
        if k >= shown:
            break
        col = cols[k % len(cols)]
        up = k % 2 == 0
        c.d.ellipse([x - 20 * S, ly - 20 * S, x + 20 * S, ly + 20 * S], fill=col, outline=c.ink,
                    width=max(2, int(c.pen.w * 0.4)))
        yr = fmt_year(it["value"])
        c.d.text((x, ly + (-62 if up else 62) * S), yr, font=fy, fill=col, anchor="mm")
        maxw = min(300 * S, (lx1 - lx0) / max(1, n - 1) * 1.8)
        fl, lab = c.fit(it["label"], maxw, 34, 20)
        c.d.line([(x, ly + (-24 if up else 24) * S), (x, ly + (-36 if up else 36) * S)], fill=c.ink, width=3 * S)
        c.d.text((x, ly + (-118 if up else 118) * S), lab, font=fl, fill=c.ink, anchor="mm")


def _axes(c, box, ty, vals, unit, zero_based=True, left_pad=150):
    S, (x0, y0, x1, y1) = c.S, box
    lo, hi = min(vals), max(vals)
    if zero_based:
        lo, hi = min(lo, 0), max(hi, 0)
    else:
        pad = (hi - lo) * 0.15 or abs(hi) * 0.1 or 1
        lo, hi = lo - pad, hi + pad
    ticks = nice_ticks(lo, hi)
    lo, hi = min(ticks[0], lo), max(ticks[-1], hi)
    ax0, ax1 = x0 + left_pad * S, x1 - 50 * S
    ay0, ay1 = ty + 40 * S, y1 - 80 * S

    def ypos(v):
        return ay1 - (v - lo) / ((hi - lo) or 1) * (ay1 - ay0)
    ft = c.font(26)
    for t in ticks:
        if t < lo - 1e-9 or t > hi + 1e-9:
            continue
        yy = ypos(t)
        c.d.line([(ax0, yy), (ax1, yy)], fill=c.grid, width=2 * S)
        c.d.text((ax0 - 18 * S, yy), fmt(t, unit if unit in ("$", "€", "£", "¥", "%") else ""), font=ft,
                 fill=c.sub, anchor="rm")
    return ax0, ax1, ay0, ay1, ypos


def _bar(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    c.card(x0, y0, x1, y1)
    ty = _title(c, box, title)
    vals = [r["value"] for r in data]
    ax0, ax1, ay0, ay1, ypos = _axes(c, box, ty, vals, unit)
    n = len(data)
    step = (ax1 - ax0) / n
    bw = step * 0.6
    acc = c.theme["accent"]
    base_col = mix(acc, c.panel, 0.45)
    vmax = max(vals)
    fv = c.font(32 if n <= 5 else 26, True)
    for k, r in enumerate(data):
        bx = ax0 + step * k + (step - bw) / 2
        top, base = ypos(max(r["value"] * e, 0)), ypos(min(r["value"] * e, 0))
        col = acc if r["value"] == vmax else base_col
        if base - top > 2:
            rad = min(18 * S, bw / 3, (base - top) / 2)
            c.d.rounded_rectangle([bx, top, bx + bw, base], radius=rad, fill=col)
        vy = top - 24 * S if r["value"] >= 0 else base + 24 * S
        if e > 0.15:
            c.d.text((bx + bw / 2, vy), fmt(_count(r["value"], e, r.get("display")), unit,
                                            r.get("display") if e >= 0.999 else None), font=fv, fill=c.ink, anchor="mm")
        fl, lab = c.fit(r["label"], step * 0.98, 28, 18)
        c.d.text((bx + bw / 2, ay1 + 34 * S), lab, font=fl, fill=c.ink, anchor="mm")
    c.d.line([(ax0, ypos(0)), (ax1, ypos(0))], fill=c.ink, width=3 * S)


def _hbar(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    c.card(x0, y0, x1, y1)
    ty = _title(c, box, title)
    rows = sorted(data, key=lambda r: -r["value"])
    n = len(rows)
    fl = c.font(30 if n <= 5 else 24)
    lab_w = min(380 * S, max(c.d.textlength(r["label"], font=fl) for r in rows) + 20 * S)
    bx0, bx1 = x0 + 40 * S + lab_w, x1 - 170 * S
    top, bot = ty + 10 * S, y1 - 40 * S
    rh = (bot - top) / n
    vmax = max(max(abs(r["value"]) for r in rows), 1e-9)
    acc = c.theme["accent"]
    fv = c.font(30 if n <= 5 else 24, True)
    for k, r in enumerate(rows):
        cy = top + rh * (k + 0.5)
        f2, lab = c.fit(r["label"], lab_w - 20 * S, 30 if n <= 5 else 24, 16)
        c.d.text((bx0 - 20 * S, cy), lab, font=f2, fill=c.ink, anchor="rm")
        bl = max(10 * S, (bx1 - bx0) * abs(r["value"]) / vmax * e)
        h = min(rh * 0.62, 70 * S)
        c.d.rounded_rectangle([bx0, cy - h / 2, bx1, cy + h / 2], radius=h / 2, fill=c.grid)
        c.d.rounded_rectangle([bx0, cy - h / 2, bx0 + bl, cy + h / 2], radius=h / 2,
                              fill=acc if k == 0 else mix(acc, c.panel, 0.4))
        c.d.text((bx1 + 20 * S, cy), fmt(_count(r["value"], e, r.get("display")), unit,
                                         r.get("display") if e >= 0.999 else None), font=fv, fill=c.ink, anchor="lm")


def _line(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    c.card(x0, y0, x1, y1)
    ty = _title(c, box, title)
    vals = [r["value"] for r in data]
    zero = min(vals) >= 0 and min(vals) < max(vals) * 0.35
    ax0, ax1, ay0, ay1, ypos = _axes(c, box, ty, vals, unit, zero_based=zero)
    n = len(data)
    step = (ax1 - ax0) / max(1, n - 1)
    pts = [(ax0 + 30 * S + (ax1 - ax0 - 60 * S) * (k / (n - 1) if n > 1 else 0.5), ypos(r["value"]))
           for k, r in enumerate(data)]
    acc = c.theme["accent"]
    all_pts = pts
    if e < 0.999 and n > 1:  # draw the line left to right
        pos = e * (n - 1)
        whole = int(pos)
        pts = all_pts[:whole + 1]
        if whole < n - 1:
            (xa, ya), (xb, yb) = all_pts[whole], all_pts[whole + 1]
            f = pos - whole
            pts = pts + [(xa + (xb - xa) * f, ya + (yb - ya) * f)]
    if len(pts) > 1:
        c.d.polygon(pts + [(pts[-1][0], ay1), (pts[0][0], ay1)], fill=mix(c.panel, acc, 0.16))
        c.d.line(pts, fill=acc, width=int(10 * S), joint="curve")
    fv = c.font(30 if n <= 6 else 24, True)
    fl = c.font(28 if n <= 6 else 22)
    every = 1 if n <= 8 else 2
    reached = e * (n - 1) + 1e-6
    for k, ((px, py), r) in enumerate(zip(all_pts, data)):
        if k % every == 0 or k == n - 1:
            c.d.text((px, ay1 + 34 * S), r["label"][:12], font=fl, fill=c.ink, anchor="mm")
        if k > reached and e < 0.999:
            continue
        c.d.ellipse([px - 13 * S, py - 13 * S, px + 13 * S, py + 13 * S], fill=c.panel, outline=acc, width=6 * S)
        if k % every == 0 or k == n - 1:
            c.d.text((px, py - 36 * S), fmt(r["value"], unit, r.get("display")), font=fv, fill=c.ink, anchor="mm")
    del step


def _donut(c, box, data, title, unit, e=1.0):
    S, (x0, y0, x1, y1) = c.S, box
    c.card(x0, y0, x1, y1)
    ty = _title(c, box, title)
    total = sum(r["value"] for r in data) or 1
    r_out = min((y1 - ty) / 2 - 30 * S, (x1 - x0) * 0.24)
    pcx, pcy = x0 + 60 * S + r_out, (ty + y1) / 2
    cols = palette(c.theme)
    a = -90.0
    rows = sorted(data, key=lambda r: -r["value"])
    for k, r in enumerate(rows):
        sweep = 360 * r["value"] / total * e
        if sweep <= 0.01:
            continue
        c.d.pieslice([pcx - r_out, pcy - r_out, pcx + r_out, pcy + r_out], a, a + sweep, fill=cols[k % len(cols)],
                     outline=c.panel, width=int(5 * S))
        a += sweep
    r_in = r_out * 0.56
    c.d.ellipse([pcx - r_in, pcy - r_in, pcx + r_in, pcy + r_in], fill=c.panel)
    top = rows[0]
    pct = round(100 * top["value"] / total * e)
    c.d.text((pcx, pcy - 14 * S), f"{pct}%", font=c.font(64, True), fill=cols[0], anchor="mm")
    f, t = c.fit(top["label"], r_in * 1.7, 28, 18)
    c.d.text((pcx, pcy + 40 * S), t, font=f, fill=c.ink, anchor="mm")
    lx = pcx + r_out + 60 * S
    n = len(rows)
    rh = min(76 * S, (y1 - ty - 40 * S) / n)
    ly0 = pcy - rh * n / 2 + rh / 2
    fv = c.font(34 if n <= 5 else 28, True)
    for k, r in enumerate(rows):
        ly = ly0 + k * rh
        c.d.rounded_rectangle([lx, ly - 16 * S, lx + 32 * S, ly + 16 * S], radius=8 * S, fill=cols[k % len(cols)])
        p = round(100 * r["value"] / total)
        val = f"{p}%" if unit == "%" or not unit else f"{p}%  ·  {fmt(r['value'], unit, r.get('display'))}"
        vw = c.d.textlength(val, font=fv)
        c.d.text((x1 - 40 * S, ly), val, font=fv, fill=c.ink, anchor="rm")
        f2, lab = c.fit(r["label"], x1 - 60 * S - vw - (lx + 50 * S), 32 if n <= 5 else 26, 16)
        c.d.text((lx + 50 * S, ly), lab, font=f2, fill=c.ink, anchor="lm")
