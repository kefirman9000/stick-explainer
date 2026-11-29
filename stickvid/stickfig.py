"""Procedural, hand-drawn looking stick figures and props drawn with Pillow.

Angles: 0 = pointing straight down, 90 = pointing toward the way the figure
faces, 180 = straight up, -90 = pointing behind the figure.
"""
import math
import random

# ---------------------------------------------------------------- poses
# lean: torso tilt (positive = forward). arms/legs: (upper, lower) angles.
# "front" limbs are on the side the figure faces.
POSES = {
    "stand":      dict(lean=0,  front_arm=(22, 12),   back_arm=(-22, -12),   front_leg=(10, 6),   back_leg=(-10, -6)),
    "wave":       dict(lean=0,  front_arm=(125, 165), back_arm=(-22, -12),   front_leg=(10, 6),   back_leg=(-10, -6)),
    "point":      dict(lean=4,  front_arm=(88, 92),   back_arm=(-22, -12),   front_leg=(10, 6),   back_leg=(-10, -6)),
    "point_up":   dict(lean=0,  front_arm=(135, 168), back_arm=(-22, -12),   front_leg=(10, 6),   back_leg=(-10, -6)),
    "present":    dict(lean=0,  front_arm=(70, 115),  back_arm=(-22, -12),   front_leg=(10, 6),   back_leg=(-10, -6)),
    "explain":    dict(lean=0,  front_arm=(45, 115),  back_arm=(-45, -115), front_leg=(10, 6),   back_leg=(-10, -6)),
    "think":      dict(lean=0,  front_arm=(30, 165),  back_arm=(40, 95),    front_leg=(10, 6),   back_leg=(-10, -6), head_tilt=8),
    "cheer":      dict(lean=0,  front_arm=(125, 155), back_arm=(-125, -155), front_leg=(14, 8),  back_leg=(-14, -8)),
    "jump":       dict(lean=0,  front_arm=(125, 160), back_arm=(-125, -160), front_leg=(40, -10), back_leg=(-40, 10), lift=0.08),
    "shrug":      dict(lean=0,  front_arm=(55, 140),  back_arm=(-55, -140), front_leg=(10, 6),   back_leg=(-10, -6)),
    "sad":        dict(lean=10, front_arm=(18, 10),   back_arm=(-14, -8),    front_leg=(6, 4),    back_leg=(-6, -4), head_tilt=22),
    "facepalm":   dict(lean=8,  front_arm=(20, 170),  back_arm=(-8, -4),    front_leg=(10, 6),   back_leg=(-10, -6), head_tilt=15),
    "walk":       dict(lean=4,  front_arm=(-25, -10), back_arm=(25, 45),    front_leg=(25, 10),  back_leg=(-22, -45)),
    "run":        dict(lean=14, front_arm=(-45, 30),  back_arm=(60, 140),   front_leg=(55, 0),   back_leg=(-35, -95)),
    "sit":        dict(lean=-4, front_arm=(30, 80),   back_arm=(20, 70),    front_leg=(90, 0),   back_leg=(85, -4), chair=True),
    "hold":       dict(lean=0,  front_arm=(40, 95),   back_arm=(30, 90),    front_leg=(10, 6),   back_leg=(-10, -6)),
    "carry":      dict(lean=-6, front_arm=(120, 172), back_arm=(-120, -172),  front_leg=(10, 6),   back_leg=(-10, -6)),
    "scared":     dict(lean=-10, front_arm=(115, 165), back_arm=(-115, -165), front_leg=(18, 8), back_leg=(-18, -8)),
    "angry":      dict(lean=6,  front_arm=(35, -60),  back_arm=(-35, 60),   front_leg=(16, 8),   back_leg=(-16, -8)),
    "lie":        dict(lean=-90, front_arm=(70, 100), back_arm=(110, 85), front_leg=(92, 92), back_leg=(86, 88), lying=True),
    "type":       dict(lean=8,  front_arm=(40, 90),   back_arm=(30, 88),    front_leg=(90, 0),   back_leg=(85, -4), chair=True),
    "kneel":      dict(lean=0,  front_arm=(60, 120),  back_arm=(-22, -12),   front_leg=(90, 0),   back_leg=(-5, -90)),
}
POSE_ALIASES = {
    "standing": "stand", "idle": "stand", "neutral": "stand", "talk": "explain", "talking": "explain",
    "waving": "wave", "hello": "wave", "pointing": "point", "thinking": "think", "wonder": "think",
    "happy": "cheer", "celebrate": "cheer", "excited": "jump", "confused": "shrug", "dunno": "shrug",
    "walking": "walk", "running": "run", "sitting": "sit", "holding": "hold", "lift": "carry",
    "afraid": "scared", "surprised": "scared", "frustrated": "angry", "mad": "angry", "sleep": "lie",
    "lying": "lie", "typing": "type", "work": "type", "working": "type", "computer": "type",
    "presenting": "present", "teach": "present", "teaching": "present", "upset": "sad", "tired": "sad",
}
EXPRESSIONS = ["happy", "neutral", "sad", "surprised", "angry", "thinking", "worried", "laugh", "wink"]
EXPR_ALIASES = {"smile": "happy", "joy": "happy", "excited": "laugh", "shocked": "surprised",
                "confused": "worried", "scared": "surprised", "mad": "angry", "curious": "thinking"}
POSE_DEFAULT_EXPR = {"sad": "sad", "facepalm": "sad", "think": "thinking", "cheer": "laugh",
                     "jump": "laugh", "scared": "surprised", "angry": "angry", "shrug": "worried"}


def resolve_pose(name):
    n = (name or "stand").strip().lower().replace(" ", "_").replace("-", "_")
    n = POSE_ALIASES.get(n, n)
    return n if n in POSES else "stand"


def resolve_expr(name, pose):
    n = (name or "").strip().lower()
    n = EXPR_ALIASES.get(n, n)
    if n in EXPRESSIONS:
        return n
    return POSE_DEFAULT_EXPR.get(pose, "happy")


# ---------------------------------------------------------------- pen
class Pen:
    """Draws slightly wobbly, round-capped lines so everything looks hand drawn."""

    def __init__(self, draw, width, color="#1d1d1f", wobble=1.0, seed=0, bg="#fbfaf6"):
        self.d = draw
        self.w = max(1, int(width))
        self.color = color
        self.wobble = wobble
        self.rng = random.Random(seed)
        self.bg = bg

    def _wob(self, pts, amp):
        if self.wobble <= 0 or amp <= 0:
            return pts
        out = []
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            L = math.hypot(x1 - x0, y1 - y0)
            n = max(2, int(L / (self.w * 3)))
            nx, ny = (-(y1 - y0) / L, (x1 - x0) / L) if L else (0, 0)
            ph, fr = self.rng.uniform(0, 6.28), self.rng.uniform(0.6, 1.4)
            a = amp * self.wobble * min(1.0, L / (self.w * 12))
            for k in range(n + (1 if i == len(pts) - 2 else 0)):
                t = k / n
                off = math.sin(t * math.pi) * math.sin(ph + t * math.pi * fr) * a
                out.append((x0 + (x1 - x0) * t + nx * off, y0 + (y1 - y0) * t + ny * off))
        return out

    def line(self, pts, width=None, color=None, wob=True):
        w = int(width or self.w)
        c = color or self.color
        pts = [tuple(p) for p in pts]
        if wob:
            pts = self._wob(pts, w * 0.45)
        if len(pts) >= 2:
            self.d.line(pts, fill=c, width=w, joint="curve")
        r = w / 2.0
        for p in (pts[0], pts[-1]):
            self.d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=c)

    def circle(self, cx, cy, r, width=None, color=None, fill=None):
        w = int(width or self.w)
        pts = []
        start = self.rng.uniform(0, 6.28)
        n = 40
        for k in range(n + 2):
            a = start + k / n * 2 * math.pi
            rr = r * (1 + (0.025 * self.wobble) * math.sin(a * 2 + start))
            pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
        if fill:
            self.d.polygon(pts, fill=fill)
        self.d.line(pts, fill=color or self.color, width=w, joint="curve")

    def dot(self, cx, cy, r, color=None):
        self.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color or self.color)

    def poly(self, pts, fill=None, width=None, color=None, closed=True):
        pts = [tuple(p) for p in pts]
        if fill:
            self.d.polygon(pts, fill=fill)
        self.line(pts + ([pts[0]] if closed else []), width=width, color=color)

    def rect(self, x0, y0, x1, y1, fill=None, width=None, color=None, radius=0):
        if radius:
            if fill:
                self.d.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill)
            self.d.rounded_rectangle([x0, y0, x1, y1], radius=radius, outline=color or self.color,
                                     width=int(width or self.w))
        else:
            self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill=fill, width=width, color=color)

    def arc(self, cx, cy, rx, ry, a0, a1, width=None, color=None, steps=18):
        pts = [(cx + math.cos(math.radians(a0 + (a1 - a0) * k / steps)) * rx,
                cy + math.sin(math.radians(a0 + (a1 - a0) * k / steps)) * ry) for k in range(steps + 1)]
        self.line(pts, width=width, color=color, wob=False)


def _dir(angle):
    a = math.radians(angle)
    return math.sin(a), math.cos(a)


# ---------------------------------------------------------------- figure
def figure_geometry(pose_name, x, ground_y, H, facing="right", alt=False):
    """Return joint positions for a figure whose feet touch ground_y.
    alt=True gives a slightly different gesture of the same pose (used to animate talking)."""
    p = dict(POSES[resolve_pose(pose_name)])
    if alt and not p.get("lying") and not p.get("chair"):
        fu, fl = p["front_arm"]
        bu, bl = p["back_arm"]
        p["front_arm"] = (fu + 9, fl + 16)
        p["back_arm"] = (bu - 5, bl - 9)
        p["head_tilt"] = p.get("head_tilt", 0) + 4
    s = 1 if facing != "left" else -1
    head_r = 0.095 * H
    torso, ua, la, ul, ll = 0.30 * H, 0.15 * H, 0.14 * H, 0.19 * H, 0.18 * H

    def v(angle, length):
        dx, dy = _dir(angle * s)
        return dx * length, dy * length

    hip = (0.0, 0.0)
    lean = p["lean"] * s
    tdx, tdy = math.sin(math.radians(lean)), -math.cos(math.radians(lean))
    neck = (hip[0] + tdx * torso, hip[1] + tdy * torso)
    shoulder = (hip[0] + tdx * torso * 0.86, hip[1] + tdy * torso * 0.86)
    tilt = p.get("head_tilt", 0) * s
    ha = math.radians(lean + tilt)
    head = (neck[0] + math.sin(ha) * (head_r * 1.12), neck[1] - math.cos(ha) * (head_r * 1.12))

    j = {"hip": hip, "neck": neck, "shoulder": shoulder, "head": head}
    for side in ("front", "back"):
        u, l = p[side + "_arm"]
        e = (shoulder[0] + v(u, ua)[0], shoulder[1] + v(u, ua)[1])
        h = (e[0] + v(l, la)[0], e[1] + v(l, la)[1])
        j[side + "_elbow"], j[side + "_hand"] = e, h
        u, l = p[side + "_leg"]
        k = (hip[0] + v(u, ul)[0], hip[1] + v(u, ul)[1])
        f = (k[0] + v(l, ll)[0], k[1] + v(l, ll)[1])
        j[side + "_knee"], j[side + "_foot"] = k, f

    if p.get("lying"):
        low = max(j["head"][1] + head_r, j["front_foot"][1], j["back_foot"][1], j["hip"][1])
    else:
        low = max(j["front_foot"][1], j["back_foot"][1])
    lift = p.get("lift", 0) * H
    out = {k: (x + vx, ground_y - (low - vy) - lift) for k, (vx, vy) in j.items()}
    out["_head_r"] = head_r
    out["_facing"] = s
    out["_pose"] = resolve_pose(pose_name)
    out["_chair"] = p.get("chair", False)
    out["_H"] = H
    return out


def draw_face(pen, cx, cy, r, expr, s, talking=False, blink=False):
    ox = r * 0.22 * s
    ex, ey = r * 0.36, -r * 0.12
    er = max(2, r * 0.085)
    c = pen.color
    w = max(2, pen.w * 0.6)
    # eyes
    if blink:
        for k in (-1, 1):
            pen.line([(cx + ox + k * ex - er * 1.5, cy + ey), (cx + ox + k * ex + er * 1.5, cy + ey)], width=w,
                     wob=False)
    elif expr == "laugh":
        for k in (-1, 1):
            pen.arc(cx + ox + k * ex, cy + ey + er, er * 1.6, er * 1.4, 200, 340, width=w)
    elif expr == "wink":
        pen.dot(cx + ox - ex, cy + ey, er)
        pen.line([(cx + ox + ex - er * 1.6, cy + ey), (cx + ox + ex + er * 1.6, cy + ey)], width=w, wob=False)
    elif expr == "surprised":
        for k in (-1, 1):
            pen.circle(cx + ox + k * ex, cy + ey, er * 1.5, width=max(2, w * 0.7), fill=pen.bg)
            pen.dot(cx + ox + k * ex, cy + ey, er * 0.6)
    elif expr == "thinking":
        for k in (-1, 1):
            pen.dot(cx + ox + k * ex + r * 0.08 * s, cy + ey - r * 0.08, er)
    else:
        for k in (-1, 1):
            pen.dot(cx + ox + k * ex, cy + ey, er)
    # brows
    if expr in ("angry", "worried", "sad"):
        for k in (-1, 1):
            inner = cx + ox + k * ex * 0.45
            outer = cx + ox + k * ex * 1.5
            if expr == "angry":
                pts = [(outer, cy + ey - r * 0.32), (inner, cy + ey - r * 0.16)]
            else:
                pts = [(outer, cy + ey - r * 0.18), (inner, cy + ey - r * 0.32)]
            pen.line(pts, width=w, wob=False)
    # mouth
    my = cy + r * 0.38
    mx = cx + ox
    if talking:
        big = 1.3 if expr in ("laugh", "surprised") else 1.0
        rx, ry = r * 0.2 * big, r * 0.15 * big
        pen.d.ellipse([mx - rx, my - ry * 0.6, mx + rx, my + ry * 1.2], fill=c)
    elif expr in ("happy", "wink"):
        pen.arc(mx, my - r * 0.18, r * 0.36, r * 0.22, 20, 160, width=w)
    elif expr == "laugh":
        pts = [(mx + math.cos(math.radians(a)) * r * 0.38, my - r * 0.12 + math.sin(math.radians(a)) * r * 0.3)
               for a in range(0, 181, 15)]
        pen.d.polygon(pts, fill=c)
    elif expr in ("sad", "angry"):
        pen.arc(mx, my + r * 0.12, r * 0.30, r * 0.18, 200, 340, width=w)
    elif expr == "surprised":
        pen.circle(mx, my, r * 0.14, width=w)
    elif expr == "worried":
        pts = [(mx - r * 0.3 + k * r * 0.12, my + (r * 0.05 if k % 2 else -r * 0.03)) for k in range(6)]
        pen.line(pts, width=w, wob=False)
    elif expr == "thinking":
        pen.line([(mx - r * 0.25, my + r * 0.02), (mx + r * 0.18, my - r * 0.06)], width=w, wob=False)
    else:
        pen.line([(mx - r * 0.25, my), (mx + r * 0.25, my)], width=w, wob=False)


def draw_chair(pen, g, ground_y, accent_light):
    H = g["_H"]
    s = g["_facing"]
    hx, hy = g["hip"]
    seat_y = hy + pen.w
    x0, x1 = hx - s * 0.13 * H, hx + s * 0.12 * H
    xa, xb = min(x0, x1), max(x0, x1)
    pen.rect(xa, seat_y, xb, seat_y + pen.w * 1.6, fill=accent_light)
    pen.line([(xa + pen.w, seat_y), (xa + pen.w, ground_y)])
    pen.line([(xb - pen.w, seat_y), (xb - pen.w, ground_y)])
    back_x = x0
    pen.line([(back_x, seat_y), (back_x, seat_y - 0.3 * H)])


ACCESSORIES = ["none", "glasses", "cap", "top_hat", "beanie", "bow", "long_hair", "ponytail", "beard", "scarf",
               "headphones", "tie", "crown"]
BEHIND_HEAD = {"long_hair", "ponytail"}


def _shade(hexc, f):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (int(min(255, max(0, c + (255 - c) * f if f > 0 else c * (1 + f)))) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def draw_accessory(pen, g, kind, color, behind=False):
    """Signature item for a recurring host. Drawn relative to the head; behind=True for hair."""
    if not kind or kind == "none":
        return
    if kind == "long_hair" and not behind:
        kind = "_fringe"
    elif (kind in BEHIND_HEAD) != behind:
        return
    hx, hy = g["head"]
    r = g["_head_r"]
    s = g["_facing"]
    w = pen.w
    ink = pen.color
    light = _shade(color, 0.55)
    if kind == "glasses":
        ox, ex, ey = r * 0.22 * s, r * 0.36, -r * 0.12
        for k in (-1, 1):
            pen.circle(hx + ox + k * ex, hy + ey, r * 0.2, width=max(2, w * 0.45), color=color)
        pen.line([(hx + ox - ex + r * 0.2, hy + ey), (hx + ox + ex - r * 0.2, hy + ey)], width=max(2, w * 0.4),
                 color=color, wob=False)
    elif kind == "cap":
        pts = [(hx + math.cos(math.radians(a)) * r * 1.04, hy - r * 0.12 + math.sin(math.radians(a)) * r * 1.0)
               for a in range(180, 361, 12)]
        pen.d.polygon(pts, fill=color)
        pen.line(pts + [pts[0]], width=max(2, w * 0.6), wob=False)
        brim = [(hx + s * r * 0.6, hy - r * 0.12), (hx + s * r * 1.75, hy - r * 0.02), (hx + s * r * 0.9, hy - r * 0.2)]
        pen.d.polygon(brim, fill=color)
        pen.line(brim + [brim[0]], width=max(2, w * 0.6), wob=False)
        pen.dot(hx, hy - r * 1.1, r * 0.1, color=ink)
    elif kind == "top_hat":
        pen.rect(hx - r * 0.62, hy - r * 2.1, hx + r * 0.62, hy - r * 0.78, fill=color, width=max(2, w * 0.6))
        pen.d.rectangle([hx - r * 0.62, hy - r * 1.05, hx + r * 0.62, hy - r * 0.85], fill=light)
        pen.line([(hx - r * 1.05, hy - r * 0.78), (hx + r * 1.05, hy - r * 0.78)], width=w)
    elif kind == "beanie":
        pts = [(hx + math.cos(math.radians(a)) * r * 1.06, hy - r * 0.25 + math.sin(math.radians(a)) * r * 0.95)
               for a in range(180, 361, 12)]
        pen.d.polygon(pts, fill=color)
        pen.line(pts + [pts[0]], width=max(2, w * 0.6), wob=False)
        pen.d.rectangle([hx - r * 1.06, hy - r * 0.35, hx + r * 1.06, hy - r * 0.15], fill=light)
        pen.circle(hx, hy - r * 1.32, r * 0.2, fill=light, width=max(2, w * 0.5))
    elif kind == "bow":
        bx, by = hx - s * r * 0.55, hy - r * 0.9
        for k in (-1, 1):
            tri = [(bx, by), (bx + k * r * 0.55, by - r * 0.32), (bx + k * r * 0.55, by + r * 0.32)]
            pen.d.polygon(tri, fill=color)
            pen.line(tri + [tri[0]], width=max(2, w * 0.5), wob=False)
        pen.circle(bx, by, r * 0.13, fill=light, width=max(2, w * 0.5))
    elif kind == "long_hair":
        pts = []
        for a in range(-40, 181, 15):  # from the front top, over the head, down the back
            ang = math.radians(-90 - s * a)
            pts.append((hx + math.cos(ang) * r * 1.3, hy + math.sin(ang) * r * 1.25))
        pts += [(hx - s * r * 1.4, hy + r * 1.3), (hx - s * r * 1.2, hy + r * 2.0), (hx - s * r * 0.45, hy + r * 1.8),
                (hx + s * r * 0.1, hy + r * 0.9)]
        pen.d.polygon(pts, fill=color)
        pen.line(pts + [pts[0]], width=max(2, w * 0.5), wob=False)
    elif kind == "_fringe":
        outer = [(hx + math.cos(math.radians(a)) * r * 1.06, hy + math.sin(math.radians(a)) * r * 1.06)
                 for a in range(190, 351, 10)]
        inner = [(hx + s * r * 0.15 + math.cos(math.radians(a)) * r * 0.8,
                  hy - r * 0.35 + math.sin(math.radians(a)) * r * 0.45) for a in range(350, 189, -10)]
        pen.d.polygon(outer + inner, fill=color)
    elif kind == "ponytail":
        pts = [(hx - s * r * (0.9 + 0.6 * t), hy - r * 0.5 + r * 1.3 * t * t) for t in [i / 10 for i in range(11)]]
        pen.line(pts, width=w * 1.8, color=color, wob=False)
        pen.dot(hx - s * r * 0.95, hy - r * 0.5, r * 0.14, color=light)
    elif kind == "beard":
        cx = hx + s * r * 0.12
        outer = [(cx + math.cos(math.radians(a)) * r * 1.02, hy + math.sin(math.radians(a)) * r * 1.02)
                 for a in range(5, 176, 10)]
        y_in = hy + r * 0.55
        poly = outer + [(cx - r * 0.55, y_in), (cx + r * 0.55, y_in)]
        pen.d.polygon(poly, fill=color)
    elif kind == "scarf":
        nx, ny = g["neck"]
        pen.line([(nx - r * 0.55, ny + r * 0.05), (nx + r * 0.55, ny + r * 0.05)], width=w * 2.2, color=color)
        pen.line([(nx - s * r * 0.25, ny + r * 0.1), (nx - s * r * 0.45, ny + r * 1.1)], width=w * 1.8, color=color)
    elif kind == "headphones":
        pen.arc(hx, hy - r * 0.05, r * 1.12, r * 1.12, 180, 360, width=w * 1.2, color=color)
        for k in (-1, 1):
            pen.d.rounded_rectangle([hx + k * r * 1.12 - r * 0.22, hy - r * 0.25, hx + k * r * 1.12 + r * 0.22,
                                     hy + r * 0.3], radius=r * 0.1, fill=color, outline=ink, width=max(2, int(w * 0.4)))
    elif kind == "tie":
        nx, ny = g["neck"]
        hipx, hipy = g["hip"]
        L = math.hypot(hipx - nx, hipy - ny)
        ux, uy = (hipx - nx) / L, (hipy - ny) / L
        px, py = -uy, ux
        top = (nx + ux * r * 0.15, ny + uy * r * 0.15)
        tip = (nx + ux * L * 0.55, ny + uy * L * 0.55)
        wid = r * 0.28
        poly = [top, (top[0] + px * wid, top[1] + py * wid), tip, (top[0] - px * wid, top[1] - py * wid)]
        pen.d.polygon(poly, fill=color)
        pen.line(poly + [poly[0]], width=max(2, w * 0.4), wob=False)
    elif kind == "crown":
        base = hy - r * 0.85
        pts = [(hx - r * 0.7, base), (hx - r * 0.7, base - r * 0.55), (hx - r * 0.35, base - r * 0.25),
               (hx, base - r * 0.7), (hx + r * 0.35, base - r * 0.25), (hx + r * 0.7, base - r * 0.55),
               (hx + r * 0.7, base)]
        pen.d.polygon(pts, fill="#ffd166")
        pen.line(pts + [pts[0]], width=max(2, w * 0.5), wob=False)


def draw_figure(pen, pose, x, ground_y, H, facing="right", expression=None, color=None, accent_light="#ffe1d6",
                talking=False, blink=False, alt=False, seed=None, look=None):
    """Draws one figure. Pass a fixed seed so animation frames of the same slide only differ where they should.
    look: {"color": "#hex", "accessory": name, "body_color": bool} for a recurring host."""
    g = figure_geometry(pose, x, ground_y, H, facing, alt=alt)
    if seed is None:
        seed = pen.rng.randint(0, 99999)
    look = look or {}
    if look.get("body_color") and look.get("color"):
        color = look["color"]
    face_pen = Pen(pen.d, pen.w, color=color or pen.color, wobble=pen.wobble, seed=seed + 1, bg=pen.bg)
    pen = Pen(pen.d, pen.w, color=color or pen.color, wobble=pen.wobble, seed=seed, bg=pen.bg)
    if g["_chair"]:
        draw_chair(pen, g, ground_y, accent_light)
    expr = resolve_expr(expression, g["_pose"])
    # back limbs first so front limbs overlap them
    pen.line([g["hip"], g["back_knee"], g["back_foot"]])
    pen.line([g["shoulder"], g["back_elbow"], g["back_hand"]])
    pen.line([g["hip"], g["neck"]])
    pen.line([g["hip"], g["front_knee"], g["front_foot"]])
    pen.line([g["shoulder"], g["front_elbow"], g["front_hand"]])
    hx, hy = g["head"]
    r = g["_head_r"]
    acc, acc_color = look.get("accessory"), look.get("color") or "#e4572e"
    draw_accessory(pen, g, acc, acc_color, behind=True)
    pen.circle(hx, hy, r, fill=pen.bg)
    draw_face(face_pen, hx, hy, r, expr, g["_facing"], talking=talking, blink=blink)
    draw_accessory(face_pen, g, acc, acc_color, behind=False)
    return g


# ---------------------------------------------------------------- props
def _ctx(pen, accent, accent_light, font_fn):
    return dict(pen=pen, A=accent, AL=accent_light, font=font_fn)


def p_lightbulb(c, x, y, s):
    pen = c["pen"]
    r = s * 0.28
    pen.circle(x, y - s * 0.08, r, fill="#fff3b0")
    pen.rect(x - r * 0.45, y + r * 0.75, x + r * 0.45, y + r * 1.25, fill="#cfcfcf")
    for a in range(-150, -20, 32):
        dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
        pen.line([(x + dx * r * 1.35, y - s * 0.08 + dy * r * 1.35), (x + dx * r * 1.8, y - s * 0.08 + dy * r * 1.8)],
                 width=pen.w * 0.7)


def _glyph(c, x, y, s, ch, color):
    f = c["font"](s * 0.9, bold=True)
    c["pen"].d.text((x, y), ch, font=f, fill=color, anchor="mm")


def p_question(c, x, y, s):
    _glyph(c, x, y, s, "?", c["A"])


def p_exclamation(c, x, y, s):
    _glyph(c, x, y, s, "!", c["A"])


def p_heart(c, x, y, s):
    pen = c["pen"]
    pts = []
    for k in range(0, 361, 10):
        t = math.radians(k)
        hx = 16 * math.sin(t) ** 3
        hy = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((x + hx * s / 38, y - hy * s / 38))
    pen.poly(pts, fill="#ff6b6b")


def p_money(c, x, y, s):
    pen = c["pen"]
    pen.rect(x - s * 0.45, y - s * 0.25, x + s * 0.45, y + s * 0.25, fill="#b7e4c7")
    pen.circle(x, y, s * 0.16)
    _glyph(c, x, y + s * 0.01, s * 0.32, "$", pen.color)


def p_coin(c, x, y, s):
    pen = c["pen"]
    pen.circle(x, y, s * 0.32, fill="#ffd166")
    _glyph(c, x, y, s * 0.42, "$", pen.color)


def p_money_bag(c, x, y, s):
    pen = c["pen"]
    pen.circle(x, y + s * 0.1, s * 0.33, fill="#e9c46a")
    pen.poly([(x - s * 0.12, y - s * 0.22), (x + s * 0.12, y - s * 0.22), (x + s * 0.2, y - s * 0.4),
              (x - s * 0.2, y - s * 0.4)], fill="#e9c46a")
    _glyph(c, x, y + s * 0.12, s * 0.4, "$", pen.color)


def p_clock(c, x, y, s):
    pen = c["pen"]
    r = s * 0.38
    pen.circle(x, y, r, fill="#ffffff")
    for k in range(12):
        a = math.radians(k * 30)
        pen.line([(x + math.cos(a) * r * 0.78, y + math.sin(a) * r * 0.78),
                  (x + math.cos(a) * r * 0.88, y + math.sin(a) * r * 0.88)], width=pen.w * 0.5, wob=False)
    pen.line([(x, y), (x, y - r * 0.6)])
    pen.line([(x, y), (x + r * 0.45, y + r * 0.1)], color=c["A"])


def p_globe(c, x, y, s):
    pen = c["pen"]
    r = s * 0.38
    pen.circle(x, y, r, fill="#a8dadc")
    pen.arc(x, y, r * 0.45, r, 0, 360, width=pen.w * 0.6)
    pen.line([(x - r, y), (x + r, y)], width=pen.w * 0.6)
    pen.arc(x, y - r * 0.5, r * 0.86, r * 0.12, 0, 180, width=pen.w * 0.5)
    pen.arc(x, y + r * 0.5, r * 0.86, r * 0.12, 180, 360, width=pen.w * 0.5)


def _axes(c, x, y, s):
    pen = c["pen"]
    x0, y0, x1, y1 = x - s * 0.45, y - s * 0.4, x + s * 0.45, y + s * 0.4
    pen.rect(x0, y0, x1, y1, fill="#ffffff", width=pen.w * 0.6)
    return x0 + s * 0.08, y0 + s * 0.08, x1 - s * 0.08, y1 - s * 0.08


def p_chart_up(c, x, y, s):
    x0, y0, x1, y1 = _axes(c, x, y, s)
    pts = [(x0, y1), (x0 + (x1 - x0) * .3, y1 - (y1 - y0) * .35), (x0 + (x1 - x0) * .5, y1 - (y1 - y0) * .25),
           (x0 + (x1 - x0) * .75, y1 - (y1 - y0) * .7), (x1, y0)]
    c["pen"].line(pts, color="#2a9d8f")
    c["pen"].poly([(x1, y0), (x1 - s * .12, y0 + s * .02), (x1 - s * .03, y0 + s * .11)], fill="#2a9d8f",
                  color="#2a9d8f")


def p_chart_down(c, x, y, s):
    x0, y0, x1, y1 = _axes(c, x, y, s)
    pts = [(x0, y0), (x0 + (x1 - x0) * .3, y0 + (y1 - y0) * .4), (x0 + (x1 - x0) * .5, y0 + (y1 - y0) * .3),
           (x0 + (x1 - x0) * .75, y0 + (y1 - y0) * .75), (x1, y1)]
    c["pen"].line(pts, color="#e63946")
    c["pen"].poly([(x1, y1), (x1 - s * .03, y1 - s * .11), (x1 - s * .12, y1 - s * .02)], fill="#e63946",
                  color="#e63946")


def p_bar_chart(c, x, y, s):
    x0, y0, x1, y1 = _axes(c, x, y, s)
    pen = c["pen"]
    hs = [0.35, 0.6, 0.45, 0.9]
    bw = (x1 - x0) / (len(hs) * 1.5)
    for i, h in enumerate(hs):
        bx = x0 + bw * 0.4 + i * bw * 1.5
        pen.rect(bx, y1 - (y1 - y0) * h, bx + bw, y1, fill=c["A"] if i == 3 else c["AL"], width=pen.w * 0.6)


def p_pie_chart(c, x, y, s):
    pen = c["pen"]
    r = s * 0.38
    box = [x - r, y - r, x + r, y + r]
    pen.d.pieslice(box, -90, 30, fill=c["A"])
    pen.d.pieslice(box, 30, 150, fill=c["AL"])
    pen.d.pieslice(box, 150, 270, fill="#a8dadc")
    pen.circle(x, y, r)
    for a in (-90, 30, 150):
        pen.line([(x, y), (x + math.cos(math.radians(a)) * r, y + math.sin(math.radians(a)) * r)], width=pen.w * 0.6)


def p_laptop(c, x, y, s):
    pen = c["pen"]
    pen.rect(x - s * 0.36, y - s * 0.38, x + s * 0.36, y + s * 0.08, fill="#dfe7fd", width=pen.w * 0.8)
    pen.poly([(x - s * 0.46, y + s * 0.08), (x + s * 0.46, y + s * 0.08), (x + s * 0.52, y + s * 0.18),
              (x - s * 0.52, y + s * 0.18)], fill="#cfcfcf", width=pen.w * 0.8)


def p_phone(c, x, y, s):
    pen = c["pen"]
    pen.rect(x - s * 0.2, y - s * 0.38, x + s * 0.2, y + s * 0.38, fill="#dfe7fd", radius=s * 0.06,
             width=pen.w * 0.8)
    pen.dot(x, y + s * 0.3, s * 0.03)


def p_book(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x, y - s * 0.22), (x - s * 0.45, y - s * 0.3), (x - s * 0.45, y + s * 0.26), (x, y + s * 0.32)],
             fill="#ffffff", width=pen.w * 0.8)
    pen.poly([(x, y - s * 0.22), (x + s * 0.45, y - s * 0.3), (x + s * 0.45, y + s * 0.26), (x, y + s * 0.32)],
             fill="#ffffff", width=pen.w * 0.8)
    for k in range(3):
        yy = y - s * 0.12 + k * s * 0.12
        pen.line([(x - s * 0.36, yy), (x - s * 0.08, yy + s * 0.03)], width=pen.w * 0.4, wob=False)
        pen.line([(x + s * 0.08, yy + s * 0.03), (x + s * 0.36, yy)], width=pen.w * 0.4, wob=False)


def p_document(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x - s * .3, y - s * .4), (x + s * .15, y - s * .4), (x + s * .3, y - s * .25), (x + s * .3, y + s * .4),
              (x - s * .3, y + s * .4)], fill="#ffffff", width=pen.w * 0.8)
    for k in range(4):
        yy = y - s * .2 + k * s * .14
        pen.line([(x - s * .18, yy), (x + s * .18, yy)], width=pen.w * 0.45, wob=False)


def p_magnifier(c, x, y, s):
    pen = c["pen"]
    pen.circle(x - s * .08, y - s * .08, s * .26, fill="#e0f4ff")
    pen.line([(x + s * .11, y + s * .11), (x + s * .38, y + s * .38)], width=pen.w * 1.6)


def p_gear(c, x, y, s):
    pen = c["pen"]
    r1, r2 = s * .3, s * .4
    pts = []
    for k in range(48):
        a = math.radians(k * 7.5)
        rr = r2 if (k // 3) % 2 == 0 else r1
        pts.append((x + math.cos(a) * rr, y + math.sin(a) * rr))
    pen.poly(pts, fill="#d9d9d9", width=pen.w * 0.7)
    pen.circle(x, y, s * .11, fill=pen.bg)


def p_rocket(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x, y - s * .45), (x + s * .15, y - s * .15), (x + s * .15, y + s * .25), (x - s * .15, y + s * .25),
              (x - s * .15, y - s * .15)], fill="#ffffff")
    pen.poly([(x - s * .15, y + s * .05), (x - s * .3, y + s * .3), (x - s * .15, y + s * .25)], fill=c["A"])
    pen.poly([(x + s * .15, y + s * .05), (x + s * .3, y + s * .3), (x + s * .15, y + s * .25)], fill=c["A"])
    pen.circle(x, y - s * .1, s * .06, fill="#a8dadc")
    pen.poly([(x - s * .09, y + s * .27), (x, y + s * .48), (x + s * .09, y + s * .27)], fill="#ffb703",
             color="#fb8500")


def p_house(c, x, y, s):
    pen = c["pen"]
    pen.rect(x - s * .35, y - s * .1, x + s * .35, y + s * .45, fill="#fff1e6")
    pen.poly([(x - s * .45, y - s * .08), (x, y - s * .45), (x + s * .45, y - s * .08)], fill=c["AL"])
    pen.rect(x - s * .08, y + s * .18, x + s * .08, y + s * .45, fill=c["A"], width=pen.w * 0.7)


def p_tree(c, x, y, s):
    pen = c["pen"]
    pen.line([(x, y + s * .48), (x, y)], width=pen.w * 1.6, color="#7f5539")
    pen.circle(x, y - s * .15, s * .3, fill="#95d5b2")


def p_sun(c, x, y, s):
    pen = c["pen"]
    pen.circle(x, y, s * .22, fill="#ffd166")
    for k in range(8):
        a = math.radians(k * 45)
        pen.line([(x + math.cos(a) * s * .3, y + math.sin(a) * s * .3),
                  (x + math.cos(a) * s * .42, y + math.sin(a) * s * .42)], width=pen.w * 0.7)


def p_cloud(c, x, y, s, fill="#ffffff"):
    pen = c["pen"]
    blobs = [(-.2, .05, .2), (0, -.08, .25), (.22, .04, .19), (.05, .1, .2)]
    for bx, by, br in blobs:
        pen.d.ellipse([x + (bx - br) * s, y + (by - br) * s, x + (bx + br) * s, y + (by + br) * s],
                      fill=pen.color)
    inset = pen.w
    for bx, by, br in blobs:
        pen.d.ellipse([x + (bx - br) * s + inset, y + (by - br) * s + inset, x + (bx + br) * s - inset,
                       y + (by + br) * s - inset], fill=fill)


def p_rain(c, x, y, s):
    p_cloud(c, x, y - s * .12, s * .9, fill="#e5e5e5")
    for k in range(4):
        xx = x - s * .24 + k * s * .16
        c["pen"].line([(xx, y + s * .18), (xx - s * .05, y + s * .32)], width=c["pen"].w * 0.6, color="#4895ef")


def p_lightning(c, x, y, s):
    c["pen"].poly([(x + s * .05, y - s * .45), (x - s * .2, y + s * .05), (x, y + s * .05), (x - s * .08, y + s * .45),
                   (x + s * .22, y - s * .08), (x + s * .02, y - s * .08)], fill="#ffd166")


def p_arrow_right(c, x, y, s):
    pen = c["pen"]
    pen.line([(x - s * .45, y), (x + s * .3, y)], width=pen.w * 1.4, color=c["A"])
    pen.poly([(x + s * .45, y), (x + s * .22, y - s * .16), (x + s * .22, y + s * .16)], fill=c["A"], color=c["A"])


def p_arrow_left(c, x, y, s):
    pen = c["pen"]
    pen.line([(x + s * .45, y), (x - s * .3, y)], width=pen.w * 1.4, color=c["A"])
    pen.poly([(x - s * .45, y), (x - s * .22, y - s * .16), (x - s * .22, y + s * .16)], fill=c["A"], color=c["A"])


def p_arrow_up(c, x, y, s):
    pen = c["pen"]
    pen.line([(x, y + s * .45), (x, y - s * .3)], width=pen.w * 1.4, color="#2a9d8f")
    pen.poly([(x, y - s * .45), (x - s * .16, y - s * .22), (x + s * .16, y - s * .22)], fill="#2a9d8f",
             color="#2a9d8f")


def p_arrow_down(c, x, y, s):
    pen = c["pen"]
    pen.line([(x, y - s * .45), (x, y + s * .3)], width=pen.w * 1.4, color="#e63946")
    pen.poly([(x, y + s * .45), (x - s * .16, y + s * .22), (x + s * .16, y + s * .22)], fill="#e63946",
             color="#e63946")


def p_check(c, x, y, s):
    c["pen"].line([(x - s * .32, y), (x - s * .08, y + s * .25), (x + s * .35, y - s * .3)], width=c["pen"].w * 2,
                  color="#2a9d8f")


def p_cross(c, x, y, s):
    pen = c["pen"]
    pen.line([(x - s * .28, y - s * .28), (x + s * .28, y + s * .28)], width=pen.w * 2, color="#e63946")
    pen.line([(x + s * .28, y - s * .28), (x - s * .28, y + s * .28)], width=pen.w * 2, color="#e63946")


def p_warning(c, x, y, s):
    c["pen"].poly([(x, y - s * .4), (x + s * .42, y + s * .32), (x - s * .42, y + s * .32)], fill="#ffd166")
    _glyph(c, x, y + s * .02, s * .45, "!", c["pen"].color)


def p_trophy(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x - s * .25, y - s * .38), (x + s * .25, y - s * .38), (x + s * .18, y), (x - s * .18, y)],
             fill="#ffd166")
    pen.arc(x - s * .27, y - s * .25, s * .1, s * .1, 90, 270, width=pen.w * 0.7)
    pen.arc(x + s * .27, y - s * .25, s * .1, s * .1, -90, 90, width=pen.w * 0.7)
    pen.line([(x, y), (x, y + s * .22)])
    pen.rect(x - s * .2, y + s * .22, x + s * .2, y + s * .34, fill="#d9d9d9", width=pen.w * 0.7)


def p_calendar(c, x, y, s):
    pen = c["pen"]
    pen.rect(x - s * .38, y - s * .32, x + s * .38, y + s * .38, fill="#ffffff", width=pen.w * 0.8)
    pen.rect(x - s * .38, y - s * .32, x + s * .38, y - s * .14, fill=c["A"], width=pen.w * 0.8)
    for r in range(3):
        for k in range(4):
            pen.dot(x - s * .25 + k * s * .17, y + r * s * .15, s * .025)


def p_brain(c, x, y, s):
    pen = c["pen"]
    p_cloud(c, x, y, s * 1.05, fill="#ffc8dd")
    pen.arc(x - s * .02, y - s * .05, s * .12, s * .14, 200, 400, width=pen.w * 0.5)
    pen.arc(x + s * .12, y + s * .05, s * .1, s * .1, 120, 330, width=pen.w * 0.5)


def p_target(c, x, y, s):
    pen = c["pen"]
    for i, (r, f) in enumerate([(.4, "#ffffff"), (.28, c["A"]), (.16, "#ffffff"), (.06, c["A"])]):
        pen.circle(x, y, s * r, fill=f, width=pen.w * 0.7)


def p_lock(c, x, y, s):
    pen = c["pen"]
    pen.arc(x, y - s * .08, s * .17, s * .22, 180, 360, width=pen.w * 1.2)
    pen.rect(x - s * .28, y - s * .08, x + s * .28, y + s * .36, fill="#ffd166")
    pen.dot(x, y + s * .12, s * .05)


def p_key(c, x, y, s):
    pen = c["pen"]
    pen.circle(x - s * .22, y, s * .14, fill="#ffd166")
    pen.line([(x - s * .08, y), (x + s * .4, y)])
    pen.line([(x + s * .28, y), (x + s * .28, y + s * .12)])
    pen.line([(x + s * .38, y), (x + s * .38, y + s * .1)])


def p_flag(c, x, y, s):
    pen = c["pen"]
    pen.line([(x - s * .25, y + s * .45), (x - s * .25, y - s * .42)])
    pen.poly([(x - s * .25, y - s * .42), (x + s * .3, y - s * .28), (x - s * .25, y - s * .12)], fill=c["A"])


def p_star(c, x, y, s):
    pts = []
    for k in range(10):
        a = math.radians(-90 + k * 36)
        r = s * (.42 if k % 2 == 0 else .18)
        pts.append((x + math.cos(a) * r, y + math.sin(a) * r))
    c["pen"].poly(pts, fill="#ffd166")


def p_fire(c, x, y, s):
    pen = c["pen"]
    pts = [(x, y - s * .45), (x + s * .22, y - s * .1), (x + s * .28, y + s * .18), (x + s * .1, y + s * .38),
           (x - s * .1, y + s * .38), (x - s * .28, y + s * .18), (x - s * .2, y - s * .05), (x - s * .08, y + s * .02)]
    pen.poly(pts, fill="#fb8500")
    pen.poly([(x, y - s * .05), (x + s * .1, y + s * .15), (x, y + s * .3), (x - s * .1, y + s * .15)],
             fill="#ffd166", width=pen.w * 0.6)


def p_drop(c, x, y, s):
    pts = [(x, y - s * .42)]
    for k in range(0, 181, 15):
        a = math.radians(k)
        pts.append((x + math.cos(a) * s * .26, y + s * .12 + math.sin(a) * s * .26))
    c["pen"].poly(pts, fill="#8ecae6")


def p_battery(c, x, y, s):
    pen = c["pen"]
    pen.rect(x - s * .38, y - s * .18, x + s * .3, y + s * .18, fill="#ffffff")
    pen.rect(x + s * .3, y - s * .07, x + s * .4, y + s * .07, fill=pen.color, width=pen.w * 0.5)
    pen.d.rectangle([x - s * .32, y - s * .12, x + s * .1, y + s * .12], fill="#2a9d8f")


def p_people(c, x, y, s):
    pen = c["pen"]
    for i, dx in enumerate((-.3, 0, .3)):
        hx = x + dx * s
        hy = y - s * .2 + (s * .05 if i != 1 else 0)
        pen.circle(hx, hy, s * .09, fill=pen.bg, width=pen.w * 0.7)
        pen.arc(hx, hy + s * .32, s * .15, s * .18, 180, 360, width=pen.w * 0.7)


def p_car(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x - s * .45, y + s * .15), (x - s * .45, y - s * .02), (x - s * .25, y - s * .05),
              (x - s * .12, y - s * .22), (x + s * .18, y - s * .22), (x + s * .3, y - s * .05), (x + s * .45, y),
              (x + s * .45, y + s * .15)], fill=c["AL"])
    for wx in (-.25, .25):
        pen.circle(x + wx * s, y + s * .17, s * .09, fill="#555555", width=pen.w * 0.7)


def p_food(c, x, y, s):
    pen = c["pen"]
    pen.circle(x, y, s * .36, fill="#ffffff")
    pen.circle(x, y, s * .24, width=pen.w * 0.5)
    pen.circle(x - s * .06, y - s * .03, s * .08, fill="#e76f51", width=pen.w * 0.5)
    pen.circle(x + s * .08, y + s * .05, s * .07, fill="#95d5b2", width=pen.w * 0.5)


def p_atom(c, x, y, s):
    pen = c["pen"]
    for rot in (0, 60, 120):
        pts = []
        for k in range(0, 361, 12):
            t = math.radians(k)
            ex, ey = math.cos(t) * s * .42, math.sin(t) * s * .14
            r = math.radians(rot)
            pts.append((x + ex * math.cos(r) - ey * math.sin(r), y + ex * math.sin(r) + ey * math.cos(r)))
        pen.line(pts, width=pen.w * 0.55, wob=False)
    pen.dot(x, y, s * .07, color=c["A"])


def p_dna(c, x, y, s):
    pen = c["pen"]
    a, b = [], []
    for k in range(21):
        t = k / 20
        yy = y - s * .45 + t * s * .9
        a.append((x + math.sin(t * 2 * math.pi * 1.5) * s * .18, yy))
        b.append((x - math.sin(t * 2 * math.pi * 1.5) * s * .18, yy))
    for k in range(1, 20, 3):
        pen.line([a[k], b[k]], width=pen.w * 0.4, color="#999999", wob=False)
    pen.line(a, width=pen.w * 0.8, color=c["A"], wob=False)
    pen.line(b, width=pen.w * 0.8, color="#4895ef", wob=False)


def p_scale(c, x, y, s):
    pen = c["pen"]
    pen.line([(x, y - s * .35), (x, y + s * .38)])
    pen.line([(x - s * .2, y + s * .38), (x + s * .2, y + s * .38)])
    pen.line([(x - s * .38, y - s * .28), (x + s * .38, y - s * .28)])
    for k in (-1, 1):
        px = x + k * s * .38
        pen.line([(px, y - s * .28), (px, y - s * .05)], width=pen.w * 0.5)
        pen.arc(px, y - s * .05, s * .14, s * .08, 0, 180, width=pen.w * 0.8)


def p_mountain(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x - s * .48, y + s * .35), (x - s * .1, y - s * .35), (x + s * .12, y), (x + s * .25, y - s * .15),
              (x + s * .48, y + s * .35)], fill="#ced4da")
    pen.poly([(x - s * .1, y - s * .35), (x - s * .2, y - s * .17), (x, y - s * .17)], fill="#ffffff",
             width=pen.w * 0.5)


def p_speech(c, x, y, s):
    pen = c["pen"]
    pen.rect(x - s * .4, y - s * .3, x + s * .4, y + s * .15, fill="#ffffff", radius=s * .1, width=pen.w * 0.8)
    pen.poly([(x - s * .15, y + s * .14), (x - s * .25, y + s * .35), (x, y + s * .14)], fill="#ffffff",
             width=pen.w * 0.8)
    for k in (-1, 0, 1):
        pen.dot(x + k * s * .15, y - s * .07, s * .035)


def p_zzz(c, x, y, s):
    for i, k in enumerate((0, .18, .33)):
        _glyph(c, x - s * .2 + k * s, y + s * .2 - k * s * 1.2, s * (.35 - i * .07), "z", c["pen"].color)


def p_music(c, x, y, s):
    _glyph(c, x, y, s * .9, "♪", c["A"])


def p_wifi(c, x, y, s):
    pen = c["pen"]
    for r in (.4, .27, .14):
        pen.arc(x, y + s * .2, s * r, s * r, 225, 315, width=pen.w * 0.9)
    pen.dot(x, y + s * .2, s * .05)


def p_shield(c, x, y, s):
    pen = c["pen"]
    pts = [(x - s * .32, y - s * .35), (x, y - s * .42), (x + s * .32, y - s * .35), (x + s * .3, y + s * .05),
           (x, y + s * .42), (x - s * .3, y + s * .05)]
    pen.poly(pts, fill="#a8dadc")
    pen.line([(x - s * .13, y), (x - s * .02, y + s * .12), (x + s * .15, y - s * .12)], color="#2a9d8f")


def p_hourglass(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x - s * .25, y - s * .38), (x + s * .25, y - s * .38), (x + s * .03, y), (x + s * .25, y + s * .38),
              (x - s * .25, y + s * .38), (x - s * .03, y)], fill="#fff1e6")
    pen.d.polygon([(x - s * .14, y + s * .34), (x + s * .14, y + s * .34), (x, y + s * .16)], fill="#e9c46a")
    pen.line([(x - s * .32, y - s * .4), (x + s * .32, y - s * .4)])
    pen.line([(x - s * .32, y + s * .4), (x + s * .32, y + s * .4)])


def p_bank(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x - s * .45, y - s * .15), (x, y - s * .42), (x + s * .45, y - s * .15)], fill=c["AL"])
    for k in range(4):
        xx = x - s * .3 + k * s * .2
        pen.line([(xx, y - s * .1), (xx, y + s * .28)], width=pen.w * 0.9)
    pen.rect(x - s * .45, y + s * .28, x + s * .45, y + s * .38, fill="#d9d9d9", width=pen.w * 0.8)


def p_factory(c, x, y, s):
    pen = c["pen"]
    pen.poly([(x - s * .45, y + s * .4), (x - s * .45, y - s * .05), (x - s * .2, y + s * .1), (x - s * .2, y - s * .05),
              (x + s * .05, y + s * .1), (x + s * .05, y - s * .35), (x + s * .2, y - s * .35), (x + s * .2, y - s * .05),
              (x + s * .45, y - s * .05), (x + s * .45, y + s * .4)], fill="#d9d9d9")
    p_cloud(c, x + s * .2, y - s * .45, s * .4, fill="#eeeeee")


def p_question_cloud(c, x, y, s):
    p_cloud(c, x, y, s, fill="#ffffff")
    _glyph(c, x + s * .02, y, s * .4, "?", c["A"])


PROPS = {
    "lightbulb": p_lightbulb, "question": p_question, "exclamation": p_exclamation, "heart": p_heart,
    "money": p_money, "coin": p_coin, "money_bag": p_money_bag, "clock": p_clock, "globe": p_globe,
    "chart_up": p_chart_up, "chart_down": p_chart_down, "bar_chart": p_bar_chart, "pie_chart": p_pie_chart,
    "laptop": p_laptop, "phone": p_phone, "book": p_book, "document": p_document, "magnifier": p_magnifier,
    "gear": p_gear, "rocket": p_rocket, "house": p_house, "tree": p_tree, "sun": p_sun, "cloud": p_cloud,
    "rain": p_rain, "lightning": p_lightning, "arrow_right": p_arrow_right, "arrow_left": p_arrow_left,
    "arrow_up": p_arrow_up, "arrow_down": p_arrow_down, "check": p_check, "cross": p_cross,
    "warning": p_warning, "trophy": p_trophy, "calendar": p_calendar, "brain": p_brain, "target": p_target,
    "lock": p_lock, "key": p_key, "flag": p_flag, "star": p_star, "fire": p_fire, "water": p_drop,
    "battery": p_battery, "people": p_people, "car": p_car, "food": p_food, "atom": p_atom, "dna": p_dna,
    "scale": p_scale, "mountain": p_mountain, "chat": p_speech, "zzz": p_zzz, "music": p_music,
    "wifi": p_wifi, "shield": p_shield, "hourglass": p_hourglass, "bank": p_bank, "factory": p_factory,
    "thought_question": p_question_cloud,
}
PROP_ALIASES = {
    "idea": "lightbulb", "bulb": "lightbulb", "light_bulb": "lightbulb", "question_mark": "question",
    "dollar": "money", "cash": "money", "bill": "money", "coins": "coin", "bag": "money_bag", "time": "clock",
    "watch": "clock", "earth": "globe", "world": "globe", "graph": "chart_up", "growth": "chart_up",
    "line_chart": "chart_up", "decline": "chart_down", "loss": "chart_down", "chart": "bar_chart",
    "stats": "bar_chart", "statistics": "bar_chart", "data": "bar_chart", "pie": "pie_chart",
    "computer": "laptop", "pc": "laptop", "smartphone": "phone", "paper": "document", "report": "document",
    "file": "document", "search": "magnifier", "magnifying_glass": "magnifier", "settings": "gear",
    "cog": "gear", "launch": "rocket", "home": "house", "plant": "tree", "nature": "tree", "weather": "cloud",
    "storm": "lightning", "energy": "lightning", "electricity": "lightning", "arrow": "arrow_right",
    "next": "arrow_right", "increase": "arrow_up", "up": "arrow_up", "decrease": "arrow_down",
    "down": "arrow_down", "yes": "check", "checkmark": "check", "correct": "check", "no": "cross",
    "x": "cross", "wrong": "cross", "danger": "warning", "caution": "warning", "award": "trophy",
    "win": "trophy", "winner": "trophy", "date": "calendar", "schedule": "calendar", "mind": "brain",
    "goal": "target", "aim": "target", "security": "lock", "secure": "lock", "password": "key",
    "finish": "flag", "milestone": "flag", "rating": "star", "hot": "fire", "drop": "water",
    "power": "battery", "crowd": "people", "group": "people", "team": "people", "vehicle": "car",
    "meal": "food", "plate": "food", "science": "atom", "physics": "atom", "biology": "dna",
    "genetics": "dna", "justice": "scale", "law": "scale", "balance": "scale", "challenge": "mountain",
    "speech": "chat", "message": "chat", "sleep": "zzz", "note": "music", "internet": "wifi",
    "network": "wifi", "protection": "shield", "safety": "shield", "wait": "hourglass", "patience": "hourglass",
    "finance": "bank", "industry": "factory", "pollution": "factory",
}
GROUNDED = {"house", "tree", "car", "mountain", "factory", "bank"}
ABOVE_HEAD_OK = {"lightbulb", "question", "exclamation", "heart", "zzz", "music", "star", "thought_question",
                 "money", "coin", "clock", "warning", "check", "cross", "brain", "fire", "lightning"}


def resolve_prop(name):
    n = (name or "").strip().lower().replace(" ", "_").replace("-", "_")
    n = PROP_ALIASES.get(n, n)
    return n if n in PROPS else None


def draw_prop(pen, name, x, y, size, accent, accent_light, font_fn):
    key = resolve_prop(name)
    c = _ctx(pen, accent, accent_light, font_fn)
    if key is None:
        return False
    PROPS[key](c, x, y, size)
    return True
