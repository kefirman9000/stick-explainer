"""More places to find real pictures that are free for monetized videos, used when Wikimedia Commons has
nothing good for a slide. Every result says where it came from and under which license, so it can be credited
and checked later (picture_licenses.txt, the description and the photo's corner credit).

- NASA Image and Video Library: NASA pictures are generally not copyrighted. NASA's logos/insignia are
  protected, so those are skipped, as are pictures whose description credits someone else or mentions
  copyright. People (astronauts, scientists) may be shown informationally, never as an endorsement.
- Openverse (WordPress): openly licensed pictures from Flickr and many other sites. Only public domain, CC0
  and CC BY (CC BY-SA when allowed) with commercial use; pictures tagged with logos are skipped.
- Pictures of people can be turned off (Look tab); pictures of children are never used.
- Smithsonian Open Access: CC0 media only (needs a free api.data.gov key). Smithsonian logos are excluded.
- The Met Open Access: public-domain artworks (CC0).

Every hit is {"title", "url", "urls", "page", "credit", "license", "caption", "source"}.
"""
import re

import requests

from .sources import UA

ORDER = ["nasa", "openverse", "smithsonian", "met"]
NAMES = {"nasa": "NASA Image Library", "openverse": "Openverse", "smithsonian": "Smithsonian Open Access",
         "met": "The Met Open Access", "commons": "Wikimedia Commons"}
ENABLED = {"nasa": True, "openverse": True, "smithsonian": True, "met": True}  # set from the settings
SI_KEY = ""          # api.data.gov key for the Smithsonian (free)
ALLOW_SA = False     # mirrors commons.ALLOW_SA
ALLOW_PEOPLE = True  # mirrors commons.ALLOW_PEOPLE

PEOPLE = re.compile(r"\b(portrait|people|person|persons|man|men|woman|women|girl|girls|boy|boys|child|children|"
                    r"kid|kids|baby|face|faces|selfie|crowd|astronaut|astronauts|crew|crewmember|"
                    r"administrator|ceremony|meeting|visit|visits|employee|employees|student|students|family|"
                    r"wedding|couple|actor|actress|singer|celebrity|politician|president|senator|governor|"
                    r"athlete|headshot|speaks|speaking|poses|posing|smiling)\b", re.I)
BRANDS = re.compile(r"\b(logo|logos|brand|branding|trademark|insignia|emblem|meatball|worm logo|patch|badge|"
                    r"mascot|advert|advertisement|billboard|packaging)\b", re.I)
OTHER_OWNER = re.compile(r"(©|\(c\)\s*\d|copyright|courtesy of|all rights reserved|used with permission|"
                         r"getty|reuters|associated press|\bAP photo\b)", re.I)


CHILDREN = re.compile(r"\b(child|children|kid|kids|baby|babies|infant|toddler|minor|minors|schoolgirl|schoolboy|"
                      r"schoolchildren|teen|teens|teenager|teenagers|boy|boys|girl|girls|pupil|pupils)\b", re.I)


def risky(*texts, people=True):
    """Logos/brands always; children always; other people only when pictures of people are turned off."""
    t = " ".join(str(x or "") for x in texts)
    return bool(BRANDS.search(t) or CHILDREN.search(t) or (people and not ALLOW_PEOPLE and PEOPLE.search(t)))


def enabled():
    return [k for k in ORDER if ENABLED.get(k) and (k != "smithsonian" or SI_KEY.strip())]


def signature():
    """Changes when the source settings change (so cached picks are redone)."""
    return ",".join(enabled()) + ("|sa" if ALLOW_SA else "") + ("|ppl" if ALLOW_PEOPLE else "")


def _short(t, n=70):
    t = re.sub(r"<[^>]+>", "", str(t or ""))
    t = re.sub(r"\s+", " ", t).strip().rstrip(".;:,")
    t = re.split(r"(?<=[.!?;])\s", t)[0].rstrip(".;:,")
    if len(t) > n:
        t = t[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return t[:1].upper() + t[1:] if t else ""


def _name(t, n=60):
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t[:n - 3] + "…" if len(t) > n else t


# ---------------------------------------------------------------- NASA
def nasa(query, limit=20):
    r = requests.get("https://images-api.nasa.gov/search", headers=UA, timeout=12,
                     params={"q": query, "media_type": "image", "page_size": limit})
    r.raise_for_status()
    out = []
    for it in (r.json().get("collection") or {}).get("items") or []:
        d = (it.get("data") or [{}])[0]
        nid = d.get("nasa_id") or ""
        title, desc = d.get("title") or "", d.get("description") or ""
        kws = " ".join(d.get("keywords") or [])
        if not nid or risky(title, desc, kws) or OTHER_OWNER.search(desc + " " + (d.get("secondary_creator") or "")):
            continue
        base = f"https://images-assets.nasa.gov/image/{nid}/{nid}"
        urls = [base + "~large.jpg", base + "~medium.jpg", base + "~orig.jpg"]  # original last (size-capped)
        center = d.get("center") or ""
        who = "NASA" + (f" {center}" if center and center.upper() not in ("HQ",) else "")
        out.append({"title": nid, "url": urls[0], "urls": urls, "about": f"{title} {desc[:400]} {kws}",
                    "page": f"https://images.nasa.gov/details/{nid}", "license": "Public domain (NASA)",
                    "credit": f"{who}, public domain, via NASA Image Library", "caption": _short(title),
                    "source": "nasa"})
    return out


# ---------------------------------------------------------------- Openverse
OV_LICENSES = {"cc0": "CC0", "pdm": "Public domain", "by": "CC BY", "by-sa": "CC BY-SA"}


def openverse(query, limit=20):
    lic = "cc0,pdm,by" + (",by-sa" if ALLOW_SA else "")
    r = requests.get("https://api.openverse.org/v1/images/", headers=UA, timeout=12, params={
        "q": query, "license": lic, "license_type": "commercial", "page_size": limit, "mature": "false"})
    r.raise_for_status()
    out = []
    for h in r.json().get("results") or []:
        code = (h.get("license") or "").lower()
        if code not in OV_LICENSES or (code == "by-sa" and not ALLOW_SA):
            continue
        if (h.get("source") or "").lower() in ("wikimedia",):   # Commons is searched directly, with its warnings
            continue
        if h.get("mature") or (h.get("filetype") or "jpg").lower() not in ("jpg", "jpeg", "png", ""):
            continue
        if (h.get("width") and h["width"] < 640) or (h.get("height") and h["height"] < 400):
            continue
        tags = " ".join(t.get("name", "") for t in h.get("tags") or [] if isinstance(t, dict))
        if risky(h.get("title"), tags):
            continue
        ver = (h.get("license_version") or "").strip()
        label = OV_LICENSES[code] + (f" {ver}" if ver and code not in ("cc0", "pdm") else "")
        if code == "cc0" and ver:
            label = f"CC0 {ver}"
        provider = (h.get("provider") or h.get("source") or "").replace("_", " ").title()
        creator = _name(h.get("creator") or "Unknown author")
        lic_txt = "public domain" if code == "pdm" else label
        out.append({"title": h.get("id", ""), "url": h.get("url"), "urls": [h.get("url")],
                    "about": f"{h.get('title') or ''} {tags}",
                    "page": h.get("foreign_landing_url") or "", "license": label,
                    "credit": f"{creator}, {lic_txt}, via Openverse ({provider})" if provider else
                              f"{creator}, {lic_txt}, via Openverse",
                    "caption": _short(h.get("title")), "source": "openverse"})
    return out


# ---------------------------------------------------------------- Smithsonian
def smithsonian(query, limit=20):
    if not SI_KEY.strip():
        return []
    r = requests.get("https://api.si.edu/openaccess/api/v1.0/search", headers=UA, timeout=12, params={
        "q": f"{query} AND online_media_type:Images", "rows": limit, "api_key": SI_KEY.strip()})
    r.raise_for_status()
    out = []
    for row in ((r.json().get("response") or {}).get("rows")) or []:
        c = row.get("content") or {}
        dn = c.get("descriptiveNonRepeating") or {}
        title = row.get("title") or (dn.get("title") or {}).get("content", "")
        unit = dn.get("data_source") or "Smithsonian Institution"
        if risky(title, unit, people=True):
            continue
        for m in (dn.get("online_media") or {}).get("media") or []:
            if (m.get("type") or "") != "Images" or (m.get("usage") or {}).get("access") != "CC0":
                continue
            base = m.get("content") or ""
            if not base:
                continue
            urls = [base + ("&" if "?" in base else "?") + "max=1600", base]
            out.append({"title": m.get("idsId") or row.get("id", ""), "url": urls[0], "urls": urls, "about": title,
                        "page": dn.get("record_link") or dn.get("guid") or "", "license": "CC0",
                        "credit": f"{_name(unit)}, CC0, via Smithsonian Open Access", "caption": _short(title),
                        "source": "smithsonian"})
            break
    return out


# ---------------------------------------------------------------- The Met
def met(query, limit=12):
    r = requests.get("https://collectionapi.metmuseum.org/public/collection/v1/search", headers=UA, timeout=12,
                     params={"q": query, "hasImages": "true"})
    r.raise_for_status()
    ids = (r.json().get("objectIDs") or [])[:limit]
    from concurrent.futures import ThreadPoolExecutor

    def obj(oid):
        try:
            return oid, requests.get(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{oid}",
                                     headers=UA, timeout=8).json()
        except Exception:
            return oid, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        objs = list(ex.map(obj, ids))
    out = []
    for oid, o in objs:
        if not o or not o.get("isPublicDomain") or not (o.get("primaryImage") or o.get("primaryImageSmall")):
            continue
        if risky(o.get("title"), o.get("objectName"), people=False):
            continue
        artist = _name(o.get("artistDisplayName") or "")
        cap = _short(o.get("title"))
        if o.get("objectDate"):
            cap = f"{cap} ({o['objectDate']})" if cap and len(cap) < 55 else cap
        # the web-size image first: the originals can be tens of megabytes
        urls = [u for u in (o.get("primaryImageSmall"), o.get("primaryImage")) if u]
        who = artist or "The Metropolitan Museum of Art"
        out.append({"title": f"met-{oid}", "url": urls[0], "urls": urls, "page": o.get("objectURL") or "",
                    "about": f"{o.get('title') or ''} {o.get('objectName') or ''} {o.get('culture') or ''} "
                             f"{' '.join(t.get('term', '') for t in o.get('tags') or [] if isinstance(t, dict))}",
                    "license": "Public domain (CC0)", "credit": f"{who}, public domain, via The Met Open Access",
                    "caption": cap, "source": "met"})
        if len(out) >= 4:
            break
    return out


SEARCH = {"nasa": nasa, "openverse": openverse, "smithsonian": smithsonian, "met": met}


def search_all(query, log=None, want=3):
    """Hits from the enabled extra sources, in order (NASA, Openverse, Smithsonian, The Met), stopping once
    there are `want` of them (want=0: ask every source)."""
    hits = []
    for k in enabled():
        try:
            hits += SEARCH[k](query)
        except Exception as e:
            if log:
                log(f"  {NAMES[k]} search failed for '{query}': {e.__class__.__name__}")
        if want and len(hits) >= want:
            break
    return hits


def source_of(credit):
    """'... via Openverse (Flickr) https://...' -> 'Openverse'."""
    for name in NAMES.values():
        if "via " + name in (credit or ""):
            return name
    return ""
