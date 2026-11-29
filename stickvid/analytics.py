"""Learn from your own videos: YouTube Analytics retention, matched to the exact slides where viewers leave,
turned into short lessons that are added to future script prompts."""
import datetime as dt
import json
import os

from . import youtube


def video_stats(yt, ids):
    """{video id: {"views", "avg_pct", "avg_sec"}} for uploaded videos."""
    if not ids:
        return {}
    an = youtube.analytics_client(yt)
    out = {}
    for k in range(0, len(ids), 40):
        chunk = ids[k:k + 40]
        r = an.reports().query(ids="channel==MINE", startDate="2015-01-01", endDate=dt.date.today().isoformat(),
                               metrics="views,averageViewPercentage,averageViewDuration", dimensions="video",
                               filters="video==" + ",".join(chunk), maxResults=200).execute()
        for row in r.get("rows", []) or []:
            out[row[0]] = {"views": int(row[1]), "avg_pct": float(row[2]), "avg_sec": float(row[3])}
    return out


def retention(yt, video_id):
    """[(fraction of video, audience watch ratio, relative retention)] — needs a few days of data."""
    an = youtube.analytics_client(yt)
    r = an.reports().query(ids="channel==MINE", startDate="2015-01-01", endDate=dt.date.today().isoformat(),
                           metrics="audienceWatchRatio,relativeRetentionPerformance",
                           dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id};audienceType==ORGANIC"
                           ).execute()
    return [(float(a), float(b), float(c)) for a, b, c in (r.get("rows") or [])]


def load_timeline(folder):
    p = os.path.join(folder or "", "timeline.json")
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def slide_at(tl, seconds):
    for row in tl["slides"]:
        if row["start"] <= seconds < row["end"]:
            return row
    return None


def analyze(curve, tl):
    """Find where viewers leave. Returns a dict with retention at 30 s and the 3 steepest drops (with slides)."""
    if not curve:
        return None
    dur = tl["duration"] if tl else None
    at30 = None
    if dur:
        frac30 = 30 / dur
        at30 = min(curve, key=lambda r: abs(r[0] - frac30))[1]
    drops = []
    for (f0, w0, _), (f1, w1, _) in zip(curve, curve[1:]):
        if f0 < 0.02:  # ignore the very first second's noise
            continue
        drops.append((w0 - w1, f0))
    drops.sort(reverse=True)
    worst = []
    for amount, frac in drops[:3]:
        if amount <= 0:
            continue
        sec = frac * dur if dur else None
        row = slide_at(tl, sec) if (tl and sec is not None) else None
        worst.append({"at_seconds": round(sec) if sec is not None else None, "drop": round(amount * 100, 1),
                      "slide": row["slide"] if row else None, "section": row["section"] if row else "",
                      "narration": row["narration"][:220] if row else ""})
    end = curve[-1][1]
    return {"retention_30s": round(at30 * 100) if at30 is not None else None, "end_retention": round(end * 100),
            "worst_drops": worst}


def build_report(yt, log=print):
    uploads = [u for u in youtube.load_uploads() if u.get("kind") == "video"]
    if not uploads:
        return []
    stats = video_stats(yt, [u["id"] for u in uploads])
    rows = []
    for u in uploads:
        st = stats.get(u["id"], {})
        tl = load_timeline(u.get("folder"))
        try:
            curve = retention(yt, u["id"])
        except Exception as e:
            log(f"  no retention data yet for {u['title'][:40]} ({e.__class__.__name__})")
            curve = []
        rows.append({"id": u["id"], "title": u["title"], "views": st.get("views", 0),
                     "avg_pct": round(st.get("avg_pct", 0), 1), "analysis": analyze(curve, tl)})
    return rows


def lessons_from(llm, rows, log=print):
    usable = [r for r in rows if r.get("analysis")]
    if not usable:
        return ""
    lines = []
    for r in usable:
        a = r["analysis"]
        lines.append(f"- \"{r['title']}\": {r['views']} views, average viewed {r['avg_pct']}%, "
                     f"still watching at 30s: {a['retention_30s']}%, at the end: {a['end_retention']}%")
        for w in a["worst_drops"]:
            lines.append(f"    viewers dropped {w['drop']}% around {w['at_seconds']}s (section '{w['section']}'), "
                         f"narration there: \"{w['narration']}\"")
    user = ("Here is audience-retention data from my educational stick-figure videos:\n" + "\n".join(lines) +
            "\n\nWrite 3-6 short, concrete lessons for writing the NEXT scripts (hooks, pacing, intros, what "
            "made people leave, what kept them). Each lesson one sentence, specific and actionable.\n"
            'Return JSON: {"lessons": ["..."]}')
    data = llm.chat_json("You are a YouTube retention analyst. Reply with JSON only.", user, log=log)
    ls = data.get("lessons", []) if isinstance(data, dict) else []
    return "\n".join(f"- {str(x).strip()}" for x in ls if str(x).strip())
