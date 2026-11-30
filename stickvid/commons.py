"""Free, properly licensed real pictures from Wikimedia Commons (maps, places, objects, diagrams,
historical images) with the credit line each license asks for."""
import hashlib
import html
import os
import re

import time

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
        about = " ".join([p.get("title", "")] + [_strip((meta.get(k) or {}).get("value", ""))[:400]
                                                 for k in ("ObjectName", "ImageDescription", "Categories")])
        out.append({"title": p.get("title", ""), "url": ii.get("thumburl") or ii.get("url"),
                    "page": ii.get("descriptionurl", ""), "credit": credit, "license": lic,
                    "caption": caption_from(meta, p.get("title", "")), "about": about})
    return out


LAST_CAPTION = {}  # query -> caption of the picture fetch_photo picked


def fetch_photo(query, folder, log=print, skip=(), topic=""):
    """Download the best match for a query. Returns (path, credit, page url) or (None, None, None).
    The picture's caption is in LAST_CAPTION[query]. skip: page urls not to use (for 'swap')."""
    skip = set(x for x in skip or () if x)
    os.makedirs(folder, exist_ok=True)
    from . import imagesources
    imagesources.ALLOW_SA = ALLOW_SA
    imagesources.ALLOW_PEOPLE = ALLOW_PEOPLE
    key = hashlib.sha1((query.lower() + "|rel2" + ("|sa" if ALLOW_SA else "") + ("|ppl" if ALLOW_PEOPLE else "") + "|"
                        + imagesources.signature()
                        + ("|skip:" + "|".join(sorted(skip)) if skip else "")).encode()).hexdigest()[:12]
    meta_path = os.path.join(folder, key + ".txt")
    img_path = os.path.join(folder, key + ".jpg")
    if os.path.isfile(img_path) and os.path.isfile(meta_path):
        credit, page, cap = (open(meta_path, encoding="utf-8").read().split("\n") + ["", ""])[:3]
        LAST_CAPTION[query] = cap
        return img_path, credit, page
    try:
        hits = relevant([h for h in search(query) if h["page"] not in skip], query, topic)[:3]
    except Exception as e:
        log(f"  Wikimedia Commons search failed for '{query}': {e.__class__.__name__}")
        hits = []
    if not hits:  # nothing free on Commons: NASA, Openverse, Smithsonian, The Met (whichever are on)
        hits = relevant([h for h in imagesources.search_all(query, log) if h["page"] not in skip], query, topic)[:4]
    if not hits:
        log(f"  no picture clearly about '{query}' — that slide stays drawn")
    deadline = time.time() + 75
    for h in hits:
        im = _download_image(h, timeout=20, deadline=deadline)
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


MAX_BYTES = 25 * 1024 * 1024  # skip giant originals (some museum scans are 50+ MB)


def _download_image(h, timeout=15, deadline=None):
    """The picture for a hit (PIL image, at least 640x400), or None. Each try is cut off after `timeout`
    seconds, files over MAX_BYTES are skipped, and nothing starts after `deadline` (time.time())."""
    from PIL import Image
    import io
    for u in h.get("urls") or [h["url"]]:
        if deadline and time.time() > deadline:
            return None
        try:
            with requests.get(u, headers=UA, timeout=(8, timeout), stream=True) as r:
                if r.status_code != 200 or int(r.headers.get("Content-Length") or 0) > MAX_BYTES:
                    continue
                buf, t0 = io.BytesIO(), time.time()
                for chunk in r.iter_content(1 << 16):
                    buf.write(chunk)
                    if buf.tell() > MAX_BYTES or time.time() - t0 > timeout * 2:
                        raise IOError("too big or too slow")
            im = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
            if im.width >= 640 and im.height >= 400:
                return im
        except Exception:
            continue
    return None


def choices(query, folder, topic="", n=8, log=print, skip=(), cancel=None, progress=None, limit_s=60):
    """Several free pictures for a search, for you to choose from: every source that's switched on, best match
    first. Each is downloaded (so it's ready to use) and comes back as
    {"path", "credit", "page", "caption", "source", "relevance"}. Licenses are checked exactly as for automatic
    pictures; how well each matches the words is only used for the order. Sources are searched and pictures
    downloaded side by side, and it gives up after about `limit_s` seconds with what it has."""
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    from . import imagesources
    imagesources.ALLOW_SA, imagesources.ALLOW_PEOPLE = ALLOW_SA, ALLOW_PEOPLE
    deadline = time.time() + limit_s
    say = progress or (lambda m: None)
    skip = set(x for x in skip or () if x)
    say("Searching Wikimedia Commons" + "".join(", " + imagesources.NAMES[k] for k in imagesources.enabled()) + "…")
    jobs = {"Wikimedia Commons": lambda: search(query, limit=20)}
    for k in imagesources.enabled():
        jobs[imagesources.NAMES[k]] = (lambda k=k: imagesources.SEARCH[k](query))
    hits = []
    sx = ThreadPoolExecutor(max_workers=len(jobs))
    futs = {sx.submit(f): name for name, f in jobs.items()}
    done, _ = wait(futs, timeout=max(5, min(15, deadline - time.time())))
    for name in jobs:  # keep Commons first, then the others in their usual order
        for f in done:
            if futs[f] != name:
                continue
            try:
                hits += f.result()
            except Exception as e:
                log(f"  {name} search failed: {e.__class__.__name__}")
    late = [futs[f] for f in futs if f not in done]
    if late:
        log("  no answer yet from " + ", ".join(late) + " — went on without it")
    sx.shutdown(wait=False, cancel_futures=True)
    seen, ranked = set(), []
    for k, h in enumerate(hits):
        if h["page"] in skip or h["page"] in seen:
            continue
        seen.add(h["page"])
        ranked.append((relevance(h, query, topic), -k, h))
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
    ranked = ranked[: n * 2]
    os.makedirs(folder, exist_ok=True)
    say(f"Found {len(ranked)} — downloading the best {min(n, len(ranked))}…")

    def grab(item):
        score, _, h = item
        im = _download_image(h, timeout=15, deadline=deadline)
        if im is None:
            return None
        if max(im.size) > 2400:
            im.thumbnail((2400, 2400))
        path = os.path.join(folder, "pick_" + hashlib.sha1(h["page"].encode()).hexdigest()[:12] + ".jpg")
        im.save(path, quality=92)
        return {"path": path, "credit": h["credit"], "page": h["page"], "caption": h.get("caption", ""),
                "source": imagesources.source_of(h["credit"]) or "Wikimedia Commons",
                "short": short_credit(h["credit"]), "relevance": round(score, 2), "_rank": -item[1]}
    out = []
    ex = ThreadPoolExecutor(max_workers=6)
    pending = {ex.submit(grab, r) for r in ranked}
    while pending and len(out) < n and time.time() < deadline and not (cancel and cancel()):
        done, pending = wait(pending, timeout=1.0, return_when=FIRST_COMPLETED)
        for f in done:
            try:
                r = f.result()
            except Exception:
                r = None
            if r:
                out.append(r)
                say(f"Downloaded {len(out)} of {min(n, len(ranked))}…")
    for f in pending:
        f.cancel()
    ex.shutdown(wait=False, cancel_futures=True)
    out.sort(key=lambda c: (-c["relevance"], c["_rank"]))
    return out[:n]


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


# headline words that say nothing about what a picture should show
ABSTRACT = set("""why how what really actually truly matters matter secret secrets truth surprising surprise
quietly simply basically huge tiny little biggest small large great better best worst good bad real reason reasons
thing things stuff way ways power rise fall future past today history story stories part parts step steps
fact facts myth myths answer question idea ideas problem problems change changes first last next final
important strange weird amazing incredible famous hidden lost begins beginning ending start finally inside
behind beyond together everything nothing something someone everyone people time times years year days
means mean makes make made works work working using used uses keep keeps getting gets lets look looks
everywhere anywhere nowhere trouble troubles happened happens happen rises rising rose falls falling comes
coming goes going gone worse more less enough again still even ever never always often almost around
meet meeting introducing intro introduction welcome meanwhile""".split())
_SHORT = set("""the and for are was its his her one two new old but not you all any can had has him how man may now
our out own say she too use who why yes yet get got let put see set way day big top end try ask""".split())


def _terms(text):
    return [w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", text or "")
            if w.lower() not in STOP and w.lower() not in ABSTRACT and w.lower() not in _SHORT]


def _proper(text):
    """Names and places in running text: capitalised words that don't just start a sentence (a capitalised
    first word counts only if it also appears capitalised later, or isn't an everyday word)."""
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", text or ""):
        words = [re.sub(r"['’]s$", "", w) for w in re.findall(r"[A-Za-z][A-Za-z'’-]+", sent)]
        run = []
        for k, w in enumerate(words + [""]):
            low = w.lower()
            ok = w[:1].isupper() and len(w) > 2 and low not in STOP and low not in ABSTRACT and low not in (
                "the", "this", "that", "but", "and", "so", "now", "here", "then", "in", "on", "at", "it", "its",
                "they", "we", "you", "he", "she", "our", "his", "her", "their", "what", "when", "why", "how",
                "your", "my", "us", "them", "if", "as", "for", "with", "imagine", "picture", "think", "yes", "no")
            if ok and k == 0 and low in _COMMONISH:
                ok = False
            if ok:
                run.append(w)
            else:
                if run:
                    out.append(" ".join(run))
                run = []
    return out


_COMMONISH = set("""after before during since while because although however later today some many most each
every both other another first second last next once there these those""".split())


def search_query(slide, topic):
    """A picture search for a plain slide: the most concrete thing it's about (a name or place from the headline or
    narration, else the headline's concrete words), plus the video's topic. '' when there's nothing concrete —
    then the slide stays drawn instead of getting a random picture."""
    cap, nar = slide.get("caption") or "", slide.get("narration") or ""
    top = _terms(topic)[:2]
    tl = {x.lower() for x in top} | {_stem(x) for x in top}
    words = [w for w in _terms(cap) if w.lower() not in tl and _stem(w) not in tl]
    subject = " ".join(words[:3])  # the headline's concrete words first ("Red Spot", "Aqueducts")
    if not subject:  # an abstract headline ("Why It Matters"): a name or place from the narration
        for p in _proper(nar):
            if p.lower() not in tl and _stem(p) not in tl and p.lower() not in (topic or "").lower():
                subject = p
                break
    if not subject:
        return ""
    extra = [w for w in top if w.lower() not in subject.lower()]
    return " ".join([subject] + extra[:1])


def _stem(w):
    w = w.lower()
    for suf in ("ies", "es", "s", "ing", "ed", "al", "an", "ian"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[:-len(suf)]
    return w


def relevance(hit, query, topic=""):
    """How clearly a found picture is about the search: subject words found in its title, description and
    categories count most; topic words add a little. 0 = not about it."""
    about = " ".join(str(hit.get(k) or "") for k in ("about", "title", "caption"))
    have = {_stem(w) for w in re.findall(r"[A-Za-z]{3,}", about)}
    tw = {_stem(w) for w in _terms(topic)}
    q = [_stem(w) for w in re.findall(r"[A-Za-z]{3,}", query or "") if w.lower() not in STOP]
    subj = [w for w in q if w not in tw] or q
    hit_subj = sum(1 for w in subj if w in have)
    if not hit_subj:
        return 0.0
    return hit_subj / len(subj) + 0.3 * sum(1 for w in tw if w in have)


def relevant(hits, query, topic=""):
    """Hits that are clearly about the search, best first (ties keep the search engine's order)."""
    scored = [(relevance(h, query, topic), -k, h) for k, h in enumerate(hits)]
    need = 0.5 if len(re.findall(r"[A-Za-z]{3,}", query or "")) > 1 else 0.99
    return [h for s, _, h in sorted(scored, key=lambda x: (x[0], x[1]), reverse=True) if s >= need]


def assign(slides, images, max_share=3):
    """Which picture goes on which slide: [(slide index, image)]. Each picture on the slide whose words match
    its caption best, at most one per slide, never on two slides in a row, at most one slide in `max_share`.
    Slides that already show a chart, diagram, board or photo are left alone."""
    from .slide import BIG_PANELS
    from .diagrams import resolve

    busy = slide_busy
    sw = [{_stem(w) for w in _words(f"{s.get('caption', '')} {s.get('narration', '')}")} for s in slides]
    pairs = []
    for k, img in enumerate(images):
        iw = {_stem(w) for w in _words(img["words"]) if w not in ABSTRACT}
        for i, words in enumerate(sw):
            if busy(slides[i]):
                continue
            common = iw & words
            capw = {_stem(w) for w in _words(slides[i].get("caption", ""))}
            # a long / specific shared word counts fully, a short everyday one only half; headline words double
            score = sum((1.0 if len(w) >= 6 else 0.5) * (2 if w in capw else 1) for w in common)
            if img.get("lead") and i < 4:
                score += 1.5  # the article's main picture belongs near the start
            if score >= 2:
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
