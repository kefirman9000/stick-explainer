"""YouTube descriptions: hook, what you'll learn, chapters, your footer, credits, hashtags — plus tags.

meta(llm, project)          the AI parts (hook, learn list, hashtags, tags) — made once, stored in project["yt"]
compose(project, opts, …)   the finished text, any time, without the AI (chapters come from the render)
"""
import json
import os
import re

DEFAULTS = {"desc_hashtags": 3, "desc_learn": True, "desc_chapters": True, "desc_credits": True,
            "desc_footer": "", "desc_cta": ""}


def _tag(t):
    """'black holes' -> '#BlackHoles' (letters and digits only, like YouTube wants)."""
    words = re.findall(r"[^\W_]+", str(t))
    tag = "".join(w[:1].upper() + w[1:] for w in words)
    return "#" + tag if tag and not tag.isdigit() and len(tag) <= 30 else ""


def meta(llm, project, log=print, cancel=None):
    """Ask the AI writer for the description parts. Returns {} if it can't help (compose() still works)."""
    from .script_gen import OllamaError
    from .filler import strip_filler
    script = " ".join(s.get("narration", "") for s in project.get("slides", []))[:5000]
    user = (f"Video title: {project.get('title', '')}\nScript: {script}\n\n"
            "Write YouTube description parts for this educational video.\n"
            "- hook: 1-2 sentences that make someone want to watch (a surprising fact or question from the video; "
            "no 'in this video', no 'subscribe')\n"
            "- learn: 3-5 short bullet points of what the viewer will learn (under 10 words each)\n"
            "- hashtags: 8 relevant hashtags, most important first, single words or CamelCase, no spaces\n"
            "- tags: 15 search tags people would type (short phrases)\n"
            + (f"Write the hook and learn list in {project['language']}.\n"
               if project.get("language") and project.get("language") != "English" else "") +
            'Return JSON: {"hook": "...", "learn": ["..."], "hashtags": ["#..."], "tags": ["..."]}')
    try:
        data = llm.chat_json("You write YouTube metadata for educational channels. Reply with JSON only.", user,
                             log=log, cancel=cancel)
    except OllamaError as e:
        if "Cancelled" in str(e):
            raise
        return {}
    if not isinstance(data, dict):
        return {}
    out = {"hook": strip_filler(str(data.get("hook") or "").strip()),
           "learn": [str(x).strip(" -•.") for x in (data.get("learn") or []) if str(x).strip()][:5],
           "hashtags": [h for h in (_tag(x) for x in (data.get("hashtags") or [])) if h][:15],
           "tags": [str(x).strip()[:60] for x in (data.get("tags") or []) if str(x).strip()][:20]}
    return {k: v for k, v in out.items() if v}


def hashtags_for(project, n):
    tags = list((project.get("yt") or {}).get("hashtags") or [])
    for t in project.get("tags") or []:  # fall back to the video's tags
        h = _tag(t)
        if h and h.lower() not in {x.lower() for x in tags}:
            tags.append(h)
    if not tags:  # last resort: the meaningful words of the title and topic
        stop = {"what", "when", "where", "which", "while", "with", "without", "your", "that", "this", "these",
                "those", "from", "into", "about", "really", "actually", "makes", "people", "things", "there",
                "their", "they", "will", "would", "could", "should", "have", "does", "explained", "everything",
                "works", "work", "make", "made"}
        words = re.findall(r"[A-Za-z]{4,}", f"{project.get('topic', '')} {project.get('title', '')}")
        seen, tags = set(), []
        for w in words:
            if w.lower() not in stop and not w.lower().endswith("ly") and w.lower() not in seen:
                seen.add(w.lower())
                tags.append(_tag(w))
    return tags[:max(0, int(n))]


def read_lines(folder, name):
    try:
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return [l.rstrip("\n") for l in f if l.strip()]
    except OSError:
        return []


def compose(project, opts=None, chapters=(), credits=()):
    """The finished description. opts: the desc_* settings."""
    o = dict(DEFAULTS)
    o.update({k: v for k, v in (opts or {}).items() if k in DEFAULTS})
    yt = project.get("yt") or {}
    parts = []
    hook = yt.get("hook") or (project.get("description") or "").split("\n")[0]
    if hook:
        parts.append(hook)
    body = (project.get("description") or "").strip()
    if body and body.split("\n")[0] != hook:
        parts.append(body)
    elif body and "\n" in body:  # keep the source line ("Source: …") under the hook
        parts.append(body.split("\n", 1)[1].strip())
    if o["desc_learn"]:
        learn = yt.get("learn") or [re.sub(r"^(part|section)\s*\d+[:.]\s*", "", s.get("title", ""), flags=re.I)
                                    for s in (project.get("outline") or [])[1:-1]]
        learn = [l for l in learn if l][:5]
        if learn:
            parts.append("In this video:\n" + "\n".join(f"• {l}" for l in learn))
    if o["desc_chapters"] and chapters:
        parts.append("Chapters\n" + "\n".join(chapters))
    if o["desc_cta"].strip():
        parts.append(o["desc_cta"].strip())
    if o["desc_footer"].strip():
        parts.append(o["desc_footer"].strip())
    if project.get("music_credit"):
        parts.append(project["music_credit"])
    if o["desc_credits"] and credits:
        parts.append("Image credits\n" + "\n".join(credits))
    tags = hashtags_for(project, o["desc_hashtags"])
    if tags:
        parts.append(" ".join(tags))
    return "\n\n".join(p for p in parts if p).strip() + "\n"


def upload_tags(project):
    """Tags for the upload: the AI's search tags first, then the script's, max 500 characters (YouTube's limit)."""
    seen, out, total = set(), [], 0
    for t in list((project.get("yt") or {}).get("tags") or []) + list(project.get("tags") or []):
        k = t.lower().strip()
        if k and k not in seen and total + len(t) + 1 <= 480:
            seen.add(k)
            out.append(t)
            total += len(t) + 1
    return out
