"""Free, properly licensed real pictures from Wikimedia Commons (maps, places, objects, diagrams,
historical images) with the credit line each license asks for."""
import hashlib
import html
import os
import re

import requests

from .sources import UA

API = "https://commons.wikimedia.org/w/api.php"
OK_LICENSE = re.compile(r"^(cc0|public domain|pd\b|pd-|cc by(-sa)? ?[1-4]\.\d|cc by(-sa)?$)", re.I)


def _strip(htmltext):
    t = re.sub(r"<[^>]+>", "", html.unescape(htmltext or ""))
    return re.sub(r"\s+", " ", t).strip()


def search(query, limit=12):
    r = requests.get(API, headers=UA, timeout=20, params={
        "action": "query", "format": "json", "formatversion": 2, "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": limit,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600})
    r.raise_for_status()
    pages = sorted(r.json().get("query", {}).get("pages", []), key=lambda p: p.get("index", 99))
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = _strip((meta.get("LicenseShortName") or {}).get("value", ""))
        if ii.get("mime") not in ("image/jpeg", "image/png") or not OK_LICENSE.match(lic):
            continue
        if (ii.get("width") or 0) < 640 or (ii.get("height") or 0) < 400:
            continue
        artist = _strip((meta.get("Artist") or {}).get("value", "")) or "Unknown author"
        if len(artist) > 60:
            artist = artist[:57] + "…"
        credit = f"{artist}, {lic}, via Wikimedia Commons"
        if lic.lower().startswith(("public domain", "pd")):
            credit = f"{artist}, public domain, via Wikimedia Commons"
        out.append({"title": p.get("title", ""), "url": ii.get("thumburl") or ii.get("url"),
                    "page": ii.get("descriptionurl", ""), "credit": credit, "license": lic})
    return out


def fetch_photo(query, folder, log=print):
    """Download the best match for a query. Returns (path, credit, page url) or (None, None, None)."""
    os.makedirs(folder, exist_ok=True)
    key = hashlib.sha1(query.lower().encode()).hexdigest()[:12]
    meta_path = os.path.join(folder, key + ".txt")
    img_path = os.path.join(folder, key + ".jpg")
    if os.path.isfile(img_path) and os.path.isfile(meta_path):
        credit, page = (open(meta_path, encoding="utf-8").read().split("\n") + [""])[:2]
        return img_path, credit, page
    try:
        hits = search(query)
    except Exception as e:
        log(f"  picture search failed for '{query}': {e.__class__.__name__}")
        return None, None, None
    for h in hits[:3]:
        try:
            data = requests.get(h["url"], headers=UA, timeout=60).content
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im.save(img_path, quality=92)
            with open(meta_path, "w", encoding="utf-8") as f:
                f.write(h["credit"] + "\n" + h["page"])
            return img_path, h["credit"], h["page"]
        except Exception:
            continue
    log(f"  no free picture found for '{query}'")
    return None, None, None
