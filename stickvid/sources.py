"""Research sources for a video: a Wikipedia link, any web page, or pasted text (e.g. a whole Wikipedia page).
Also topic ideas: Wikipedia's most-read articles today.

A source is {"title", "url", "sections": [(heading, text), ...]}.
"""
import datetime
import html
import re
from urllib.parse import urlparse, unquote

import requests

UA = {"User-Agent": "StickExplainer/1.0 (desktop app; https://github.com/kefirman9000/stick-explainer)"}
WIKI_RE = re.compile(r"https?://([a-z\-]+)\.(?:m\.)?wikipedia\.org/wiki/([^?#]+)", re.I)


def is_url(text):
    t = text.strip()
    return bool(re.match(r"^https?://\S+$", t))


def word_count(t):
    return len(re.findall(r"\b[\w'’-]+\b", t or ""))


SKIP_SECTIONS = {"references", "external links", "see also", "notes", "further reading", "bibliography",
                 "sources", "citations", "footnotes", "works cited", "gallery"}


def _split_wiki_plaintext(text):
    """Split 'explaintext' output (== Heading == lines) into sections, dropping reference-type sections."""
    skip = {"references", "external links", "see also", "notes", "further reading", "bibliography", "sources",
            "citations", "footnotes", "works cited", "gallery"}
    sections, head, buf = [], "Overview", []
    for line in text.splitlines():
        m = re.match(r"^\s*(=+)\s*(.+?)\s*\1\s*$", line)
        if m:
            if buf:
                sections.append((head, "\n".join(buf).strip()))
            head, buf = m.group(2), []
        else:
            buf.append(line)
    if buf:
        sections.append((head, "\n".join(buf).strip()))
    return [(h, t) for h, t in sections if t and h.lower() not in skip]


def fetch_wikipedia(url_or_title, lang="en"):
    m = WIKI_RE.match(url_or_title.strip())
    if m:
        lang, title = m.group(1), unquote(m.group(2)).replace("_", " ")
    else:
        title = url_or_title.strip()
    r = requests.get(f"https://{lang}.wikipedia.org/w/api.php", headers=UA, timeout=30, params={
        "action": "query", "prop": "extracts", "explaintext": 1, "exsectionformat": "wiki", "redirects": 1,
        "titles": title, "format": "json", "formatversion": 2})
    r.raise_for_status()
    pages = r.json().get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        raise RuntimeError(f"Wikipedia has no page called '{title}'.")
    p = pages[0]
    secs = _split_wiki_plaintext(p.get("extract", ""))
    return {"title": p["title"], "url": f"https://{lang}.wikipedia.org/wiki/{p['title'].replace(' ', '_')}",
            "sections": secs}


def fetch_webpage(url):
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    h = r.text
    title = re.search(r"<title[^>]*>(.*?)</title>", h, re.S | re.I)
    title = html.unescape(title.group(1).strip()) if title else urlparse(url).netloc
    h = re.sub(r"(?is)<(script|style|nav|footer|header|aside|form|noscript|svg)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?i)<h[1-3][^>]*>", "\n== ", h)
    h = re.sub(r"(?i)</h[1-3]>", " ==\n", h)
    h = re.sub(r"(?i)<(br|/p|/li|/div)[^>]*>", "\n", h)
    text = html.unescape(re.sub(r"<[^>]+>", " ", h))
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in text.splitlines()]
    lines = [l for l in lines if l and (l.startswith("==") or word_count(l) >= 6)]
    secs = _split_wiki_plaintext("\n".join(lines))
    if not secs:
        raise RuntimeError("Couldn't find readable text on that page.")
    return {"title": title, "url": url, "sections": secs}


def from_pasted(text, title=""):
    """Pasted article text. Understands Wikipedia-style '== Heading ==' lines, short heading-like lines,
    or just splits into ~500-word parts."""
    text = text.replace("\r\n", "\n")
    text = re.sub(r"\[(\d+|[a-z]|citation needed|edit|note \d+)\]", "", text)  # [12], [edit] from wiki copies
    text = re.sub(r"(?im)^\s*(from wikipedia, the free encyclopedia|jump to (navigation|search)|"
                  r"this article is about .*|for other uses, see .*)\s*$", "", text)
    if re.search(r"^\s*==.+==\s*$", text, re.M):
        secs = _split_wiki_plaintext(text)
    else:
        secs, head, buf = [], "Overview", []
        for line in text.split("\n"):
            s = line.strip()
            looks_heading = (0 < word_count(s) <= 7 and not re.search(r"[.!?,:;]$", s) and s[:1].isupper()
                             and buf and word_count("\n".join(buf)) > 40)
            if looks_heading:
                secs.append((head, "\n".join(buf).strip()))
                head, buf = s, []
            else:
                buf.append(line)
        if buf:
            secs.append((head, "\n".join(buf).strip()))
        cut = next((i for i, (h, _) in enumerate(secs) if h.lower() in SKIP_SECTIONS), None)
        secs = [(h, t) for h, t in (secs[:cut] if cut else secs) if t]
        if len(secs) == 1 and word_count(secs[0][1]) > 900:
            paras = [p for p in re.split(r"\n\s*\n", secs[0][1]) if p.strip()]
            secs, cur = [], []
            for p in paras:
                cur.append(p)
                if word_count("\n\n".join(cur)) >= 500:
                    secs.append((f"Part {len(secs) + 1}", "\n\n".join(cur)))
                    cur = []
            if cur:
                secs.append((f"Part {len(secs) + 1}", "\n\n".join(cur)))
    if not title:
        first = text.strip().split("\n", 1)[0].strip()
        title = first if 0 < word_count(first) <= 10 else "Pasted article"
    return {"title": title, "url": "", "sections": secs}


def load_source(text_or_url, title=""):
    t = (text_or_url or "").strip()
    if not t:
        raise RuntimeError("Nothing to load.")
    if is_url(t):
        return fetch_wikipedia(t) if WIKI_RE.match(t) else fetch_webpage(t)
    return from_pasted(t, title)


def source_words(src):
    return sum(word_count(t) for _, t in src["sections"])


def source_digest(src, budget_chars=12000):
    """Compact view of the whole source for outlining: numbered headings + the start of each section."""
    n = len(src["sections"]) or 1
    per = max(300, budget_chars // n)
    parts = []
    for i, (h, t) in enumerate(src["sections"]):
        body = re.sub(r"\s+", " ", t)
        parts.append(f"[{i}] {h}: {body[:per]}{'…' if len(body) > per else ''}")
    return "\n".join(parts)[:budget_chars * 2]


def source_text_for(src, idxs, query="", budget_chars=7000):
    """Text of chosen source sections (falls back to keyword overlap with the query)."""
    secs = src["sections"]
    idxs = [i for i in (idxs or []) if isinstance(i, int) and 0 <= i < len(secs)]
    if not idxs and query:
        q = set(w for w in re.findall(r"[a-z]{4,}", query.lower()))
        scored = sorted(range(len(secs)), key=lambda i: -len(q & set(re.findall(r"[a-z]{4,}",
                                                                             (secs[i][0] + secs[i][1]).lower()))))
        idxs = scored[:3]
    out, used = [], 0
    for i in idxs:
        h, t = secs[i]
        room = budget_chars - used
        if room < 300:
            break
        chunk = re.sub(r"\s+", " ", t)[:room]
        out.append(f"## {h}\n{chunk}")
        used += len(chunk)
    return "\n\n".join(out)


def wikipedia_trending(lang="en", day=None, limit=25):
    """Most-read Wikipedia articles yesterday (good topic ideas)."""
    day = day or (datetime.datetime.utcnow() - datetime.timedelta(days=1))
    url = f"https://api.wikimedia.org/feed/v1/wikipedia/{lang}/featured/{day:%Y/%m/%d}"
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    j = r.json()
    out = []
    tfa = j.get("tfa")
    if tfa:
        out.append({"title": tfa["normalizedtitle"], "hook": "Today's featured article — " +
                    (tfa.get("description") or ""), "url": tfa["content_urls"]["desktop"]["page"]})
    for a in (j.get("mostread") or {}).get("articles", []):
        t = a.get("normalizedtitle", "")
        if t.startswith(("Main Page", "Special:", "Deaths in", "Wikipedia:")):
            continue
        out.append({"title": t, "hook": a.get("description") or "",
                    "url": a["content_urls"]["desktop"]["page"], "views": a.get("views", 0)})
        if len(out) >= limit:
            break
    return out
