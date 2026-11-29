"""Compose a full 16:9 slide from a scene description."""
import hashlib
import json
import math
import os
import re
from functools import lru_cache

import numpy as np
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
    "Sunny": dict(bg="#fff4dc", ink="#2b2118", accent="#e76f51", accent_light="#ffdcbc", ground="#ecd6a8",
                  sub="#8a7560"),
    "Pastel": dict(bg="#f4f1ff", ink="#262335", accent="#7b61ff", accent_light="#e2dbff", ground="#dcd5f3",
                   sub="#76708f"),
    "Mint": dict(bg="#effaf5", ink="#16302a", accent="#14a37f", accent_light="#c9f0e1", ground="#cfe6dc",
                 sub="#5f7f76"),
    "Blueprint": dict(bg="#1d3b6a", ink="#f1f6ff", accent="#ffd166", accent_light="#2c4f86", ground="#3a5a8c",
                      sub="#a9bddc"),
}
# accents that rotate by section so a long video doesn't stay one colour
SECTION_ACCENTS = ["#e4572e", "#4361ee", "#2a9d8f", "#f08c00", "#9b5de5", "#ef476f", "#118ab2", "#43aa8b"]
SECTION_ACCENTS_DARK = ["#ffd166", "#ff7a59", "#06d6a0", "#8ecae6", "#f78fb3", "#c3a6ff"]


def _is_dark(hexc):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 140


@lru_cache(maxsize=24)
def _backdrop(bg, ground, W, H, ground_y, ground_on, texture):
    """Soft lit page: lighter in the middle, gently darker at the edges, a faint dot grid and a soft floor."""
    dark = _is_dark(bg)
    w, h = 384, 216
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dist = np.sqrt(((xx - w * 0.5) / (w * 0.62)) ** 2 + ((yy - h * 0.42) / (h * 0.7)) ** 2)
    t = np.clip(dist, 0, 1.4) / 1.4  # 0 centre .. 1 corners
    c = np.array([int(bg.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], np.float32)
    light = c + (255 - c) * (0.35 if not dark else 0.10)
    edge = c * (0.90 if not dark else 0.75)
    arr = light[None, None, :] * (1 - t[..., None]) + edge[None, None, :] * t[..., None]
    arr = np.where(t[..., None] < 0.5, light + (c - light) * (t[..., None] / 0.5), c + (edge - c) * ((t[..., None] - 0.5) / 0.5))
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").resize((W, H), Image.BICUBIC)
    d = ImageDraw.Draw(img)
    S = W / 1920
    if ground_on:
        gcol = _mix(bg, ground, 0.45)
        d.rectangle([0, ground_y + 6 * S, W, H], fill=gcol)
        d.line([(0, ground_y + 6 * S), (W, ground_y + 6 * S)], fill=_mix(bg, ground, 0.9), width=int(4 * S))
    if texture:
        dot = _mix(bg, "#000000" if not dark else "#ffffff", 0.07)
        step, r = int(48 * S), max(1, int(2.2 * S))
        for y in range(step, int(ground_y if ground_on else H), step):
            for x in range(step // 2, W, step):
                d.ellipse([x - r, y - r, x + r, y + r], fill=dot)
    return img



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
        tw = max(d.textlength(l, font=f) for l in lines)
        bw2, bh2 = tw + 110 * S, lh * len(lines) + 90 * S
        sh = _mix(theme["bg"], "#000000", 0.12 if not _is_dark(theme["bg"]) else 0.35)
        d.rounded_rectangle([x - bw2 / 2 + 14 * S, cy - bh2 / 2 + 16 * S, x + bw2 / 2 + 14 * S, cy + bh2 / 2 + 16 * S],
                            radius=34 * S, fill=sh)
        d.rounded_rectangle([x - bw2 / 2, cy - bh2 / 2, x + bw2 / 2, cy + bh2 / 2], radius=34 * S,
                            fill=_mix(theme["bg"], theme["accent"], 0.12), outline=theme["ink"],
                            width=max(2, pen.w // 2))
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


BIG_PANELS = ("board", "whiteboard", "list", "chart", "photo", "steps", "cycle", "venn", "pictogram", "gauge",
              "quote", "compare", "pros_cons", "pyramid", "definition")


def resolve_any(name, style=None):
    """A built-in doodle prop, else a Lucide icon ("icon:castle"), else None."""
    if not name:
        return None
    n = str(name)
    if n.startswith("icon:"):
        return n if (style or {}).get("icons", True) else None
    key = resolve_prop(n)
    if key or not (style or {}).get("icons", True):
        return key
    from .icons import find
    ic = find(n)
    return "icon:" + ic if ic else None


def draw_any(pen, key, x, y, size, theme, font_fn):
    if key.startswith("icon:"):
        from .icons import draw as draw_icon
        draw_icon(pen, key[5:], x, y, size * 0.8, ink=theme["ink"], fill=theme["accent_light"])
    else:
        draw_prop(pen, key, x, y, size, theme["accent"], theme["accent_light"], font_fn)


def balanced_positions(figures, props, W, fig_xs, prop_xs):
    """A steady, balanced layout: figures on the left every time (no flipping between slides), the graphic
    toward the middle, big charts and diagrams using the free width. Returns (fig_xs, prop_xs, wide panel?)."""
    nf, npr = len(figures), len(props)
    names = [(p.get("name") or "").lower() for p in props]
    big = [i for i, n in enumerate(names) if n in BIG_PANELS or _is_diagram(n)]
    part2 = [i for i, p in enumerate(props) if p.get("_part") == 2]
    X = lambda f: f * W  # noqa: E731
    if nf > 2 or npr > 3:
        return fig_xs, prop_xs, not figures
    if part2:  # question on the left, answer on the right
        fx = [X(0.11), X(0.25)][:nf]
        p1 = [i for i in range(npr) if i not in part2]
        xs = [0.0] * npr
        big2 = any(i in big for i in part2)
        for k, i in enumerate(p1):
            xs[i] = X(0.27 if big2 else ([0.37, 0.24][k] if len(p1) <= 2 else 0.3))
        slots2 = [0.70] if len(part2) == 1 else [0.62, 0.84]
        for k, i in enumerate(part2):
            xs[i] = X(0.68 if i in big else slots2[min(k, len(slots2) - 1)])
        return fx, xs, False
    if big:
        others = [i for i in range(npr) if i not in big[:1]]
        xs = [0.0] * npr
        if nf == 0:
            xs[big[0]] = X(0.5)
            for k, i in enumerate(others):
                xs[i] = X([0.12, 0.88][k % 2])
            return [], xs, True
        if nf == 1:
            xs[big[0]] = X(0.6)
            for i in others:
                xs[i] = X(0.27)
            return [X(0.11)], xs, True
        xs[big[0]] = X(0.5)
        for i in others:
            xs[i] = X(0.5)
        return [X(0.11), X(0.89)], xs, False
    if nf == 0:
        xs = {1: [0.5], 2: [0.33, 0.67], 3: [0.2, 0.5, 0.8]}.get(npr, [])
        return [], [X(v) for v in xs], True
    if nf == 1:
        f, xs = {0: (0.5, []), 1: (0.36, [0.64]), 2: (0.5, [0.22, 0.78]), 3: (0.4, [0.15, 0.66, 0.86])}[npr]
        return [X(f)], [X(v) for v in xs], False
    f, xs = {0: ([0.3, 0.7], []), 1: ([0.24, 0.76], [0.5]), 2: ([0.2, 0.8], [0.42, 0.58]),
             3: ([0.15, 0.85], [0.33, 0.5, 0.67])}[npr]
    return [X(v) for v in f], [X(v) for v in xs], False


def _is_diagram(name):
    from .diagrams import resolve
    return bool(resolve(name))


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


def photo_style(p, props, style):
    """framed | polaroid | full for one photo. 'mixed' rotates through them so photos don't all look alike;
    full screen only for a landscape photo that is the slide's only graphic."""
    want = (style or {}).get("photo_style", "mixed")
    try:
        with Image.open(p.get("_path")) as im:
            aspect = im.width / max(1, im.height)
    except Exception:
        aspect = 1.0
    others = [q for q in props if q is not p and (q.get("name") or "").lower() in BIG_PANELS]
    can_full = aspect >= 1.25 and not others and not p.get("_part")
    if want in ("framed", "polaroid"):
        return want
    if want == "full":
        return "full" if can_full else "polaroid"
    h = int(hashlib.md5(str(p.get("_path") or p.get("query")).encode()).hexdigest()[:6], 16) % 10
    if h < 3 and can_full:
        return "full"
    return "polaroid" if h < 6 else "framed"


def _credit_strip(img, d, text, x1, y1, family, S, maxw):
    fc = get_font(17 * S, family, False)
    text = fit_credit(d, text, fc, maxw)
    tw = d.textlength(text, font=fc)
    box = (int(x1 - tw - 24 * S), int(y1 - 30 * S), int(x1), int(y1))
    region = img.crop(box).convert("RGBA")
    img.paste(Image.alpha_composite(region, Image.new("RGBA", region.size, (0, 0, 0, 120))).convert("RGB"), box[:2])
    d.text((x1 - 12 * S, y1 - 15 * S), text, font=fc, fill="#ffffff", anchor="rm")


@lru_cache(maxsize=16)
def _polaroid_card(path, S, angle, caption, credit, family, show_credit):
    """A tilted instant photo with a soft shadow, the caption handwritten on its white strip (RGBA, cached:
    the same card is reused for every animation frame)."""
    ph = Image.open(path).convert("RGB")
    maxw, maxh = 760 * S, 500 * S
    r = min(maxw / ph.width, maxh / ph.height)
    ph = ph.resize((max(1, int(ph.width * r)), max(1, int(ph.height * r))), Image.LANCZOS)
    side, bottom = 24 * S, (112 if caption else 70) * S
    cw, ch = ph.width + side * 2, ph.height + side + bottom
    card = Image.new("RGB", (cw, ch), "#fdfcf8")
    card.paste(ph, (side, side))
    cd = ImageDraw.Draw(card)
    cd.rectangle([0, 0, cw - 1, ch - 1], outline="#e2ded3", width=max(1, S))
    if credit and show_credit:
        from .commons import short_credit
        _credit_strip(card, cd, short_credit(credit), side + ph.width, side + ph.height, "", S, ph.width * 0.92)
    if caption:
        hand = "Hand (Segoe Print)"
        f, lines, size = fit_text(cd, caption, hand, cw - 2 * side, 2, int(36 * S), int(24 * S), bold=False)
        lh = size * 1.15
        y = side + ph.height + bottom / 2 - lh * (len(lines) - 1) / 2
        for k, l in enumerate(lines):
            cd.text((cw / 2, y + lh * k), l, font=f, fill="#3a3a3a", anchor="mm")
    pad = 40 * S
    out = Image.new("RGBA", (cw + pad * 2, ch + pad * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", out.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle([pad + 10 * S, pad + 16 * S, pad + cw + 10 * S, pad + ch + 16 * S],
                                     fill=(0, 0, 0, 90))
    out = Image.alpha_composite(out, shadow.filter(ImageFilter.GaussianBlur(12 * S)))
    out.paste(card, (pad, pad))
    return out.rotate(angle, resample=Image.BICUBIC, expand=True)


def _polaroid(img, x, cy, p, family, theme, S, W, show_credit=True):
    path = p.get("_path")
    if not path:
        return
    caption = str(p.get("label") or p.get("_caption") or "")
    angle = ((int(hashlib.md5(path.encode()).hexdigest()[:4], 16) % 7) - 3) * 1.2 or 2.0
    card = _polaroid_card(path, S, angle, caption, str(p.get("_credit") or ""), family, show_credit)
    x0 = int(max(20 * S, min(W - card.width - 20 * S, x - card.width / 2)))
    img.paste(card, (x0, int(cy - card.height / 2)), card)


@lru_cache(maxsize=8)
def _fullscreen_base(path, W, H):
    """The photo filling the frame, with soft shading top and bottom so text stays readable (cached)."""
    ph = Image.open(path).convert("RGB")
    r = max(W / ph.width, H / ph.height)
    ph = ph.resize((int(ph.width * r + 1), int(ph.height * r + 1)), Image.LANCZOS)
    left, top = (ph.width - W) // 2, (ph.height - H) // 3
    base = ph.crop((left, top, left + W, top + H)).convert("RGBA")
    grad = Image.new("L", (1, 256))
    for yy in range(256):
        t = yy / 255
        grad.putpixel((0, yy), int(150 * max(0, 1 - t / 0.28) ** 1.6 + 190 * max(0, (t - 0.62) / 0.38) ** 1.4))
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shade.putalpha(grad.resize((W, H), Image.BICUBIC))
    return Image.alpha_composite(base, shade).convert("RGB")


def _fullscreen_slide(p, caption, section, style, theme, family, S, W, H, W0, H0, out_path):
    """Documentary look: the photo fills the frame; headline on top, caption and credit at the bottom — all
    inside the area the camera push never crops."""
    img = _fullscreen_base(p["_path"], W, H).copy()
    d = ImageDraw.Draw(img)
    top_y = 60 * S
    if section and style.get("show_section", True):
        fs = get_font(26 * S, family, True)
        txt = section.upper()
        tw = d.textlength(txt, font=fs)
        d.rounded_rectangle([44 * S, 30 * S, 44 * S + tw + 40 * S, 72 * S], radius=21 * S, fill=theme["accent"])
        d.text((64 * S, 51 * S), txt, font=fs, fill=theme["bg"] if _is_dark(theme["accent"]) else "#1d1d1f",
               anchor="lm")
        top_y = 96 * S
    if caption:
        f, lines, size = fit_text(d, caption, family, W * 0.86, 2, int(76 * S), int(42 * S))
        lh = size * 1.18
        for i, l in enumerate(lines):
            for dx, dy in ((3, 4), (0, 2)):  # a soft drop shadow so white text reads on any photo
                d.text((W / 2 + dx * S, top_y + lh * i + lh / 2 + dy * S), l, font=f, fill="#000000", anchor="mm")
            d.text((W / 2, top_y + lh * i + lh / 2), l, font=f, fill="#ffffff", anchor="mm")
    cap = str(p.get("label") or p.get("_caption") or "")
    if cap:
        fc, lines, size = fit_text(d, cap, family, W * 0.5, 2, int(38 * S), int(26 * S), bold=False)
        lh = size * 1.2
        base = H * 0.905
        for k, l in enumerate(lines):
            d.text((W * 0.085, base - lh * (len(lines) - 1 - k)), l, font=fc, fill="#ffffff", anchor="ls")
    if p.get("_credit") and style.get("credits_on_screen", True):
        from .commons import short_credit
        _credit_strip(img, d, short_credit(p["_credit"]), W * 0.915, H * 0.915, family, S, W * 0.4)
    _watermark(img, d, style, theme, family, S, W, H)
    return _finish(img, W0, H0, out_path)


def _photo(pen, d, img, x, cy, p, family, theme, S, W, show_credit=True):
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
    fw, fh = ph.width + border * 2, ph.height + border * 2
    x0 = int(max(30 * S, min(W - fw - 30 * S, x - fw / 2)))
    y0 = int(cy - fh / 2)
    d.rectangle([x0 + 14 * S, y0 + 14 * S, x0 + fw + 14 * S, y0 + fh + 14 * S], fill=_mix(theme["bg"], "#000000", 0.18))
    d.rectangle([x0, y0, x0 + fw, y0 + fh], fill="#ffffff", outline=theme["ink"], width=max(2, pen.w // 3))
    img.paste(ph, (x0 + border, y0 + border))
    credit = str(p.get("_credit") or "")
    if credit and show_credit:  # in the photo's own bottom-right corner, like a printed photo credit
        fc = get_font(17 * S, family, False)
        from .commons import short_credit
        text = fit_credit(d, short_credit(credit), fc, ph.width * 0.92 - 24 * S)
        tw = d.textlength(text, font=fc)
        px1, py1 = x0 + border + ph.width, y0 + border + ph.height
        box = (int(px1 - tw - 24 * S), int(py1 - 30 * S), int(px1), int(py1))
        region = img.crop(box).convert("RGBA")
        shade = Image.new("RGBA", region.size, (0, 0, 0, 120))
        img.paste(Image.alpha_composite(region, shade).convert("RGB"), box[:2])
        d.text((px1 - 12 * S, py1 - 15 * S), text, font=fc, fill="#ffffff", anchor="rm")
    for tx in (x0 + fw * 0.2, x0 + fw * 0.8):  # tape
        d.polygon([(tx - 50 * S, y0 - 14 * S), (tx + 50 * S, y0 - 20 * S), (tx + 52 * S, y0 + 16 * S),
                   (tx - 48 * S, y0 + 22 * S)], fill="#f3e3a3")
    label = p.get("label") or p.get("_caption")
    if label and label != p.get("query"):  # what the photo shows, under the frame like a printed caption
        fl, lines, size = fit_text(d, str(label), family, fw, 2, int(34 * S), int(22 * S), bold=bool(p.get("label")))
        lh = size * 1.2
        for k, l in enumerate(lines):
            d.text((x0 + fw / 2, y0 + fh + 30 * S + lh * (k + 0.5)), l, font=fl, fill=theme["ink"], anchor="mm")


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
        lab = " ".join(str(p.get(k) or "") for k in ("label", "title", "query", "term", "left", "right", "by"))
        lab += " " + " ".join(str(x) for k in ("items", "left_items", "right_items") for x in (p.get(k) or []))
        words |= {w for w in re.findall(r"[\w'%$.-]+", lab.lower()) if len(w) > 3 or any(ch.isdigit() for ch in w)}
        for it in p.get("data") or []:
            if isinstance(it, dict):
                words |= {str(it.get("label", "")).lower()}
        items.append({"id": ("prop", i), "words": sorted(w for w in words if w), "order": 0})
    if slide.get("_part2_at"):
        items.append({"id": ("part", 2), "words": [], "order": 0, "at": int(slide["_part2_at"])})
        for it in items:
            pid = it["id"]
            if pid[0] == "prop" and props[pid[1]].get("_part") == 2:
                it["after_part"] = True
    for fi, f in enumerate([f for f in (slide.get("figures") or []) if isinstance(f, dict)][:4]):
        for k in ("above", "holding"):
            v = resolve_prop(f.get(k))
            if v:
                words = {v, v.replace("_", " ")} | {a.replace("_", " ") for a, t in PROP_ALIASES.items() if t == v}
                items.append({"id": (k, fi), "words": sorted(words), "order": 0})
    return items


def layout(slide, style, W=3840, S=2):
    """Where figures and props stand: (figures, props, fig_xs, prop_xs, wide panel?, figure height)."""
    style = style or {}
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
    panel_wide = not figures
    if style.get("balanced", True):
        fig_xs, prop_xs, panel_wide = balanced_positions(figures, props, W, fig_xs, prop_xs)
    return figures, props, fig_xs, prop_xs, panel_wide, fig_h


def camera_focus(slide, style, target):
    """0..1 across the slide: where the camera should lean for reveal id `target` (("prop", i))."""
    W = 3840
    _, props, _, prop_xs, _, _ = layout(slide, style, W, 2)
    if target and target[0] == "prop" and target[1] < len(prop_xs):
        return max(0.0, min(1.0, prop_xs[target[1]] / W))
    return 0.5


def _safe(fn, *a, **k):
    """Draw one thing; if it fails, leave it off the slide instead of stopping the whole video."""
    try:
        return fn(*a, **k)
    except Exception as e:  # noqa: BLE001
        import sys
        import traceback
        print(f"Skipped a graphic ({getattr(fn, '__name__', fn)}): {e}", file=sys.stderr)
        traceback.print_exc(limit=2, file=sys.stderr)
        return None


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
    sec_name = (slide.get("section") or "").strip()
    if style.get("accent"):
        theme["accent"] = style["accent"]
        theme["accent_light"] = _mix(theme["bg"], theme["accent"], 0.22)
    elif style.get("section_colors", True) and sec_name:
        pal = SECTION_ACCENTS_DARK if _is_dark(theme["bg"]) else SECTION_ACCENTS
        theme["accent"] = pal[int(hashlib.md5(sec_name.lower().encode()).hexdigest()[:6], 16) % len(pal)]
        theme["accent_light"] = _mix(theme["bg"], theme["accent"], 0.22)
    family = style.get("font", "Hand (Segoe Print)")
    if seed is None:
        seed = int(hashlib.md5(json.dumps(slide, sort_keys=True).encode()).hexdigest()[:8], 16)

    ground_y = 960 * S
    if style.get("backdrop", True):
        img = _backdrop(theme["bg"], theme["ground"], W, H, ground_y, bool(style.get("ground_line", True)),
                        style.get("texture", True)).copy()
    else:
        img = Image.new("RGB", (W, H), theme["bg"])
    d = ImageDraw.Draw(img)
    pen = Pen(d, width=11 * S, color=theme["ink"], wobble=style.get("wobble", 1.0), seed=seed, bg=theme["bg"])
    font_fn = lambda size, bold=False: get_font(size, family, bold)

    hidden = anim.get("hidden") or set()
    caption = (slide.get("caption") or "").strip()
    if slide.get("caption2") and ("part", 2) not in hidden:
        caption = str(slide["caption2"]).strip()  # a question-and-answer slide, after the answer starts
    section = (slide.get("section") or "").strip()
    show_caption = style.get("show_captions", True) and caption

    all_props = [p for p in (slide.get("props") or []) if isinstance(p, dict)][:4]
    fullp = next((p for p in all_props if (p.get("name") or "") == "photo" and p.get("_path")
                  and photo_style(p, all_props, style) == "full"), None) if background is None else None
    if fullp is not None:
        return _fullscreen_slide(fullp, caption if show_caption else "", section, style, theme, family, S, W, H,
                                 W0, H0, out_path)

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
        fs = get_font(26 * S, family, True)
        txt = section.upper()
        tw = d.textlength(txt, font=fs)
        d.rounded_rectangle([44 * S, 30 * S, 44 * S + tw + 40 * S, 72 * S], radius=21 * S, fill=theme["accent"])
        d.text((64 * S, 51 * S), txt, font=fs, fill=theme["bg"] if _is_dark(theme["accent"]) else "#1d1d1f",
               anchor="lm")
        top_y = 96 * S
    if show_caption:
        f, lines, size = fit_text(d, caption, family, W * 0.86, 2, int(76 * S), int(42 * S))
        lh = size * 1.18
        # marker-pen highlight behind the last line, like someone went over it with a highlighter
        last = lines[-1]
        lw = d.textlength(last, font=f)
        ly = top_y + lh * (len(lines) - 1) + lh / 2
        hl = _mix(theme["bg"], theme["accent"], 0.32 if not _is_dark(theme["bg"]) else 0.28)
        hx0, hx1 = W / 2 - lw / 2 - 18 * S, W / 2 + lw / 2 + 18 * S
        d.polygon([(hx0, ly + size * 0.02), (hx1, ly - size * 0.04), (hx1 + 6 * S, ly + size * 0.46),
                   (hx0 - 4 * S, ly + size * 0.50)], fill=hl)
        for i, l in enumerate(lines):
            d.text((W / 2, top_y + lh * i + lh / 2), l, font=f, fill=theme["ink"], anchor="mm")

    if style.get("ground_line", True) and not style.get("backdrop", True):
        pen.line([(70 * S, ground_y + 8 * S), (W - 70 * S, ground_y + 2 * S)], width=5 * S, color=theme["ground"])
    shadow = _mix(theme["bg"], "#000000", 0.12 if not _is_dark(theme["bg"]) else 0.35)

    figures, props, fig_xs, prop_xs, panel_wide, fig_h = layout(slide, style, W, S)

    # ---------- props (behind figures)
    for pi, (p, x) in enumerate(zip(props, prop_xs)):
        if p.get("_part") == 2 and ("part", 2) in hidden:
            continue
        name = (p.get("name") or "").strip().lower()
        label = p.get("label") or ""
        if name in ("board", "whiteboard", "list"):
            hl = {h[2] for h in hidden if h[0] == "line" and h[1] == pi}
            _safe(_board, pen, d, x, 600 * S, label, family, theme, S, W, hidden_lines=hl)
            continue
        if ("prop", pi) in hidden:
            continue
        from . import diagrams
        grow = (anim.get("grow") or {}).get(("prop", pi), 1.0)
        if name == "kinetic" and not style.get("kinetic", True):
            grow = 1.0  # moving text switched off: the whole line at once
        if diagrams.resolve(name):
            _safe(diagrams.draw, pen, d, x, 590 * S, p, family, theme, S, W, wide=panel_wide, t=grow)
            continue
        if name == "chart":
            from .charts import draw_chart
            _safe(draw_chart, pen, d, x, 590 * S, p, family, theme, S, W, wide=panel_wide, t=grow)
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
                if photo_style(p, props, style) == "polaroid":
                    _safe(_polaroid, img, x, 575 * S, p, family, theme, S, W,
                          show_credit=style.get("credits_on_screen", True))
                else:
                    _safe(_photo, pen, d, img, x, 560 * S, p, family, theme, S, W,
                          show_credit=style.get("credits_on_screen", True))
            elif style.get("preview"):
                _safe(_sign, pen, d, x, 560 * S, "Real picture: " + str(p.get("query") or "?"), family, theme, S, W)
            continue
        if name in ("sign", "label"):
            _safe(_sign, pen, d, x, 560 * S, label or caption, family, theme, S, W)
            continue
        if name in ("text", "number", "big_text", "stat"):
            _safe(_sign, pen, d, x, 560 * S, label or "?", family, theme, S, W, big=True)
            continue
        key = resolve_any(name, style)
        size = float(p.get("size") or 1.0)
        if key is None:
            _safe(_sign, pen, d, x, 560 * S, label or name.replace("_", " ").title(), family, theme, S, W)
            continue
        if key in GROUNDED:
            psz = 400 * S * size
            cy = ground_y - psz * 0.47
            d.ellipse([x - psz * 0.45, ground_y - 10 * S, x + psz * 0.45, ground_y + 22 * S], fill=shadow)
        else:
            psz = 330 * S * size
            cy = 590 * S
            br = psz * 0.68
            d.ellipse([x - br, cy - br, x + br, cy + br], fill=_mix(theme["bg"], theme["accent"], 0.13))
        _safe(draw_any, pen, key, x, cy, psz, theme, font_fn)
        if label or key.startswith("icon:"):
            label = label or name.replace("_", " ").replace("icon:", "").title()
            fl = get_font(38 * S, family, True)
            ly = cy + psz * 0.5 + 34 * S if key not in GROUNDED else cy - psz * 0.55 - 10 * S
            ly = min(ly, ground_y - 10 * S)
            d.text((x, ly), str(label)[:40], font=fl, fill=theme["ink"], anchor="mm")

    # ---------- figures
    looks = figure_looks(slide, style, len(figures))
    for x in fig_xs:
        d.ellipse([x - fig_h * 0.2, ground_y - 8 * S, x + fig_h * 0.2, ground_y + 18 * S], fill=shadow)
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
        holding = resolve_any(fg.get("holding"), style) if ("holding", i) not in hidden else None
        if holding:
            hand = g_now["front_hand"]
            _safe(draw_any, pen, holding, hand[0] + s * 40 * S, hand[1] - 30 * S, 140 * S, theme, font_fn)
        above = resolve_any(fg.get("above"), style) if ("above", i) not in hidden else None
        say = (fg.get("say") or "").strip()
        think = (fg.get("think") or "").strip()
        if above:
            ay = hy - r - 110 * S
            if say or think:
                ay = hy - r - 60 * S
                ax = hx - s * 120 * S
            else:
                ax = hx
            _safe(draw_any, pen, above, ax, ay, 170 * S, theme, font_fn)
        if say:
            _safe(_bubble, pen, d, say, hx, hy - r, s, W, family, theme, S)
        elif think:
            _safe(_bubble, pen, d, think, hx, hy - r, s, W, family, theme, S, thought=True)

    if slide.get("_endscreen"):
        _endscreen_boxes(d, theme, S, W)
    _watermark(img, d, style, theme, family, S, W, H)
    crop = None
    cam = anim.get("cam")
    if cam and cam[0][0] == "prop" and cam[0][1] < len(prop_xs):
        from .charts import ease
        z = 1 + 0.08 * ease(cam[1])
        cw, ch = W / z, H / z
        fx = W / 2 + (prop_xs[cam[0][1]] - W / 2) * 0.7
        cx0 = max(0, min(W - cw, fx - cw / 2))
        crop = (int(cx0), 0, int(cx0 + cw), int(ch))  # top edge fixed: the headline never gets cut off
    return _finish(img, W0, H0, out_path, crop)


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


def fit_credit(d, credit, font, maxw):
    """Shorten a credit to fit, cutting the author's name, never the license."""
    if d.textlength(credit, font=font) <= maxw:
        return credit
    if " · " in credit:  # "Photo: Jane Doe · CC BY 4.0"
        head, lic = credit.rsplit(" · ", 1)
        while len(head) > 8 and d.textlength(head + "… · " + lic, font=font) > maxw:
            head = head[:-1]
        return head.rstrip() + "… · " + lic
    parts = credit.split(", ")
    if len(parts) >= 3:
        tail = ", " + ", ".join(parts[-2:])
        who = ", ".join(parts[:-2])
        while who and d.textlength(who + "…" + tail, font=font) > maxw:
            who = who[:-1]
        return (who.rstrip() + "…" if who else "") + tail
    return credit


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


def _finish(img, W0, H0, out_path, crop=None):
    if crop:
        img = img.crop(crop)
    img = img.resize((W0, H0), Image.LANCZOS)
    if out_path:
        img.save(out_path, optimize=False)
    return img
