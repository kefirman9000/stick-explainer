"""Compose a full 16:9 slide from a scene description."""
import hashlib
import json
import math
import os
import re
from PIL import Image, ImageDraw, ImageFilter

from .fonts import get_font
from .stickfig import (Pen, draw_figure, figure_geometry, draw_prop, resolve_prop, resolve_pose, GROUNDED, ABOVE_HEAD_OK)

SLOTS = {"far_left": 0.12, "left": 0.22, "center_left": 0.36, "center": 0.5, "center_right": 0.64,
         "right": 0.78, "far_right": 0.88}
SLOT_ALIASES = {"middle": "center", "centre": "center", "mid": "center", "l": "left", "r": "right",
                "c": "center", "left_center": "center_left", "right_center": "center_right"}

THEMES = {
    "Paper": dict(bg="#fbfaf6", ink="#1d1d1f", accent="#e4572e", accent_light="#ffe1d6", ground="#d8d4c8",
                  sub="#6b6b6b"),
    "Whiteboard": dict(bg="#ffffff", ink="#111111", accent="#1f6feb", accent_light="#dbe8ff", ground="#e2e2e2",
                       sub="#777777"),
    "Chalkboard": dict(bg="#26332c", ink="#f2f2ea", accent="#ffd166", accent_light="#3d5246", ground="#4a5d52",
                       sub="#b9c4bc"),
    "Night": dict(bg="#15171c", ink="#f5f5f5", accent="#ff7a59", accent_light="#3a2b28", ground="#2e3138",
                  sub="#a0a4ad"),
}


def slot_x(pos, W):
    p = (pos or "center").strip().lower().replace(" ", "_").replace("-", "_")
    p = SLOT_ALIASES.get(p, p)
    if p in SLOTS:
        return SLOTS[p] * W
    try:
        v = float(p)
        return (v if v <= 1 else v / 100) * W
    except ValueError:
        return 0.5 * W


def wrap(draw, text, font, max_w):
    words = str(text).split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_text(draw, text, family, max_w, max_lines, start, min_size, bold=True):
    size = start
    while size > min_size:
        f = get_font(size, family, bold)
        lines = wrap(draw, text, f, max_w)
        if len(lines) <= max_lines:
            return f, lines, size
        size = int(size * 0.9)
    f = get_font(min_size, family, bold)
    return f, wrap(draw, text, f, max_w)[:max_lines], min_size


def scene_hash(slide, style):
    keep = {k: slide.get(k) for k in ("caption", "figures", "props", "section", "image_prompt", "visual", "speaker",
                                      "_endscreen")}
    return hashlib.sha1(json.dumps([keep, style], sort_keys=True).encode()).hexdigest()[:12]


def _bubble(pen, d, text, anchor_x, anchor_y, side, W, family, theme, S, thought=False):
    f, lines, size = fit_text(d, text, family, 420 * S, 4, int(40 * S), int(24 * S), bold=False)
    lh = size * 1.22
    tw = max(d.textlength(l, font=f) for l in lines)
    bw, bh = tw + 56 * S, lh * len(lines) + 40 * S
    bx = anchor_x + side * 40 * S - (0 if side > 0 else bw)
    bx = max(24 * S, min(W - bw - 24 * S, bx))
    by = max(170 * S, anchor_y - bh - 70 * S)
    fill = "#ffffff" if theme["bg"].lower() in ("#fbfaf6", "#ffffff") else theme["accent_light"]
    if thought:
        d.ellipse([bx - 10 * S, by - 10 * S, bx + bw + 10 * S, by + bh + 10 * S], fill=fill, outline=theme["ink"],
                  width=pen.w // 2 + 1)
        for k, r in enumerate((14, 10, 7)):
            cx = anchor_x + side * (10 + k * 18) * S
            cy = anchor_y - (25 + k * 22) * S
            d.ellipse([cx - r * S, cy - r * S, cx + r * S, cy + r * S], fill=fill, outline=theme["ink"],
                      width=max(2, pen.w // 3))
    else:
        tail_x = min(max(anchor_x + side * 10 * S, bx + 30 * S), bx + bw - 30 * S)
        d.polygon([(tail_x - 18 * S, by + bh - 4), (tail_x + 18 * S, by + bh - 4),
                   (anchor_x + side * 6 * S, anchor_y - 18 * S)], fill=fill)
        d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=26 * S, fill=fill, outline=theme["ink"],
                            width=pen.w // 2 + 1)
        d.polygon([(tail_x - 16 * S, by + bh - pen.w), (tail_x + 16 * S, by + bh - pen.w),
                   (anchor_x + side * 6 * S, anchor_y - 18 * S)], fill=fill)
        d.line([(tail_x - 18 * S, by + bh), (anchor_x + side * 6 * S, anchor_y - 18 * S),
                (tail_x + 18 * S, by + bh)], fill=theme["ink"], width=pen.w // 2 + 1)
    for i, l in enumerate(lines):
        d.text((bx + bw / 2, by + 20 * S + lh * i + lh / 2), l, font=f, fill=theme["ink"], anchor="mm")


def board_lines(label):
    lines = [l.strip(" -•*") for l in str(label or "").replace(";", "\n").split("\n") if l.strip()]
    return (lines or ["..."])[:5]


def _board(pen, d, x, cy, label, family, theme, S, W, hidden_lines=()):
    lines = board_lines(label)
    max_text_w = 900 * S
    size = 46 * S
    f = get_font(size, family, False)
    while size > 28 * S and max(d.textlength(l, font=f) for l in lines) > max_text_w:
        size = int(size * 0.92)
        f = get_font(size, family, False)
    text_w = min(max_text_w, max(d.textlength(l, font=f) for l in lines))
    bw, bh = max(520 * S, text_w + 130 * S), (110 + 74 * len(lines)) * S
    x0 = max(30 * S, min(W - bw - 30 * S, x - bw / 2))
    y0 = cy - bh / 2
    board_fill = "#ffffff" if theme["bg"] != THEMES["Chalkboard"]["bg"] else "#1c2621"
    pen.rect(x0, y0, x0 + bw, y0 + bh, fill=board_fill)
    leg_end = 960 * S
    pen.line([(x0 + bw * .25, y0 + bh), (x0 + bw * .18, leg_end)])
    pen.line([(x0 + bw * .75, y0 + bh), (x0 + bw * .82, leg_end)])
    for i, l in enumerate(lines[:5]):
        if i in hidden_lines:
            continue
        ly = y0 + 70 * S + i * 74 * S
        pen.dot(x0 + 50 * S, ly, 9 * S, color=theme["accent"])
        txt = l
        while d.textlength(txt, font=f) > bw - 120 * S and len(txt) > 4:
            txt = txt[:-2]
        if txt != l:
            txt = txt.rstrip() + "…"
        d.text((x0 + 80 * S, ly), txt, font=f, fill=theme["ink"], anchor="lm")


def _sign(pen, d, x, cy, label, family, theme, S, W, big=False):
    text = str(label or "?")
    if big:
        f, lines, size = fit_text(d, text, family, 620 * S, 2, int(150 * S), int(60 * S), bold=True)
        lh = size * 1.1
        for i, l in enumerate(lines):
            d.text((x, cy + (i - (len(lines) - 1) / 2) * lh), l, font=f, fill=theme["accent"], anchor="mm")
        return
    f, lines, size = fit_text(d, text, family, 380 * S, 3, int(56 * S), int(30 * S), bold=True)
    lh = size * 1.2
    tw = max(d.textlength(l, font=f) for l in lines)
    bw, bh = tw + 60 * S, lh * len(lines) + 40 * S
    x0 = x - bw / 2
    y0 = cy - bh / 2
    pen.line([(x, y0 + bh), (x, cy + 300 * S)])
    pen.rect(x0, y0, x0 + bw, y0 + bh, fill=theme["accent_light"])
    for i, l in enumerate(lines):
        d.text((x, y0 + 20 * S + lh * i + lh / 2), l, font=f, fill=theme["ink"], anchor="mm")


def talker_index(slide):
    figs = [f for f in (slide.get("figures") or []) if isinstance(f, dict)][:4]
    for i, f in enumerate(figs):
        if f.get("say"):
            return i
    return 0 if figs else -1


DEFAULT_LOOKS = [{"color": "#1f6feb", "accessory": "glasses"}, {"color": "#e4572e", "accessory": "cap"},
                 {"color": "#2a9d8f", "accessory": "bow"}]


def figure_looks(slide, style, n):
    """Which recurring host each figure is: the talking figure is the slide's speaker; in multi-host videos
    the other figures are the other hosts."""
    looks = style.get("host_looks")
    if looks is None:
        looks = DEFAULT_LOOKS
    if not looks or not style.get("use_host_looks", True):
        return [None] * n
    speakers = style.get("speakers") or []
    spk = slide.get("speaker")
    si = speakers.index(spk) if spk in speakers else 0
    ti = talker_index(slide)
    out = [None] * n
    if ti >= 0 and si < len(looks):
        out[ti] = looks[si]
    others = [k for k in range(len(speakers)) if k != si]
    for fi in range(n):
        if fi != ti and others:
            k = others.pop(0)
            out[fi] = looks[k] if k < len(looks) else None
    return out


BIG_PANELS = ("board", "whiteboard", "list", "chart", "photo")


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("%", "").replace("$", "").strip())
    except ValueError:
        return None


def fmt_value(v, unit=""):
    unit = (unit or "").strip()
    if abs(v) >= 1e9:
        t = f"{v / 1e9:.1f}B"
    elif abs(v) >= 1e6:
        t = f"{v / 1e6:.1f}M"
    elif abs(v) >= 1e4:
        t = f"{v / 1e3:.0f}k"
    elif v == int(v):
        t = f"{int(v):,}"
    else:
        t = f"{v:.1f}"
    t = t.replace(".0B", "B").replace(".0M", "M")
    if unit in ("$", "€", "£", "¥"):
        return unit + t
    if unit == "%":
        return t + "%"
    return t + (" " + unit if unit else "")


CHART_COLORS = ["#4895ef", "#e4572e", "#2a9d8f", "#ffb703", "#9b5de5", "#f15bb5", "#8ecae6", "#fb8500"]


def _chart(pen, d, x, cy, p, family, theme, S, W):
    data = [(str(it.get("label", ""))[:14], _num(it.get("value"))) for it in (p.get("data") or [])
            if isinstance(it, dict)]
    data = [(l, v) for l, v in data if v is not None][:8]
    if not data:
        return
    kind = (p.get("type") or "bar").lower()
    unit = p.get("unit") or ""
    bw, bh = 820 * S, 560 * S
    x0 = max(30 * S, min(W - bw - 30 * S, x - bw / 2))
    y0 = cy - bh / 2
    panel = "#ffffff" if theme["bg"] != THEMES["Chalkboard"]["bg"] else "#1c2621"
    pen.rect(x0, y0, x0 + bw, y0 + bh, fill=panel)
    title = str(p.get("title") or p.get("label") or "")
    if title:
        f, lines, size = fit_text(d, title, family, bw - 60 * S, 1, int(44 * S), int(28 * S))
        d.text((x0 + bw / 2, y0 + 44 * S), lines[0], font=f, fill=theme["ink"], anchor="mm")
    fl = get_font(28 * S, family, False)
    fv = get_font(32 * S, family, True)
    ax0, ay0, ax1, ay1 = x0 + 70 * S, y0 + (100 if title else 50) * S, x0 + bw - 40 * S, y0 + bh - 70 * S
    if kind == "pie":
        total = sum(max(0, v) for _, v in data) or 1
        r = min(ax1 - ax0, ay1 - ay0) / 2 * 0.95
        pcx, pcy = ax0 + r + 10 * S, (ay0 + ay1) / 2 + 15 * S
        a = -90
        for k, (lab, v) in enumerate(data):
            sweep = 360 * max(0, v) / total
            d.pieslice([pcx - r, pcy - r, pcx + r, pcy + r], a, a + sweep, fill=CHART_COLORS[k % 8],
                       outline=theme["ink"], width=max(2, pen.w // 3))
            a += sweep
        pen.circle(pcx, pcy, r, width=pen.w * 0.6)
        lx = pcx + r + 40 * S
        for k, (lab, v) in enumerate(data):
            ly = ay0 + 20 * S + k * 52 * S
            d.rectangle([lx, ly - 14 * S, lx + 28 * S, ly + 14 * S], fill=CHART_COLORS[k % 8])
            d.text((lx + 42 * S, ly), f"{lab}  {fmt_value(v, unit)}", font=fl, fill=theme["ink"], anchor="lm")
        return
    vals = [v for _, v in data]
    if kind == "line":  # zoom to the data so small changes are visible
        pad = (max(vals) - min(vals)) * 0.15 or abs(max(vals)) * 0.1 or 1
        vmax, vmin = max(vals) + pad, min(vals) - pad
    else:
        vmax = max(max(vals), 0)
        vmin = min(min(vals), 0)
    span = (vmax - vmin) or 1
    def ypos(v):
        return ay1 - (v - vmin) / span * (ay1 - ay0 - 40 * S)
    pen.line([(ax0, ay1), (ax1, ay1)], width=pen.w * 0.6)
    pen.line([(ax0, ay0), (ax0, ay1)], width=pen.w * 0.6)
    n = len(data)
    step = (ax1 - ax0) / n
    if kind == "line":
        pts = [(ax0 + step * (k + 0.5), ypos(v)) for k, (_, v) in enumerate(data)]
        if len(pts) > 1:
            pen.line(pts, width=pen.w * 0.9, color=theme["accent"], wob=False)
        for k, ((lab, v), pt) in enumerate(zip(data, pts)):
            pen.dot(pt[0], pt[1], 9 * S, color=theme["accent"])
            d.text((pt[0], pt[1] - 30 * S), fmt_value(v, unit), font=fv, fill=theme["ink"], anchor="mm")
            d.text((pt[0], ay1 + 32 * S), lab, font=fl, fill=theme["ink"], anchor="mm")
        return
    bar_w = step * 0.62
    for k, (lab, v) in enumerate(data):
        bx = ax0 + step * k + (step - bar_w) / 2
        top, base = ypos(max(v, 0)), ypos(min(v, 0))
        col = theme["accent"] if v == max(vals) else CHART_COLORS[(k + 2) % 8]
        pen.rect(bx, top, bx + bar_w, max(top + 2, base), fill=col, width=pen.w * 0.55)
        d.text((bx + bar_w / 2, top - 24 * S), fmt_value(v, unit), font=fv, fill=theme["ink"], anchor="mm")
        d.text((bx + bar_w / 2, ay1 + 32 * S), lab, font=fl, fill=theme["ink"], anchor="mm")


def _photo(pen, d, img, x, cy, p, family, theme, S, W):
    path = p.get("_path")
    if not path:
        return
    try:
        ph = Image.open(path).convert("RGB")
    except Exception:
        return
    maxw, maxh = 860 * S, 600 * S
    r = min(maxw / ph.width, maxh / ph.height)
    ph = ph.resize((max(1, int(ph.width * r)), max(1, int(ph.height * r))), Image.LANCZOS)
    border = 16 * S
    fw, fh = ph.width + border * 2, ph.height + border * 2 + 34 * S
    x0 = int(max(30 * S, min(W - fw - 30 * S, x - fw / 2)))
    y0 = int(cy - fh / 2)
    d.rectangle([x0 + 14 * S, y0 + 14 * S, x0 + fw + 14 * S, y0 + fh + 14 * S], fill=_mix(theme["bg"], "#000000", 0.18))
    d.rectangle([x0, y0, x0 + fw, y0 + fh], fill="#ffffff", outline=theme["ink"], width=max(2, pen.w // 3))
    img.paste(ph, (x0 + border, y0 + border))
    for tx in (x0 + fw * 0.2, x0 + fw * 0.8):  # tape
        d.polygon([(tx - 50 * S, y0 - 14 * S), (tx + 50 * S, y0 - 20 * S), (tx + 52 * S, y0 + 16 * S),
                   (tx - 48 * S, y0 + 22 * S)], fill="#f3e3a3")
    credit = str(p.get("_credit") or "")
    if credit:
        fc = get_font(20 * S, family, False)
        while d.textlength(credit, font=fc) > fw - 30 * S and len(credit) > 10:
            credit = credit[:-4] + "…"
        d.text((x0 + fw - border, y0 + fh - 17 * S), credit, font=fc, fill="#666666", anchor="rm")
    label = p.get("label")
    if label and label != p.get("query"):
        fl = get_font(36 * S, family, True)
        d.text((x0 + fw / 2, y0 + fh + 40 * S), str(label)[:50], font=fl, fill=theme["ink"], anchor="mm")


def _mix(a, b, t):
    ha, hb = a.lstrip("#"), b.lstrip("#")
    ca = [int(ha[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(hb[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def reveal_items(slide):
    """Things that can pop in during a slide, each with words that trigger it in the narration."""
    from .stickfig import PROP_ALIASES
    items = []
    props = [p for p in (slide.get("props") or []) if isinstance(p, dict)][:4]
    for i, p in enumerate(props):
        name = (p.get("name") or "").strip().lower()
        if name in ("board", "whiteboard", "list"):
            for j, line in enumerate(board_lines(p.get("label"))):
                words = [w for w in re.findall(r"[\w'%$-]+", line.lower()) if len(w) > 3][:3]
                items.append({"id": ("line", i, j), "words": words, "order": j})
            continue
        if name == "photo" and not p.get("_path"):
            continue
        key = resolve_prop(name) or name
        words = {key, key.replace("_", " ")} | {a.replace("_", " ") for a, v in PROP_ALIASES.items() if v == key}
        lab = " ".join(str(p.get(k) or "") for k in ("label", "title", "query"))
        words |= {w for w in re.findall(r"[\w'%$.-]+", lab.lower()) if len(w) > 3 or any(ch.isdigit() for ch in w)}
        for it in p.get("data") or []:
            if isinstance(it, dict):
                words |= {str(it.get("label", "")).lower()}
        items.append({"id": ("prop", i), "words": sorted(w for w in words if w), "order": 0})
    for fi, f in enumerate([f for f in (slide.get("figures") or []) if isinstance(f, dict)][:4]):
        for k in ("above", "holding"):
            v = resolve_prop(f.get(k))
            if v:
                words = {v, v.replace("_", " ")} | {a.replace("_", " ") for a, t in PROP_ALIASES.items() if t == v}
                items.append({"id": (k, fi), "words": sorted(words), "order": 0})
    return items


def render_slide(slide, style=None, out_path=None, seed=None, background=None, anim=None):
    """slide: dict with caption, section, figures[], props[]. style: dict of options.
    background: optional PIL image (e.g. from ComfyUI) used instead of drawn figures.
    anim: optional {"talk": bool, "blink": bool, "alt": bool} for animation frames."""
    style = style or {}
    anim = anim or {}
    W0, H0 = style.get("width", 1920), style.get("height", 1080)
    S = 2  # supersample
    W, H = W0 * S, H0 * S
    theme = dict(THEMES.get(style.get("theme", "Paper"), THEMES["Paper"]))
    if style.get("accent"):
        theme["accent"] = style["accent"]
    family = style.get("font", "Hand (Segoe Print)")
    if seed is None:
        seed = int(hashlib.md5(json.dumps(slide, sort_keys=True).encode()).hexdigest()[:8], 16)

    img = Image.new("RGB", (W, H), theme["bg"])
    d = ImageDraw.Draw(img)
    pen = Pen(d, width=11 * S, color=theme["ink"], wobble=style.get("wobble", 1.0), seed=seed, bg=theme["bg"])
    font_fn = lambda size, bold=False: get_font(size, family, bold)

    caption = (slide.get("caption") or "").strip()
    section = (slide.get("section") or "").strip()
    show_caption = style.get("show_captions", True) and caption

    if background is not None:
        bg = background.convert("RGB")
        r = max(W / bg.width, H / bg.height)
        bg = bg.resize((int(bg.width * r + 1), int(bg.height * r + 1)), Image.LANCZOS)
        left, top = (bg.width - W) // 2, (bg.height - H) // 2
        img.paste(bg.crop((left, top, left + W, top + H)))
        d = ImageDraw.Draw(img)
        pen.d = d
        if show_caption:
            f, lines, size = fit_text(d, caption, family, W * 0.84, 2, int(70 * S), int(40 * S))
            lh = size * 1.15
            band_h = lh * len(lines) + 50 * S
            overlay = Image.new("RGBA", (W, int(band_h)), theme["bg"] + "e6")
            img.paste(overlay, (0, 0), overlay)
            for i, l in enumerate(lines):
                d.text((W / 2, 25 * S + lh * i + lh / 2), l, font=f, fill=theme["ink"], anchor="mm")
        if section and style.get("show_section", True):
            fs = get_font(26 * S, family, False)
            d.text((W - 40 * S, H - 30 * S), section, font=fs, fill=theme["sub"], anchor="rb")
        return _finish(img, W0, H0, out_path)

    # ---------- header
    top_y = 60 * S
    if section and style.get("show_section", True):
        fs = get_font(28 * S, family, False)
        d.text((60 * S, 50 * S), section.upper(), font=fs, fill=theme["sub"], anchor="lm")
        top_y = 90 * S
    if show_caption:
        f, lines, size = fit_text(d, caption, family, W * 0.86, 2, int(76 * S), int(42 * S))
        lh = size * 1.18
        for i, l in enumerate(lines):
            d.text((W / 2, top_y + lh * i + lh / 2), l, font=f, fill=theme["ink"], anchor="mm")
        # hand drawn underline
        uw = min(W * 0.5, max(d.textlength(l, font=f) for l in lines) * 0.6)
        uy = top_y + lh * len(lines) + 10 * S
        pen.line([(W / 2 - uw / 2, uy), (W / 2 + uw / 2, uy - 4 * S)], width=6 * S, color=theme["accent"])

    ground_y = 960 * S
    if style.get("ground_line", True):
        pen.line([(70 * S, ground_y + 8 * S), (W - 70 * S, ground_y + 2 * S)], width=5 * S, color=theme["ground"])

    figures = [f for f in (slide.get("figures") or []) if isinstance(f, dict)][:4]
    props = [p for p in (slide.get("props") or []) if isinstance(p, dict)][:4]
    has_board = any((p.get("name") or "").lower() in BIG_PANELS for p in props)
    fig_h = (520 if len(figures) <= 1 else 470 if len(figures) == 2 else 420) * S
    if has_board:
        fig_h = int(fig_h * 0.88)

    # Spread entities that share a slot
    def place(items, default_slots):
        used = {}
        xs = []
        for i, it in enumerate(items):
            pos = it.get("position") or default_slots[min(i, len(default_slots) - 1)]
            x = slot_x(pos, W)
            key = round(x)
            n = used.get(key, 0)
            used[key] = n + 1
            xs.append(x + (n * 170 * S) * (1 if x < W / 2 else -1))
        return xs

    fig_defaults = {1: ["center_left"], 2: ["left", "right"], 3: ["left", "center", "right"]}.get(
        len(figures), ["far_left", "center_left", "center_right", "far_right"])
    if len(figures) == 1 and not props:
        fig_defaults = ["center"]
    fig_xs = place(figures, fig_defaults)
    prop_defaults = ["right", "left", "center", "far_right"] if figures else ["center", "left", "right", "far_left"]
    prop_xs = place(props, prop_defaults)

    # ---------- props (behind figures)
    hidden = anim.get("hidden") or set()
    for pi, (p, x) in enumerate(zip(props, prop_xs)):
        name = (p.get("name") or "").strip().lower()
        label = p.get("label") or ""
        if name in ("board", "whiteboard", "list"):
            hl = {h[2] for h in hidden if h[0] == "line" and h[1] == pi}
            _board(pen, d, x, 600 * S, label, family, theme, S, W, hidden_lines=hl)
            continue
        if ("prop", pi) in hidden:
            continue
        if name == "chart":
            _chart(pen, d, x, 590 * S, p, family, theme, S, W)
            continue
        if name == "logo":
            try:
                lg = Image.open(p.get("_path")).convert("RGBA")
                lg.thumbnail((460 * S, 460 * S), Image.LANCZOS)
                img.paste(lg, (int(x - lg.width / 2), int(580 * S - lg.height / 2)), lg)
            except Exception:
                pass
            continue
        if name == "photo":
            if p.get("_path"):
                _photo(pen, d, img, x, 560 * S, p, family, theme, S, W)
            elif style.get("preview"):
                _sign(pen, d, x, 560 * S, "Real picture: " + str(p.get("query") or "?"), family, theme, S, W)
            continue
        if name in ("sign", "label"):
            _sign(pen, d, x, 560 * S, label or caption, family, theme, S, W)
            continue
        if name in ("text", "number", "big_text", "stat"):
            _sign(pen, d, x, 560 * S, label or "?", family, theme, S, W, big=True)
            continue
        key = resolve_prop(name)
        size = float(p.get("size") or 1.0)
        if key is None:
            _sign(pen, d, x, 560 * S, label or name.replace("_", " ").title(), family, theme, S, W)
            continue
        if key in GROUNDED:
            psz = 380 * S * size
            cy = ground_y - psz * 0.47
        else:
            psz = 300 * S * size
            cy = 590 * S
        draw_prop(pen, key, x, cy, psz, theme["accent"], theme["accent_light"], font_fn)
        if label:
            fl = get_font(38 * S, family, True)
            ly = cy + psz * 0.5 + 34 * S if key not in GROUNDED else cy - psz * 0.55 - 10 * S
            ly = min(ly, ground_y - 10 * S)
            d.text((x, ly), str(label)[:40], font=fl, fill=theme["ink"], anchor="mm")

    # ---------- figures
    looks = figure_looks(slide, style, len(figures))
    for i, (fg, x) in enumerate(zip(figures, fig_xs)):
        facing = (fg.get("facing") or "").lower()
        if facing not in ("left", "right"):
            # face toward the middle of the slide / toward props
            target = prop_xs[0] if prop_xs else W / 2
            if len(figures) > 1 and not props:
                target = W / 2
            facing = "right" if target >= x else "left"
        color = fg.get("color") if style.get("allow_colors", True) else None
        talking = bool(anim.get("talk")) and i == talker_index(slide)
        g_now = draw_figure(pen, fg.get("pose"), x, ground_y, fig_h, facing, fg.get("expression"), color=color,
                    accent_light=theme["accent_light"], talking=talking, blink=bool(anim.get("blink")),
                    alt=bool(anim.get("alt")) and i == talker_index(slide), seed=(seed * 7 + i * 101) % 999983,
                    look=looks[i])
        if style.get("show_host_names") and looks[i] and looks[i].get("name"):
            fn = get_font(30 * S, family, True)
            d.text((x, ground_y + 40 * S), looks[i]["name"], font=fn, fill=looks[i].get("color", theme["ink"]),
                   anchor="mm")
        # anchors (bubbles, held items) use the resting pose so they don't jump between frames
        g = figure_geometry(fg.get("pose"), x, ground_y, fig_h, facing)
        s = g["_facing"]
        hx, hy = g["head"]
        r = g["_head_r"]
        holding = resolve_prop(fg.get("holding")) if ("holding", i) not in hidden else None
        if holding:
            hand = g_now["front_hand"]
            draw_prop(pen, holding, hand[0] + s * 40 * S, hand[1] - 30 * S, 140 * S, theme["accent"],
                      theme["accent_light"], font_fn)
        above = resolve_prop(fg.get("above")) if ("above", i) not in hidden else None
        say = (fg.get("say") or "").strip()
        think = (fg.get("think") or "").strip()
        if above:
            ay = hy - r - 110 * S
            if say or think:
                ay = hy - r - 60 * S
                ax = hx - s * 120 * S
            else:
                ax = hx
            draw_prop(pen, above, ax, ay, 170 * S, theme["accent"], theme["accent_light"], font_fn)
        if say:
            _bubble(pen, d, say, hx, hy - r, s, W, family, theme, S)
        elif think:
            _bubble(pen, d, think, hx, hy - r, s, W, family, theme, S, thought=True)

    if slide.get("_endscreen"):
        _endscreen_boxes(d, theme, S, W)
    _watermark(img, d, style, theme, family, S, W, H)
    return _finish(img, W0, H0, out_path)


def _endscreen_boxes(d, theme, S, W):
    """Faint guides where YouTube's end-screen elements go (2 videos + subscribe)."""
    col = _mix(theme["bg"], theme["ink"], 0.25)
    def dashed_rect(x0, y0, x1, y1):
        step = 28 * S
        for x in range(int(x0), int(x1), int(step)):
            d.line([(x, y0), (min(x + step / 2, x1), y0)], fill=col, width=4 * S)
            d.line([(x, y1), (min(x + step / 2, x1), y1)], fill=col, width=4 * S)
        for y in range(int(y0), int(y1), int(step)):
            d.line([(x0, y), (x0, min(y + step / 2, y1))], fill=col, width=4 * S)
            d.line([(x1, y), (x1, min(y + step / 2, y1))], fill=col, width=4 * S)
    bw, bh = 620 * S, 349 * S
    x0 = W - bw - 110 * S
    dashed_rect(x0, 250 * S, x0 + bw, 250 * S + bh)
    dashed_rect(x0, 650 * S, x0 + bw, 650 * S + bh)
    cx, cy, r = x0 - 220 * S, 560 * S, 120 * S
    for a in range(0, 360, 20):
        d.arc([cx - r, cy - r, cx + r, cy + r], a, a + 10, fill=col, width=4 * S)


def _watermark(img, d, style, theme, family, S, W, H):
    if not style.get("watermark"):
        return
    name = (style.get("channel_name") or "").strip()
    logo = style.get("logo_path") or ""
    x = W - 34 * S
    y = H - 30 * S
    fw = get_font(26 * S, family, True)
    if name:
        d.text((x, y), name, font=fw, fill=_mix(theme["bg"], theme["ink"], 0.45), anchor="rb")
        x -= d.textlength(name, font=fw) + 14 * S
    if logo and os.path.isfile(logo):
        try:
            lg = Image.open(logo).convert("RGBA")
            sz = 56 * S
            lg.thumbnail((sz, sz), Image.LANCZOS)
            alpha = lg.split()[3].point(lambda a: int(a * 0.7))
            lg.putalpha(alpha)
            img.paste(lg, (int(x - lg.width), int(y - lg.height + 6 * S)), lg)
        except Exception:
            pass


def _finish(img, W0, H0, out_path):
    img = img.resize((W0, H0), Image.LANCZOS)
    if out_path:
        img.save(out_path, optimize=False)
    return img
