"""Explainer diagrams drawn in code, for things a chart can't show.

  steps       a process, left to right with arrows          {"name": "steps", "items": ["Mix", "Bake", "Eat"]}
  cycle       a loop that repeats                           {"name": "cycle", "items": ["Rain", "Rivers", "Sea", "Clouds"]}
  venn        two overlapping groups                        {"name": "venn", "left": "Cats", "right": "Dogs", "middle": "Pets"}
  pictogram   "1 in 4", "30%" as little people              {"name": "pictogram", "value": "1 in 4", "label": "adults"}
  gauge       a dial for a percentage / score               {"name": "gauge", "value": "72%", "label": "Battery"}
  quote       a quote card                                  {"name": "quote", "label": "…", "by": "Marie Curie"}
  compare     two-column table / pros and cons              {"name": "compare", "left": "Renting", "right": "Buying",
                                                             "left_items": [...], "right_items": [...]}
  pyramid     a hierarchy, top (smallest) to bottom         {"name": "pyramid", "items": ["Apex", "Middle", "Base"]}
  definition  a dictionary-style card                       {"name": "definition", "term": "Inflation", "label": "…"}
Every diagram also accepts its list as "label" text with one item per line.
"""
import math
import re

from .charts import _Ctx, mix, palette

DIAGRAMS = ("steps", "cycle", "venn", "pictogram", "gauge", "quote", "compare", "pros_cons", "pyramid",
            "definition", "map", "scale", "kinetic")
ALIASES = {"process": "steps", "flow": "steps", "flowchart": "steps", "timeline_steps": "steps", "loop": "cycle",
           "circle": "cycle", "overlap": "venn", "icons": "pictogram", "ratio": "pictogram",
           "meter": "gauge", "dial": "gauge", "speedometer": "gauge", "progress": "gauge", "quotation": "quote",
           "table": "compare", "versus": "compare", "vs": "compare", "proscons": "pros_cons", "pros_and_cons": "pros_cons",
           "hierarchy": "pyramid", "levels": "pyramid", "define": "definition", "dictionary": "definition",
           "term": "definition", "world_map": "map", "country_map": "map", "location_map": "map",
           "size_comparison": "scale", "size": "scale", "to_scale": "scale", "how_big": "scale",
           "scale_comparison": "scale", "height_comparison": "scale", "kinetic_text": "kinetic",
           "big_line": "kinetic", "punchline": "kinetic", "big_words": "kinetic", "kinetic_typography": "kinetic"}


def resolve(name):
    n = (name or "").strip().lower().replace(" ", "_").replace("-", "_")
    n = ALIASES.get(n, n)
    return n if n in DIAGRAMS else None


def items_of(p, key="items", limit=6):
    v = p.get(key)
    if isinstance(v, str):
        v = v.split("\n")
    if not v and key == "items":
        v = str(p.get("label") or "").replace(";", "\n").replace("→", "\n").replace("->", "\n").split("\n")
    out = []
    for it in v or []:
        if isinstance(it, dict):
            it = it.get("label") or it.get("title") or it.get("text") or ""
        t = re.sub(r"^\s*(\d+[.)]|[-•*])\s*", "", str(it)).strip()
        if t:
            out.append(t[:60])
    return out[:limit]


def sanitize(p):
    """Clean an AI-written diagram prop; None if there's nothing worth drawing."""
    kind = resolve(p.get("name"))
    if not kind:
        return None
    if kind == "map":
        from .maps import sanitize as map_sanitize
        return map_sanitize(p)
    if kind == "scale":
        return scale_sanitize(p)
    if kind == "kinetic":
        t = re.sub(r"\s+", " ", str(p.get("label") or p.get("text") or "")).strip().strip('"“”')
        return {"name": "kinetic", "label": t[:120]} if len(t.split()) >= 2 else None
    q = {"name": "compare" if kind == "pros_cons" else kind}
    if kind in ("steps", "cycle", "pyramid"):
        its = items_of(p, limit=6 if kind != "pyramid" else 5)
        if len(its) < 2:
            return None
        q["items"] = its
    elif kind == "venn":
        q.update(left=str(p.get("left") or "")[:30], right=str(p.get("right") or "")[:30],
                 middle=str(p.get("middle") or p.get("label") or "")[:30])
        if not (q["left"] and q["right"]):
            return None
    elif kind in ("pictogram", "gauge"):
        v = str(p.get("value") or p.get("label") or "").strip()
        if ratio(v) is None:
            return None
        q.update(value=v[:20], label=str(p.get("label") if p.get("value") else p.get("title") or "")[:60])
    elif kind == "quote":
        t = str(p.get("label") or p.get("text") or "").strip().strip('"“”')
        if not t:
            return None
        q.update(label=t[:220], by=str(p.get("by") or p.get("author") or "")[:40])
    elif kind in ("compare", "pros_cons"):
        left = str(p.get("left") or ("Pros" if kind == "pros_cons" else "")).strip()
        right = str(p.get("right") or ("Cons" if kind == "pros_cons" else "")).strip()
        li, ri = items_of(p, "left_items", 5), items_of(p, "right_items", 5)
        if not li and not ri:
            li, ri = items_of(p, "pros", 5), items_of(p, "cons", 5)
        if not (left and right and (li or ri)):
            return None
        q.update(left=left[:30], right=right[:30], left_items=li, right_items=ri,
                 pros_cons=kind == "pros_cons" or {left.lower(), right.lower()} == {"pros", "cons"})
    elif kind == "definition":
        term = str(p.get("term") or p.get("title") or "").strip()
        if not term:
            return None
        q.update(term=term[:40], label=str(p.get("label") or p.get("text") or "")[:200],
                 kind=str(p.get("kind") or p.get("part_of_speech") or "noun")[:12])
    if p.get("title"):
        q["title"] = str(p["title"])[:50]
    return q


def ratio(v):
    """'1 in 4' -> 0.25, '30%' -> 0.3, '3/10' -> 0.3, '0.7' -> 0.7, '7 out of 10' -> 0.7."""
    s = str(v or "").lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:in|out of|of|/)\s*(\d+(?:\.\d+)?)", s)
    if m and float(m.group(2)) > 0:
        return max(0.0, min(1.0, float(m.group(1)) / float(m.group(2))))
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s)
    if m:
        return max(0.0, min(1.0, float(m.group(1)) / 100))
    m = re.fullmatch(r"\s*(0?\.\d+|1(?:\.0+)?)\s*", s)
    if m:
        return float(m.group(1))
    return None


# ---------------------------------------------------------------- drawing
def draw(pen, d, x, cy, p, family, theme, S, W, wide=False, t=1.0):
    kind = resolve(p.get("name"))
    if not kind:
        return None
    if kind == "map":
        from .maps import draw as draw_map
        return draw_map(pen, d, x, cy, p, family, theme, S, W, wide=wide, t=t)
    c = _Ctx(d, pen, theme, family, S)
    bw = (1300 if wide else 940) * S
    bh = 600 * S
    x0 = max(40 * S, min(W - bw - 40 * S, x - bw / 2))
    box = (x0, cy - bh / 2, x0 + bw, cy + bh / 2)
    fn = {"steps": _steps, "cycle": _cycle, "venn": _venn, "pictogram": _pictogram, "gauge": _gauge,
          "quote": _quote, "compare": _compare, "pros_cons": _compare, "pyramid": _pyramid,
          "definition": _definition, "scale": _scale, "kinetic": _kinetic}[kind]
    from .charts import ease
    fn(c, box, p, max(0.0, min(1.0, t)) if kind == "kinetic" else ease(t))  # words keep pace with speech
    return kind


def _title(c, box, p):
    t = (p.get("title") or "").strip()
    if not t:
        return box[1]
    f, t = c.fit(t, box[2] - box[0] - 40 * c.S, 44, 26, bold=True)
    c.d.text(((box[0] + box[2]) / 2, box[1] + 30 * c.S), t, font=f, fill=c.ink, anchor="mm")
    return box[1] + 70 * c.S


def _wrap(c, text, f, max_w, max_lines=3):
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if c.d.textlength(t, font=f) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,;") + "…"
    return lines


def _text_block(c, cx, cy, text, max_w, size, max_lines=3, bold=True, color=None, min_size=20):
    while True:
        f = c.font(size, bold)
        lines = _wrap(c, text, f, max_w, 99)
        if len(lines) <= max_lines or size <= min_size:
            break
        size *= 0.9
    lines = _wrap(c, text, f, max_w, max_lines)
    lh = size * c.S * 1.18
    for i, l in enumerate(lines):
        c.d.text((cx, cy + (i - (len(lines) - 1) / 2) * lh), l, font=f, fill=color or c.ink, anchor="mm")


def _arrow(c, x0, y0, x1, y1, color, width=8):
    S = c.S
    c.d.line([(x0, y0), (x1, y1)], fill=color, width=int(width * S))
    a = math.atan2(y1 - y0, x1 - x0)
    L = 26 * S
    c.d.polygon([(x1 + math.cos(a) * 6 * S, y1 + math.sin(a) * 6 * S),
                 (x1 - L * math.cos(a - 0.5), y1 - L * math.sin(a - 0.5)),
                 (x1 - L * math.cos(a + 0.5), y1 - L * math.sin(a + 0.5))], fill=color)


def _steps(c, box, p, e=1.0):
    S = c.S
    items = p.get("items") or items_of(p)
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    n = len(items)
    gap = 70 * S
    bw = (x1 - x0 - gap * (n - 1)) / n
    bh = min(340 * S, (y1 - top) * 0.8)
    cy = (top + y1) / 2
    cols = palette(c.theme)
    shown = n if e >= 0.999 else math.ceil(n * e - 1e-9)
    for k, it in enumerate(items):
        if k >= shown:
            break
        bx = x0 + k * (bw + gap)
        col = cols[k % len(cols)]
        c.card(bx, cy - bh / 2, bx + bw, cy + bh / 2, fill=mix(c.panel, col, 0.14), radius=24)
        r = 34 * S
        c.d.ellipse([bx + bw / 2 - r, cy - bh / 2 - r, bx + bw / 2 + r, cy - bh / 2 + r], fill=col,
                    outline=c.ink, width=max(2, int(c.pen.w * 0.4)))
        c.d.text((bx + bw / 2, cy - bh / 2), str(k + 1), font=c.font(34, True), fill="#ffffff", anchor="mm")
        _text_block(c, bx + bw / 2, cy + 14 * S, it, bw - 34 * S, 50 if n <= 3 else 42, 4)
        if k < shown - 1:
            _arrow(c, bx + bw + 12 * S, cy, bx + bw + gap - 14 * S, cy, c.ink, 7)


def _cycle(c, box, p, e=1.0):
    S = c.S
    items = p.get("items") or items_of(p)
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    n = len(items)
    cx, cy = (x0 + x1) / 2, (top + y1) / 2
    R = min((y1 - top) / 2 - 70 * S, (x1 - x0) / 2 - 190 * S)
    cols = palette(c.theme)
    angs = [-math.pi / 2 + 2 * math.pi * k / n for k in range(n)]
    shown = n if e >= 0.999 else math.ceil(n * e - 1e-9)
    # ring of arrows between nodes
    for k in range(shown if shown < n else n):
        if k == shown - 1 and shown < n:
            break
        a0, a1 = angs[k] + 0.32, angs[k] + 2 * math.pi / n - 0.32
        pts = [(cx + R * math.cos(a0 + (a1 - a0) * t / 16), cy + R * math.sin(a0 + (a1 - a0) * t / 16))
               for t in range(17)]
        c.d.line(pts, fill=c.sub, width=int(6 * S), joint="curve")
        _arrow(c, pts[-3][0], pts[-3][1], pts[-1][0], pts[-1][1], c.sub, 6)
    nw, nh = min(330 * S, R * 1.2), 120 * S
    for k, it in enumerate(items[:shown]):
        nx, ny = cx + R * math.cos(angs[k]), cy + R * math.sin(angs[k])
        col = cols[k % len(cols)]
        c.card(nx - nw / 2, ny - nh / 2, nx + nw / 2, ny + nh / 2, fill=mix(c.panel, col, 0.18), radius=nh / 2 / S)
        _text_block(c, nx, ny, it, nw - 40 * S, 38, 2)
    if p.get("title") is None and p.get("label") and "\n" not in str(p.get("label")):
        _text_block(c, cx, cy, p["label"], R * 1.1, 36, 2)


def _venn(c, box, p, e=1.0):
    S = c.S
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    cy = (top + y1) / 2 + 10 * S
    r = min((y1 - top) / 2 - 20 * S, (x1 - x0) * 0.25)
    cx = (x0 + x1) / 2
    off = r * 0.62 * (1 + (1 - e) * 0.9)
    cols = palette(c.theme)
    from PIL import Image, ImageDraw
    img = getattr(c.d, "_image", None) or c.d.im  # the slide image this ImageDraw paints on
    W, H = img.size
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for k, sx in enumerate((-off, off)):
        h = cols[k * 3 % len(cols)].lstrip("#")
        rgb = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
        od.ellipse([cx + sx - r, cy - r, cx + sx + r, cy + r], fill=rgb + (95,))
    base = img.convert("RGBA")
    base.alpha_composite(ov)
    img.paste(base.convert("RGB"))
    for sx in (-off, off):
        c.d.ellipse([cx + sx - r, cy - r, cx + sx + r, cy + r], outline=c.ink, width=max(3, int(c.pen.w * 0.5)))
    lw = r - off * 0.4
    _text_block(c, cx - off - r * 0.38, cy, p.get("left", ""), lw, 40, 3)
    _text_block(c, cx + off + r * 0.38, cy, p.get("right", ""), lw, 40, 3)
    if p.get("middle"):
        _text_block(c, cx, cy, p["middle"], (r - off) * 1.6, 32, 3)


def _person(c, x, y, h, color):
    hr = h * 0.17
    c.d.ellipse([x - hr, y, x + hr, y + hr * 2], fill=color)
    c.d.rounded_rectangle([x - h * 0.26, y + hr * 2 + h * 0.05, x + h * 0.26, y + h], radius=h * 0.2, fill=color)


def _pictogram(c, box, p, e=1.0):
    S = c.S
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    f = ratio(p.get("value")) or 0
    m = re.search(r"(\d+)\s*(?:in|out of|of|/)\s*(\d+)", str(p.get("value")))
    total = int(m.group(2)) if m and 2 <= int(m.group(2)) <= 20 else 10 if f * 10 == round(f * 10) else 20
    hit = round(f * total)
    cols_n = total if total <= 10 else 10
    rows = math.ceil(total / cols_n)
    gw = (x1 - x0) * 0.64
    cell = min(gw / cols_n, (y1 - top - 60 * S) / rows, 260 * S)
    # people are narrow, so few of them can stand much taller than their cell is wide
    ph = min(cell * 1.45, (y1 - top - 60 * S) / rows * 0.9)
    rowh = ph / 0.9
    gx0 = x0 + 30 * S
    gy0 = (top + y1) / 2 - rowh * rows / 2
    acc = c.theme["accent"]
    off = mix(c.panel, c.ink, 0.18)
    for k in range(total):
        r_, col_ = divmod(k, cols_n)
        _person(c, gx0 + cell * (col_ + 0.5), gy0 + rowh * r_ + rowh * 0.05, ph,
                acc if k < round(hit * e) else off)
    tx = gx0 + cell * cols_n + 40 * S
    tw = x1 - tx - 20 * S
    val = str(p.get("value"))
    fv, val = c.fit(val, tw, 110, 40, bold=True)
    c.d.text((tx + tw / 2, (top + y1) / 2 - 50 * S), val, font=fv, fill=acc, anchor="mm")
    if p.get("label"):
        _text_block(c, tx + tw / 2, (top + y1) / 2 + 60 * S, p["label"], tw, 36, 3, bold=False)


def _gauge(c, box, p, e=1.0):
    S = c.S
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    f = (ratio(p.get("value")) or 0) * e
    cx = (x0 + x1) / 2
    R = min((x1 - x0) * 0.32, (y1 - top) * 0.62)
    cy = top + R + 50 * S
    th = R * 0.26
    segs = 60
    good = c.theme["accent"]
    for k in range(segs):
        a0 = 180 + 180 * k / segs
        a1 = 180 + 180 * (k + 1) / segs + 0.6
        col = good if k / segs < f else mix(c.panel, c.ink, 0.12)
        c.d.arc([cx - R, cy - R, cx + R, cy + R], a0, a1, fill=col, width=int(th))
    a = math.pi + math.pi * f
    nx, ny = cx + math.cos(a) * (R - th * 0.6), cy + math.sin(a) * (R - th * 0.6)
    c.d.line([(cx, cy), (nx, ny)], fill=c.ink, width=int(10 * S))
    c.d.ellipse([cx - 22 * S, cy - 22 * S, cx + 22 * S, cy + 22 * S], fill=c.ink)
    fv, val = c.fit(str(p.get("value")), R * 1.4, 90, 40, bold=True)
    c.d.text((cx, cy + 70 * S), val, font=fv, fill=good, anchor="mm")
    if p.get("label"):
        _text_block(c, cx, min(y1 - 30 * S, cy + 150 * S), p["label"], (x1 - x0) * 0.8, 34, 2, bold=False)


def _quote(c, box, p, e=1.0):
    S = c.S
    x0, y0, x1, y1 = box
    c.card(x0, y0 + 30 * S, x1, y1 - 30 * S, fill=mix(c.panel, c.theme["accent"], 0.08))
    c.d.text((x0 + 95 * S, y0 + 165 * S), "“", font=c.font(200, True), fill=c.theme["accent"], anchor="mm")
    _text_block(c, (x0 + x1) / 2 + 30 * S, (y0 + y1) / 2 - 20 * S, p.get("label", ""), x1 - x0 - 220 * S, 52, 4,
                bold=False)
    if p.get("by"):
        f, by = c.fit("— " + p["by"], x1 - x0 - 140 * S, 38, 24, bold=True)
        c.d.text((x1 - 70 * S, y1 - 85 * S), by, font=f, fill=c.ink, anchor="rm")


def _compare(c, box, p, e=1.0):
    S = c.S
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    gap = 36 * S
    cw = (x1 - x0 - gap) / 2
    pc = p.get("pros_cons")
    cols = palette(c.theme)
    heads = [(p.get("left", ""), p.get("left_items") or [], "#2a9d8f" if pc else cols[0], "✓" if pc else "•"),
             (p.get("right", ""), p.get("right_items") or [], "#e63946" if pc else cols[1], "✗" if pc else "•")]
    for k, (head, its, col, mark) in enumerate(heads):
        cx0 = x0 + k * (cw + gap)
        c.card(cx0, top + 10 * S, cx0 + cw, y1 - 10 * S, fill=c.panel)
        c.d.rounded_rectangle([cx0, top + 10 * S, cx0 + cw, top + 100 * S], radius=28 * S, fill=col)
        c.d.rectangle([cx0, top + 70 * S, cx0 + cw, top + 100 * S], fill=col)
        f, h = c.fit(head, cw - 40 * S, 44, 26, bold=True)
        c.d.text((cx0 + cw / 2, top + 55 * S), h, font=f, fill="#ffffff", anchor="mm")
        n = max(1, len(its))
        rh = min(105 * S, (y1 - top - 140 * S) / n)
        fi = c.font(32 if n <= 4 else 28)
        for i, it in enumerate(its):
            if e < 0.999 and i >= math.ceil(len(its) * e - 1e-9):
                break
            ly = top + 140 * S + rh * (i + 0.5)
            r = 17 * S
            c.d.ellipse([cx0 + 34 * S - r, ly - r, cx0 + 34 * S + r, ly + r], fill=mix(c.panel, col, 0.25))
            c.d.text((cx0 + 34 * S, ly), mark, font=c.font(24, True), fill=col, anchor="mm")
            f2, t = c.fit(it, cw - 90 * S, 40 if n <= 4 else 34, 20)
            c.d.text((cx0 + 66 * S, ly), t, font=f2, fill=c.ink, anchor="lm")
        del fi


def _pyramid(c, box, p, e=1.0):
    S = c.S
    items = p.get("items") or items_of(p, limit=5)
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    n = len(items)
    cx = (x0 + x1) / 2
    ph = y1 - top - 20 * S
    base_w = min(x1 - x0 - 40 * S, ph * 1.6)
    lh = ph / n
    cols = palette(c.theme)
    first = 0 if e >= 0.999 else n - math.ceil(n * e - 1e-9)
    for k, it in enumerate(items):
        if k < first:
            continue
        ya, yb = top + 10 * S + lh * k, top + 10 * S + lh * (k + 1) - 8 * S
        wa = base_w * (k / n) + 40 * S
        wb = base_w * ((k + 1) / n)
        col = cols[k % len(cols)]
        c.d.polygon([(cx - wa / 2, ya), (cx + wa / 2, ya), (cx + wb / 2, yb), (cx - wb / 2, yb)],
                    fill=mix(c.panel, col, 0.55), outline=c.ink)
        _text_block(c, cx, (ya + yb) / 2, it, max(200 * S, (wa + wb) / 2 - 50 * S), 42 if n <= 4 else 36, 2)


def _definition(c, box, p, e=1.0):
    S = c.S
    x0, y0, x1, y1 = box
    c.card(x0, y0 + 40 * S, x1, y1 - 40 * S)
    tx = x0 + 70 * S
    f, term = c.fit(p.get("term", ""), x1 - x0 - 140 * S, 96, 40, bold=True)
    c.d.text((tx, y0 + 150 * S), term, font=f, fill=c.theme["accent"], anchor="lm")
    tw = c.d.textlength(term, font=f)
    c.d.text((tx + tw + 24 * S, y0 + 165 * S), "(" + (p.get("kind") or "noun") + ")", font=c.font(34),
             fill=c.sub, anchor="lm")
    c.d.line([(tx, y0 + 220 * S), (x1 - 70 * S, y0 + 220 * S)], fill=c.grid, width=int(4 * S))
    if p.get("label"):
        f2 = c.font(42)
        lines = _wrap(c, p["label"], f2, x1 - x0 - 140 * S, 4)
        for i, l in enumerate(lines):
            c.d.text((tx, y0 + 290 * S + i * 58 * S), l, font=f2, fill=c.ink, anchor="lm")


# ---------------------------------------------------------------- size comparison
def scale_sanitize(p):
    from .charts import parse_value
    items = []
    for it in (p.get("items") or p.get("data") or [])[:5]:
        if not isinstance(it, dict):
            continue
        v = parse_value(it.get("value", it.get("size", it.get("height"))))[0]
        lab = str(it.get("label") or it.get("name") or "").strip()
        if v and v > 0 and lab:
            items.append({"label": lab[:24], "value": v})
    if len(items) < 2:
        return None
    q = {"name": "scale", "items": items, "unit": str(p.get("unit") or "")[:8]}
    if p.get("title"):
        q["title"] = str(p["title"])[:50]
    return q


def _scale(c, box, p, e=1.0):
    """Things side by side, drawn to true scale on one floor. Anything too small to see gets a magnifier
    bubble showing it enlarged, with how much bigger the biggest one is."""
    from .charts import fmt
    from .icons import find, draw as draw_icon
    S = c.S
    top = _title(c, box, p)
    x0, _, x1, y1 = box
    items = [i for i in (p.get("items") or []) if isinstance(i, dict) and i.get("value")]
    items = sorted(items, key=lambda i: i["value"])
    n = len(items)
    floor = y1 - 70 * S
    maxh = floor - top - 40 * S
    vmax = max(i["value"] for i in items)
    slot = (x1 - x0) / n
    cols = palette(c.theme)
    c.d.line([(x0 + 20 * S, floor), (x1 - 20 * S, floor)], fill=c.ink, width=int(4 * S))
    unit = p.get("unit", "")
    fl, fv = c.font(30, True), c.font(28)
    for k, it in enumerate(items):
        cx = x0 + slot * (k + 0.5)
        col = cols[k % len(cols)]
        h_true = maxh * it["value"] / vmax
        h = h_true * e
        ic = find(it["label"])
        tiny = h_true < 34 * S
        if not tiny:
            if ic:
                # icons are square: draw at the true height, sitting on the floor
                bg = mix(c.panel, col, 0.25)
                draw_icon(c.pen, ic, cx, floor - h / 2, h, ink=c.ink, fill=bg)
            else:
                bw = min(slot * 0.55, max(30 * S, h * 0.5))
                c.d.rounded_rectangle([cx - bw / 2, floor - h, cx + bw / 2, floor], radius=min(14 * S, bw / 3),
                                      fill=mix(c.panel, col, 0.55), outline=c.ink, width=int(3 * S))
        else:
            # true size is a speck: show it, and a magnifier bubble with it enlarged
            c.d.ellipse([cx - 4 * S, floor - 8 * S, cx + 4 * S, floor], fill=c.ink)
            if e > 0.6:
                R = min(slot * 0.36, 120 * S)
                by = floor - R - 60 * S
                c.d.line([(cx, floor - 8 * S), (cx, by + R)], fill=c.sub, width=int(3 * S))
                c.d.ellipse([cx - R, by - R, cx + R, by + R], fill=mix(c.panel, col, 0.18), outline=c.ink,
                            width=int(4 * S))
                if ic:
                    draw_icon(c.pen, ic, cx, by, R * 1.1, ink=c.ink, fill=mix(c.panel, col, 0.4))
                else:
                    c.d.rounded_rectangle([cx - R * 0.3, by - R * 0.5, cx + R * 0.3, by + R * 0.5], radius=8 * S,
                                          fill=mix(c.panel, col, 0.55))
                ratio = round(vmax / it["value"])
                c.d.text((cx, by - R - 26 * S), f"{fmt(ratio)}× smaller", font=c.font(24, True), fill=c.sub,
                         anchor="mm")
        f2, lab = c.fit(it["label"], slot - 20 * S, 30, 18, bold=True)
        c.d.text((cx, floor + 26 * S), lab, font=f2, fill=c.ink, anchor="mm")
        c.d.text((cx, floor + 56 * S), fmt(it["value"], unit), font=fv, fill=c.sub, anchor="mm")


# ---------------------------------------------------------------- kinetic text
def _kinetic(c, box, p, e=1.0):
    """The line in big words that appear as they're spoken; the newest word in the accent colour."""
    S = c.S
    x0, y0, x1, y1 = box
    words = str(p.get("label") or "").split()
    if not words:
        return
    maxw = x1 - x0 - 40 * S
    size = 150
    while True:
        f = c.font(size, True)
        lines, cur = [], []
        for w in words:
            if cur and c.d.textlength(" ".join(cur + [w]), font=f) > maxw:
                lines.append(cur)
                cur = [w]
            else:
                cur.append(w)
        lines.append(cur)
        if len(lines) <= 3 or size <= 50:
            break
        size *= 0.9
    lh = size * S * 1.2
    shown = len(words) if e >= 0.999 else max(1, math.ceil(len(words) * e - 1e-9))
    acc = c.theme["accent"]
    k = 0
    top = (y0 + y1) / 2 - lh * (len(lines) - 1) / 2
    sp = c.d.textlength(" ", font=f)
    for li, line in enumerate(lines):
        lw = c.d.textlength(" ".join(line), font=f)
        x = (x0 + x1) / 2 - lw / 2
        for w in line:
            ww = c.d.textlength(w, font=f)
            if k < shown:
                newest = k == shown - 1 and (e < 0.999 or k == len(words) - 1)
                if newest:  # a highlighter swipe behind the word being said
                    c.d.rounded_rectangle([x - 8 * S, top + li * lh - size * S * 0.42, x + ww + 8 * S,
                                           top + li * lh + size * S * 0.5], radius=12 * S,
                                          fill=mix(c.theme["bg"], acc, 0.22))
                c.d.text((x, top + li * lh), w, font=f, fill=acc if newest else c.ink, anchor="lm")
            x += ww + sp
            k += 1
