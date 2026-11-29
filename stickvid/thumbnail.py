"""YouTube thumbnail (1280x720): huge text, a big expressive stick figure, one prop, bold colors."""
import random

from PIL import Image, ImageDraw

from .fonts import get_font
from .slide import THEMES, wrap
from .stickfig import Pen, draw_figure, draw_prop, resolve_prop

THUMB_POSES = [("point", "surprised"), ("scared", "surprised"), ("cheer", "laugh"), ("shrug", "worried"),
               ("think", "thinking")]


def thumb_text(project):
    t = (project.get("thumbnail_text") or "").strip()
    if t:
        return t
    title = project.get("title", "")
    words = [w for w in title.replace(":", " ").split() if w]
    stop = {"the", "a", "an", "of", "and", "how", "why", "what", "is", "to", "in", "on", "for", "that", "your"}
    key = [w for w in words if w.lower() not in stop]
    return " ".join((key or words)[:3]).upper()


def first_prop(project):
    for s in project.get("slides", []):
        for p in s.get("props") or []:
            k = resolve_prop((p or {}).get("name"))
            if k:
                return k
        for f in s.get("figures") or []:
            for k in ("above", "holding"):
                v = resolve_prop((f or {}).get(k))
                if v:
                    return v
    return "question"


def make_thumbnail(project, style, out_path, seed=None):
    S = 2
    W, H = 1280 * S, 720 * S
    theme = dict(THEMES.get(style.get("theme", "Paper"), THEMES["Paper"]))
    if style.get("accent"):
        theme["accent"] = style["accent"]
    family = style.get("font", "Hand (Segoe Print)")
    rng = random.Random(seed if seed is not None else hash(project.get("title", "")))
    img = Image.new("RGB", (W, H), theme["bg"])
    d = ImageDraw.Draw(img)
    # bold accent burst behind the figure
    cx, cy = int(W * 0.76), int(H * 0.58)
    d.ellipse([cx - 420 * S, cy - 330 * S, cx + 420 * S, cy + 330 * S], fill=theme["accent_light"])
    pen = Pen(d, 16 * S, color=theme["ink"], wobble=1.0, seed=rng.randint(0, 9999), bg=theme["bg"])
    pose, expr = THUMB_POSES[rng.randrange(len(THUMB_POSES))]
    look = None
    if style.get("use_host_looks", True):
        from .slide import DEFAULT_LOOKS
        looks = style.get("host_looks") or DEFAULT_LOOKS
        look = looks[0] if looks else None
    draw_figure(pen, pose, cx, H - 40 * S, 640 * S, "left", expr, accent_light=theme["accent_light"],
                seed=rng.randint(0, 9999), look=look)
    draw_prop(pen, first_prop(project), W - 125 * S, 140 * S, 190 * S, theme["accent"], theme["accent_light"],
              lambda s, bold=False: get_font(s, family, bold))
    # huge text, left side, with a thick outline so it reads on phones
    text = thumb_text(project)
    max_w = W * 0.54
    size = 190 * S
    while size > 70 * S:
        f = get_font(size, family, True)
        lines = wrap(d, text, f, max_w)
        if len(lines) <= 3 and all(d.textlength(l, font=f) <= max_w for l in lines):
            break
        size = int(size * 0.92)
    f = get_font(size, family, True)
    lines = wrap(d, text, f, max_w)[:3]
    lh = size * 1.05
    y0 = H / 2 - lh * len(lines) / 2
    for i, l in enumerate(lines):
        fill = theme["accent"] if i == len(lines) - 1 and len(lines) > 1 else theme["ink"]
        d.text((60 * S, y0 + lh * i), l, font=f, fill=fill, stroke_width=10 * S,
               stroke_fill=theme["bg"])
    img = img.resize((1280, 720), Image.LANCZOS)
    img.save(out_path)
    return out_path
