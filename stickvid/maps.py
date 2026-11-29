"""Maps from Natural Earth (public domain — free for any use, including monetized videos, no credit needed).

{"name": "map", "places": ["France", "Germany"], "points": [{"label": "Rome", "lat": 41.9, "lon": 12.5}],
 "region": "Europe", "title": "..."}
places: countries, US states or major cities (by name); points: anything else with coordinates.
The view zooms to what's highlighted, with its neighbours around it for context.
"""
import json
import math
import os
import re
from functools import lru_cache

from PIL import Image, ImageDraw

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps")
ALIASES = {"usa": "United States of America", "us": "United States of America", "u s": "United States of America",
           "america": "United States of America", "united states": "United States of America",
           "uk": "United Kingdom", "u k": "United Kingdom", "britain": "United Kingdom",
           "great britain": "United Kingdom", "england": "United Kingdom", "scotland": "United Kingdom",
           "wales": "United Kingdom", "holland": "Netherlands", "the netherlands": "Netherlands",
           "russia": "Russia", "soviet union": "Russia", "ussr": "Russia", "persia": "Iran", "burma": "Myanmar",
           "ivory coast": "Côte d'Ivoire", "czech republic": "Czechia", "czechoslovakia": "Czechia",
           "south korea": "South Korea", "korea": "South Korea", "north korea": "North Korea",
           "congo": "Dem. Rep. Congo", "drc": "Dem. Rep. Congo", "uae": "United Arab Emirates",
           "vatican": "Italy", "prussia": "Germany", "siam": "Thailand", "ceylon": "Sri Lanka",
           "turkey": "Turkey", "türkiye": "Turkey", "swaziland": "eSwatini", "macedonia": "North Macedonia",
           "east timor": "Timor-Leste", "bosnia": "Bosnia and Herz.", "ancient egypt": "Egypt",
           "ancient rome": "Italy", "ancient greece": "Greece", "mesopotamia": "Iraq", "byzantium": "Turkey"}
REGIONS = {"world": (-170, -56, 190, 80), "europe": (-25, 34, 45, 71), "africa": (-20, -36, 53, 38),
           "asia": (25, -10, 150, 60), "middle east": (25, 12, 63, 42), "north america": (-170, 7, -50, 75),
           "south america": (-85, -56, -33, 13), "oceania": (110, -48, 180, 0), "australia": (110, -45, 156, -9),
           "east asia": (95, 18, 147, 54), "southeast asia": (92, -11, 142, 25), "south asia": (60, 5, 98, 37),
           "central america": (-95, 6, -60, 24), "caribbean": (-86, 10, -59, 27), "mediterranean": (-10, 29, 37, 47),
           "scandinavia": (3, 54, 32, 71), "usa": (-126, 23, -66, 50), "united states": (-126, 23, -66, 50)}


@lru_cache(maxsize=1)
def data():
    try:
        with open(os.path.join(HERE, "world.json"), encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {"countries": [], "us_states": [], "cities": []}


def _n(s):
    return re.sub(r"[^a-z0-9' ]+", " ", str(s or "").lower()).strip()


def find_place(name):
    """("country"|"state"|"city", record) or None."""
    q = _n(name)
    q = re.sub(r"^(the|ancient|modern|medieval|today's|present day)\s+", "", q)
    if not q:
        return None
    alias = ALIASES.get(q) or ALIASES.get(_n(name))
    D = data()
    for c in D["countries"]:
        if (alias and c["name"] == alias) or q in {_n(x) for x in c["names"]}:
            return "country", c
    for s in D["us_states"]:
        if q in {_n(x) for x in s["names"]}:
            return "state", s
    for c in D["cities"]:
        if _n(c["name"]) == q:
            return "city", c
    return None


def sanitize(p):
    places = p.get("places") or p.get("countries") or p.get("highlight") or []
    if isinstance(places, str):
        places = re.split(r"[,;\n]| and ", places)
    found, names = [], []
    for pl in places[:12]:
        hit = find_place(pl)
        if hit and str(pl).strip():
            found.append(str(pl).strip()[:40])
    pts = []
    for it in (p.get("points") or [])[:8]:
        if isinstance(it, dict):
            try:
                lat, lon = float(it.get("lat")), float(it.get("lon", it.get("lng")))
            except (TypeError, ValueError):
                continue
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                pts.append({"label": str(it.get("label") or "")[:30], "lat": round(lat, 2), "lon": round(lon, 2)})
    region = _n(p.get("region"))
    if not found and not pts and region not in REGIONS:
        return None
    q = {"name": "map", "places": found, "points": pts}
    if region in REGIONS:
        q["region"] = region
    if p.get("title"):
        q["title"] = str(p["title"])[:50]
    return q


def _area(ring):
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:]))) / 2


def _bbox(polys):
    """Box around a place's main land: overseas bits (French Guiana, Alaska, Hawaii, far islands) don't stretch
    the view unless they're most of the place."""
    main = max(polys, key=lambda poly: _area(poly[0]))
    big = [poly for poly in polys if _area(poly[0]) >= _area(main[0]) * 0.25]
    mx, my = sum(x for x, _ in main[0]) / len(main[0]), sum(y for _, y in main[0]) / len(main[0])
    keep = [poly for poly in big if all(abs(x - mx) < 40 and abs(y - my) < 25 for x, y in poly[0])] or [main]
    xs = [x for poly in keep for ring in poly for x, _ in ring]
    ys = [y for poly in keep for ring in poly for _, y in ring]
    return min(xs), min(ys), max(xs), max(ys)


def draw(pen, d, x, cy, p, family, theme, S, W, wide=False, t=1.0):
    from .charts import _Ctx, mix, ease
    e = ease(t)
    c = _Ctx(d, pen, theme, family, S)
    bw = (1300 if wide else 960) * S
    bh = 640 * S
    x0 = int(max(40 * S, min(W - bw - 40 * S, x - bw / 2)))
    y0 = int(cy - bh / 2)
    title = (p.get("title") or "").strip()
    D = data()
    hits = [h for h in (find_place(n) for n in p.get("places") or []) if h]
    pts = list(p.get("points") or [])
    for kind, rec in hits:
        if kind == "city":
            pts.append({"label": rec["name"], "lon": rec["lonlat"][0], "lat": rec["lonlat"][1]})
    # view: what's highlighted plus room around it, never tighter than ~22° wide
    boxes = [_bbox(rec["poly"]) for kind, rec in hits if kind != "city"]
    boxes += [(q["lon"], q["lat"], q["lon"], q["lat"]) for q in pts]
    if p.get("region") in REGIONS and not boxes:
        bx0, by0, bx1, by1 = REGIONS[p["region"]]
    elif boxes:
        bx0, by0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        bx1, by1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        if bx1 - bx0 > 200:  # Russia, USA with Alaska …: show the main body
            bx0, bx1 = max(bx0, -170), min(bx1, 190)
        cxm, cym = (bx0 + bx1) / 2, (by0 + by1) / 2
        hw = max((bx1 - bx0) * 0.75, 11)
        hh = max((by1 - by0) * 0.75, 7)
        bx0, bx1, by0, by1 = cxm - hw, cxm + hw, max(-60, cym - hh), min(84, cym + hh)
    else:
        bx0, by0, bx1, by1 = REGIONS["world"]
    lat0 = math.radians(max(-60, min(60, (by0 + by1) / 2)))
    kx = math.cos(lat0)
    top = 70 * S if title else 0
    mw, mh = bw, bh - top
    # keep the map's shape: widen the view to the panel's aspect
    vw, vh = (bx1 - bx0) * kx, (by1 - by0)
    if vw / vh < mw / mh:
        grow = (vh * mw / mh / kx - (bx1 - bx0)) / 2
        bx0, bx1 = bx0 - grow, bx1 + grow
    else:
        grow = ((bx1 - bx0) * kx * mh / mw - vh) / 2
        by0, by1 = by0 - grow, by1 + grow
    sc = mw / ((bx1 - bx0) * kx)

    def P(lon, lat):
        return ((lon - bx0) * kx * sc, (by1 - lat) * sc)

    dark = c.panel != "#ffffff"
    sea = mix(c.panel, "#4f8fd6", 0.22 if not dark else 0.35)
    land = mix(c.panel, "#d9cfb8", 0.75) if not dark else mix(c.panel, "#8a8f9c", 0.5)
    border = mix(land, c.ink, 0.35)
    hl = mix(land, theme["accent"], e)
    sub = Image.new("RGB", (int(mw), int(mh)), sea)
    sd = ImageDraw.Draw(sub)
    hit_names = {rec["name"] for kind, rec in hits if kind in ("country", "state")}
    layers = [("country", D["countries"])]
    if any(kind == "state" for kind, _ in hits):
        layers.append(("state", D["us_states"]))
    for kind, recs in layers:
        for rec in recs:
            fill = hl if rec["name"] in hit_names and (kind == "state" or not any(
                k == "state" for k, _ in hits) or rec["name"] != "United States of America") else land
            if kind == "country" and rec["name"] == "United States of America" and len(layers) > 1:
                fill = land
            for poly in rec["poly"]:
                ring = poly[0]
                bb = (min(x for x, _ in ring), min(y for _, y in ring), max(x for x, _ in ring), max(y for _, y in ring))
                if bb[2] < bx0 or bb[0] > bx1 or bb[3] < by0 or bb[1] > by1:
                    continue
                pts_px = [P(lon, lat) for lon, lat in ring]
                sd.polygon(pts_px, fill=fill, outline=border)
                if len(pts_px) > 2:
                    sd.line(pts_px + [pts_px[0]], fill=border, width=max(1, int(1.6 * S)))
    # labels for highlighted places
    fl = c.font(30, True)
    for kind, rec in hits:
        if kind == "city":
            continue
        lx, ly = P(*rec["lonlat"])
        for q in pts:
            qx, qy = P(q["lon"], q["lat"])
            if abs(qx - lx) < 180 * S and abs(qy - ly) < 40 * S:
                ly = qy - 50 * S if ly <= qy else qy + 50 * S
        if 0 <= lx <= mw and 0 <= ly <= mh and e > 0.5:
            label = rec["name"] if len(rec["name"]) <= 18 else rec["names"][0] if len(rec["names"][0]) <= 18 else rec["name"][:18]
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                sd.text((lx + dx * S, ly + dy * S), label, font=fl, fill=c.panel, anchor="mm")
            sd.text((lx, ly), label, font=fl, fill=c.ink, anchor="mm")
    # points (cities, sites) pop in one by one
    fp = c.font(28, True)
    shown = len(pts) if e >= 0.999 else int(len(pts) * e + 0.5)
    for q in pts[:shown]:
        px, py = P(q["lon"], q["lat"])
        if not (0 <= px <= mw and 0 <= py <= mh):
            continue
        r = 12 * S
        sd.ellipse([px - r - 4 * S, py - r - 4 * S, px + r + 4 * S, py + r + 4 * S], fill=c.panel)
        sd.ellipse([px - r, py - r, px + r, py + r], fill=theme["accent"] if not hits else c.ink)
        if q.get("label"):
            anchor, tx = ("lm", px + 22 * S) if px < mw * 0.75 else ("rm", px - 22 * S)
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                sd.text((tx + dx * S, py + dy * S), q["label"], font=fp, fill=c.panel, anchor=anchor)
            sd.text((tx, py), q["label"], font=fp, fill=c.ink, anchor=anchor)
    # card with the map inside, rounded corners
    c.card(x0, y0, x0 + bw, y0 + bh)
    if title:
        f, tt = c.fit(title, bw - 60 * S, 44, 26, bold=True)
        d.text((x0 + bw / 2, y0 + 38 * S), tt, font=f, fill=c.ink, anchor="mm")
    mask = Image.new("L", sub.size, 0)
    rad = 26 * S
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, sub.width - 1, sub.height - 1],
                                           radius=rad if not title else 0, fill=255)
    if title:  # only the bottom corners are rounded
        ImageDraw.Draw(mask).rounded_rectangle([0, -rad, sub.width - 1, sub.height - 1], radius=rad, fill=255)
    img = getattr(d, "_image", None) or d.im
    img.paste(sub, (x0, y0 + top), mask)
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=28 * S, outline=c.ink,
                        width=max(2, int(pen.w * 0.45)))
    return "map"
