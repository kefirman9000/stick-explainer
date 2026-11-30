"""Free, properly licensed real pictures from Wikimedia Commons (maps, places, objects, diagrams,
historical images) with the credit line each license asks for."""
import hashlib
import html
import os
import re

import requests

from .sources import UA

API = "https://commons.wikimedia.org/w/api.php"
# Free for monetized videos. Public domain / CC0 need nothing; CC BY needs a credit (it goes in the description).
FREE = re.compile(r"^(cc0|cc-zero|public domain|pd\b|pd-|no restrictions|cc by ?[1-4]\.\d|cc by$)", re.I)
# Share-alike: commercial use is allowed, but whether "share-alike" reaches a video that shows the photo is
# unclear — only used when the person turns it on.
SHARE_ALIKE = re.compile(r"^cc by-sa( ?[1-4]\.\d)?\b", re.I)
ALLOW_SA = False  # set from the settings before searching
ALLOW_PEOPLE = True  # pictures of identifiable people are allowed (informational use); children never are
CHILDREN = re.compile(r"\b(child|children|kid|kids|baby|babies|infant|toddler|minor|minors|schoolgirl|schoolboy|"
                      r"schoolchildren|teen|teens|teenager|teenagers|boy|boys|girl|girls|pupil|pupils)\b", re.I)


def license_ok(lic, meta=None, allow_sa=None):
    """Free for monetized videos? Refuses files Commons flags for trademarks or insignia, pictures of children,
    and — when pictures of people aren't allowed — files flagged for personality rights (identifiable people).
    Personality rights limit using a person to sell or endorse something, not showing them in an informational
    video, so with people allowed those files are used (never in the thumbnail)."""
    lic = (lic or "").strip()
    if re.search(r"\b(nc|nd|non-?commercial|no ?deriv|fair use|non-free)\b", lic, re.I):
        return False
    sa = ALLOW_SA if allow_sa is None else allow_sa
    if not (FREE.match(lic) or (sa and SHARE_ALIKE.match(lic))):
        return False
    restr = _strip(((meta or {}).get("Restrictions") or {}).get("value", "")).lower()
    if any(w in restr for w in ("trademark", "insignia")):
        return False
    if "personality" in restr and not ALLOW_PEOPLE:
        return False
    about = " ".join(_strip(((meta or {}).get(k) or {}).get("value", ""))
                     for k in ("ObjectName", "ImageDescription", "Categories"))
    return not CHILDREN.search(about)  # never pictures of children


CAMERA_NAME = re.compile(r"^(img|dsc|dscn|dscf|p\d|pict|photo|image|file|sam|gopr|dji|pxl)[\s_-]*\d+", re.I)


def caption_from(meta, file_title=""):
    """A short plain caption for a picture ("The Colosseum at sunset"), from its Commons description,
    its object name or its file name. '' when nothing readable is there."""
    def clean(t):
        t = _strip(t)
        t = re.sub(r"^(english|en|deutsch|français|español)\s*[:\-–]\s*", "", t, flags=re.I)
        t = re.split(r"(?<=[.!?;])\s|\s[—–]\s|\n", t)[0].strip().rstrip(".;:,")
        t = re.sub(r"\s*\((?:[^()]*\d{4}[^()]*|cropped|crop|edited|retouched)\)\s*", " ", t, flags=re.I).strip()
        if len(t) > 70:
            t = t[:70].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        return t
    name = re.sub(r"\.(jpe?g|png|tiff?|webp)$", "", (file_title or "").replace("File:", ""), flags=re.I)
    name = re.sub(r"[_]+", " ", name)
    name = re.sub(r"\b(19|20)\d{2}[-_ ]?\d{0,2}[-_ ]?\d{0,2}\b|\b\d{3,}\b", "", name)
    name = re.sub(r"\b(jan(uary|vier)?|feb(ruary)?|f[eé]vrier|mar(ch|s|zo)?|apr(il)?|avril|may|mai|june?|juin|"
                  r"july?|juillet|aug(ust)?|ao[uû]t|sep(t|tember)?|oct(ober)?|nov(ember)?|dec(ember)?|d[eé]cembre)\b",
                  "", name, flags=re.I)
    name = re.sub(r"\b(edit(ed)?|crop(ped)?|retouch(ed)?|rotated|restored|final|hdr|pano(rama)?|v\d+|\d+px)\b", "",
                  name, flags=re.I)
    name = re.sub(r"\s{2,}", " ", name).strip(" -,")
    for cand in (meta.get("ObjectName", {}).get("value", ""), meta.get("ImageDescription", {}).get("value", ""),
                 name):
        t = clean(cand)
        if t and not CAMERA_NAME.match(t) and re.search(r"[A-Za-z]{3}", t) and len(t.split()) <= 14 and (
                len(t.split()) >= 2 or len(t) >= 6) and t.lower() not in ("img", "dsc", "image", "photo", "file",
                                                                         "picture", "untitled"):
            return t[0].upper() + t[1:]
    return ""


SHORT_SOURCE = [("Wikimedia Commons", "Wikimedia"), ("NASA Image Library", "NASA"),
                ("Smithsonian Open Access", "Smithsonian"), ("The Met Open Access", "The Met")]


def short_credit(credit):
    """'Jane Doe, CC BY 4.0, via Wikimedia Commons' -> 'Photo: Jane Doe · CC BY 4.0 · Wikimedia' (the full line
    stays in the description). Openverse pictures name the site they came from ('· Flickr')."""
    parts = [x.strip() for x in str(credit or "").split(", ")]
    src = ""
    if parts and parts[-1].lower().startswith("via "):
        via = parts[-1][4:].strip()
        parts = parts[:-1]
        m = re.match(r"Openverse \((.+)\)$", via)
        src = m.group(1) if m else dict(SHORT_SOURCE).get(via, via)
    if len(parts) >= 2:
        who = ", ".join(parts[:-1])
        if src and who.lower().startswith(src.lower()):
            src = ""
        return f"Photo: {who} · {parts[-1]}" + (f" · {src}" if src else "")
    return f"Photo: {credit}" if credit else ""


def credit_line(meta, lic):
    artist = _strip((meta.get("Artist") or {}).get("value", "")) or "Unknown author"
    if len(artist) > 60:
        artist = artist[:57] + "…"
    if lic.lower().startswith(("public domain", "pd", "cc0", "cc-zero", "no restrictions")):
        return f"{artist}, public domain, via Wikimedia Commons"
    return f"{artist}, {lic}, via Wikimedia Commons"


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
        if ii.get("mime") not in ("image/jpeg", "image/png") or not license_ok(lic, meta):
            continue
        if (ii.get("width") or 0) < 640 or (ii.get("height") or 0) < 400:
            continue
        credit = credit_line(meta, lic)
        out.append({"title": p.get("title", ""), "url": ii.get("thumburl") or ii.get("url"),
                    "page": ii.get("descriptionurl", ""), "credit": credit, "license": lic,
                    "caption": caption_from(meta, p.get("title", ""))})
    return out


LAST_CAPTION = {}  # query -> caption of the picture fetch_photo picked


def fetch_photo(query, folder, log=print, skip=()):
    """Download the best match for a query. Returns (path, credit, page url) or (None, None, None).
    The picture's caption is in LAST_CAPTION[query]. skip: page urls not to use (for 'swap')."""
    skip = set(x for x in skip or () if x)
    os.makedirs(folder, exist_ok=True)
    from . import imagesources
    imagesources.ALLOW_SA = ALLOW_SA
    imagesources.ALLOW_PEOPLE = ALLOW_PEOPLE
    key = hashlib.sha1((query.lower() + ("|sa" if ALLOW_SA else "") + ("|ppl" if ALLOW_PEOPLE else "") + "|"
                        + imagesources.signature()
                        + ("|skip:" + "|".join(sorted(skip)) if skip else "")).encode()).hexdigest()[:12]
    meta_path = os.path.join(folder, key + ".txt")
    img_path = os.path.join(folder, key + ".jpg")
    if os.path.isfile(img_path) and os.path.isfile(meta_path):
        credit, page, cap = (open(meta_path, encoding="utf-8").read().split("\n") + ["", ""])[:3]
        LAST_CAPTION[query] = cap
        return img_path, credit, page
    try:
        hits = [h for h in search(query) if h["page"] not in skip][:3]
    except Exception as e:
        log(f"  Wikimedia Commons search failed for '{query}': {e.__class__.__name__}")
        hits = []
    if not hits:  # nothing free on Commons: NASA, Openverse, Smithsonian, The Met (whichever are on)
        hits = [h for h in imagesources.search_all(query, log) if h["page"] not in skip][:4]
    from PIL import Image
    import io
    for h in hits:
        im = None
        for u in h.get("urls") or [h["url"]]:
            try:
                r = requests.get(u, headers=UA, timeout=60)
                if r.status_code != 200:
                    continue
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                if im.width < 640 or im.height < 400:
                    im = None
                    continue
                break
            except Exception:
                im = None
        if im is None:
            continue
        try:
            if max(im.size) > 2400:
                im.thumbnail((2400, 2400))
            im.save(img_path, quality=92)
            with open(meta_path, "w", encoding="utf-8") as f:
                f.write(h["credit"] + "\n" + h["page"] + "\n" + h.get("caption", ""))
            LAST_CAPTION[query] = h.get("caption", "")
            return img_path, h["credit"], h["page"]
        except Exception:
            continue
    log(f"  no free picture found for '{query}'")
    return None, None, None


# ---------------------------------------------------------------- pictures from a Wikipedia article
SKIP_NAME = re.compile(r"(flag|logo|icon|symbol|coat[_ ]of[_ ]arms|emblem|seal[_ .]|signature|locator|location[_ ]map|"
                       r"\bmap\b|_map|map_|blank|wiki|commons-|question_book|edit-|ambox|padlock|stub|disambig|"
                       r"portal|crystal_clear|nuvola|red_pog|arrow|button|diagram_?key)", re.I)


def find_article(text_or_url, lang="en"):
    """(title, lang) of the Wikipedia article for a link or a topic, or (None, lang)."""
    from .sources import WIKI_RE
    from urllib.parse import unquote
    m = WIKI_RE.match((text_or_url or "").strip())
    if m:
        return unquote(m.group(2)).replace("_", " "), m.group(1)
    try:
        r = requests.get(f"https://{lang}.wikipedia.org/w/api.php", headers=UA, timeout=20, params={
            "action": "query", "list": "search", "srsearch": text_or_url[:200], "srlimit": 1, "format": "json",
            "formatversion": 2})
        r.raise_for_status()
        hits = r.json().get("query", {}).get("search", [])
        return (hits[0]["title"], lang) if hits else (None, lang)
    except Exception:
        return None, lang


def article_images(title, lang="en", limit=40):
    """Pictures in an article that are free for monetized videos and fit a 16:9 screen well, in page order, lead
    image first. Each: {file, url, page, credit, words, w, h}."""
    base = f"https://{lang}.wikipedia.org/w/api.php"
    r = requests.get(base, headers=UA, timeout=20, params={
        "action": "parse", "page": title, "prop": "images", "redirects": 1, "format": "json", "formatversion": 2})
    r.raise_for_status()
    files = [f for f in (r.json().get("parse", {}).get("images") or []) if not SKIP_NAME.search(f)]
    lead = None
    try:
        r2 = requests.get(base, headers=UA, timeout=20, params={
            "action": "query", "titles": title, "prop": "pageimages", "piprop": "name", "redirects": 1,
            "format": "json", "formatversion": 2})
        pg = (r2.json().get("query", {}).get("pages") or [{}])[0]
        lead = pg.get("pageimage")
    except Exception:
        pass
    if lead and lead in files:
        files.remove(lead)
        files.insert(0, lead)
    files = [f for f in files if re.search(r"\.(jpe?g|png)$", f, re.I)][:limit]
    out = []
    for i in range(0, len(files), 20):  # Commons only: files uploaded locally to Wikipedia are often non-free
        batch = files[i:i + 20]
        r3 = requests.get(API, headers=UA, timeout=30, params={
            "action": "query", "titles": "|".join("File:" + f for f in batch), "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600, "format": "json", "formatversion": 2})
        r3.raise_for_status()
        info = {p.get("title", "")[5:].replace(" ", "_"): p for p in r3.json().get("query", {}).get("pages", [])}
        for f in batch:
            p = info.get(f.replace(" ", "_"))
            if not p or p.get("missing") or not p.get("imageinfo"):
                continue
            ii = p["imageinfo"][0]
            meta = ii.get("extmetadata") or {}
            lic = _strip((meta.get("LicenseShortName") or {}).get("value", ""))
            w, h = ii.get("width") or 0, ii.get("height") or 0
            if ii.get("mime") not in ("image/jpeg", "image/png") or not license_ok(lic, meta):
                continue
            if w < 800 or h < 450 or not (0.62 <= w / max(1, h) <= 2.4):  # big enough, a shape that fits 16:9
                continue
            desc = _strip((meta.get("ImageDescription") or {}).get("value", ""))[:300]
            name = re.sub(r"\.(jpe?g|png)$", "", f, flags=re.I).replace("_", " ")
            out.append({"file": f, "url": ii.get("thumburl") or ii.get("url"), "page": ii.get("descriptionurl", ""),
                        "credit": credit_line(meta, lic), "words": f"{name} {desc}", "w": w, "h": h,
                        "caption": caption_from(meta, f),
                        "lead": f == lead})
    return out


def download(img, folder):
    """Save one picture (cached). Returns its path or None."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "wiki_" + hashlib.sha1(img["file"].encode()).hexdigest()[:12] + ".jpg")
    if os.path.isfile(path):
        return path
    try:
        from PIL import Image
        import io
        data = requests.get(img["url"], headers=UA, timeout=60).content
        Image.open(io.BytesIO(data)).convert("RGB").save(path, quality=92)
        return path
    except Exception:
        return None


STOP = set("""this that with from were they their there which what when where would could should about into than
then them these those have has had been being also more most other such only over very some many much just like
image photo picture file view from jpg png the and for are was its his her one two three new old""".split())


def _words(text):
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in STOP}


def slide_busy(sl):
    """Already has a chart, diagram, board or photo (or is a special slide): leave it alone."""
    from .slide import BIG_PANELS
    from .diagrams import resolve
    if sl.get("_endscreen") or sl.get("_combined") or sl.get("visual") == "comfy":
        return True
    return any((p.get("name") or "").lower() in BIG_PANELS or resolve((p.get("name") or "").lower())
               for p in sl.get("props") or [] if isinstance(p, dict))


def search_query(slide, topic):
    """A picture search for a plain slide: its headline's key words plus the video's topic."""
    cap = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]{3,}", slide.get("caption") or "") if w.lower() not in STOP]
    top = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]{3,}", topic or "") if w.lower() not in STOP]
    if not cap:
        return ""
    words = list(dict.fromkeys(cap[:3] + [w for w in top[:2] if w.lower() not in {c.lower() for c in cap}]))
    return " ".join(words)


def assign(slides, images, max_share=3):
    """Which picture goes on which slide: [(slide index, image)]. Each picture on the slide whose words match
    its caption best, at most one per slide, never on two slides in a row, at most one slide in `max_share`.
    Slides that already show a chart, diagram, board or photo are left alone."""
    from .slide import BIG_PANELS
    from .diagrams import resolve

    busy = slide_busy
    sw = [_words(f"{s.get('caption', '')} {s.get('narration', '')}") for s in slides]
    pairs = []
    for k, img in enumerate(images):
        iw = _words(img["words"])
        for i, words in enumerate(sw):
            if busy(slides[i]):
                continue
            score = len(iw & words)
            if img.get("lead") and i < 4:
                score += 1.5  # the article's main picture belongs near the start
            if score >= 1:
                pairs.append((score, -i, i, k))
    pairs.sort(reverse=True)
    cap = max(1, len(slides) // max(1, max_share))
    used_s, used_i, out = set(), set(), []
    for score, _, i, k in pairs:
        if len(out) >= cap:
            break
        if i in used_s or k in used_i or (i - 1) in used_s or (i + 1) in used_s:
            continue
        used_s.add(i)
        used_i.add(k)
        out.append((i, images[k]))
    return sorted(out, key=lambda r: r[0])
