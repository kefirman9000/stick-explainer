"""Compose a full 16:9 slide from a scene description."""
import hashlib
import json
import math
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
    keep = {k: slide.get(k) for k in ("caption", "figures", "props", "section", "image_prompt", "visual")}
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


def _board(pen, d, x, cy, label, family, theme, S, W):
    lines = [l.strip(" -•*") for l in str(label or "").replace(";", "\n").split("\n") if l.strip()]
    if not lines:
        lines = ["..."]
    lines = lines[:5]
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
    has_board = any((p.get("name") or "").lower() in ("board", "whiteboard", "list") for p in props)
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
    for p, x in zip(props, prop_xs):
        name = (p.get("name") or "").strip().lower()
        label = p.get("label") or ""
        if name in ("board", "whiteboard", "list"):
            _board(pen, d, x, 600 * S, label, family, theme, S, W)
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
                    alt=bool(anim.get("alt")) and i == talker_index(slide), seed=(seed * 7 + i * 101) % 999983)
        # anchors (bubbles, held items) use the resting pose so they don't jump between frames
        g = figure_geometry(fg.get("pose"), x, ground_y, fig_h, facing)
        s = g["_facing"]
        hx, hy = g["head"]
        r = g["_head_r"]
        holding = resolve_prop(fg.get("holding"))
        if holding:
            hand = g_now["front_hand"]
            draw_prop(pen, holding, hand[0] + s * 40 * S, hand[1] - 30 * S, 140 * S, theme["accent"],
                      theme["accent_light"], font_fn)
        above = resolve_prop(fg.get("above"))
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

    return _finish(img, W0, H0, out_path)


def _finish(img, W0, H0, out_path):
    img = img.resize((W0, H0), Image.LANCZOS)
    if out_path:
        img.save(out_path, optimize=False)
    return img
