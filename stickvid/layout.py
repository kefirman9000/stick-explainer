"""Smarter slides before they're drawn (the project itself is never changed, so every option can be switched off).

combine_qa      "Why does ice float?" + "Because …" become one slide: the question shows first, and when the
                answer starts the headline changes and the answer's graphic builds in beside the question.
auto_visuals    a plain slide whose narration says "68%" or "1 in 4" or "$25 billion" gets a matching graphic.
(balanced layout lives in slide.py: figure on the left, graphic toward the middle, big panels full width.)
"""
import copy
import re

BIG = ("board", "whiteboard", "list", "chart", "photo", "steps", "cycle", "venn", "pictogram", "gauge", "quote",
       "compare", "pros_cons", "pyramid", "definition")


def _words(s):
    return len((s or "").split())


def is_question(sl):
    """The narrator ends by asking something (a question headline alone isn't enough: "How big?" over a
    narration that already gives the answer is a statement)."""
    nar = (sl.get("narration") or "").strip()
    return bool(re.search(r"\?[\"”’)]?\s*$", nar))


def _can_pair(a, b):
    if not b or a.get("_endscreen") or b.get("_endscreen") or a.get("_part") or b.get("_combined"):
        return False
    if (a.get("section") or "") != (b.get("section") or ""):
        return False
    if (a.get("speaker") or "") != (b.get("speaker") or ""):  # one slide = one voice
        return False
    if a.get("visual") == "comfy" or b.get("visual") == "comfy" or a.get("clip") or b.get("clip"):
        return False
    if not is_question(a) or is_question(b):
        return False
    if _words(a.get("narration")) > 45 or _words(b.get("narration")) > 85:
        return False
    pa = [p for p in a.get("props") or [] if isinstance(p, dict)]
    pb = [p for p in b.get("props") or [] if isinstance(p, dict)]
    big_a = sum((p.get("name") or "").lower() in BIG for p in pa)
    big_b = sum((p.get("name") or "").lower() in BIG for p in pb)
    return len(pa) + len(pb) <= 3 and big_a + big_b <= 1


def merge(a, b):
    m = copy.deepcopy(a)
    nar_a = (a.get("narration") or "").strip()
    m["narration"] = (nar_a + " " + (b.get("narration") or "").strip()).strip()
    m["_part2_at"] = len(nar_a) + 1  # where the answer starts (characters into the narration)
    if b.get("caption"):
        m["caption2"] = b["caption"]
    props_a = [dict(p) for p in a.get("props") or [] if isinstance(p, dict)]
    props_b = [dict(p, _part=2) for p in b.get("props") or [] if isinstance(p, dict)]
    figs = [dict(f) for f in a.get("figures") or [] if isinstance(f, dict)] or \
           [dict(f) for f in b.get("figures") or [] if isinstance(f, dict)]
    figs = figs[:2]
    for f in figs:  # the figure points at the answer once it arrives
        f.pop("position", None)
    if not props_b and b.get("figures"):
        # the answer was told by a figure with a bubble or a held/above prop: keep that as the answer
        fb = b["figures"][0]
        for k in ("say", "think"):
            if fb.get(k):
                props_b.append({"name": "sign", "label": fb[k], "_part": 2})
                break
        for k in ("holding", "above"):
            if fb.get(k) and not props_b:
                props_b.append({"name": fb[k], "_part": 2})
    m["props"] = props_a + props_b
    m["figures"] = figs
    m["_combined"] = True
    if b.get("image_prompt"):
        m["image_prompt"] = b["image_prompt"]
    return m


def combine_qa(slides):
    out, i = [], 0
    while i < len(slides):
        a = slides[i]
        b = slides[i + 1] if i + 1 < len(slides) else None
        if _can_pair(a, b):
            out.append(merge(a, b))
            i += 2
        else:
            out.append(a)
            i += 1
    return out


PCT = re.compile(r"\b(\d{1,3}(?:\.\d)?)\s?(?:%|percent)\s+(?:of\s+)?([a-z][a-z' -]{3,60})", re.I)
ONE_IN = re.compile(r"\b((?:one|two|three|four|five|\d{1,2})\s+(?:in|out of)\s+(?:two|three|four|five|six|seven|"
                    r"eight|nine|ten|\d{1,3}))\s+([a-z][a-z' -]{3,60})", re.I)
MONEY = re.compile(r"([$£€]\s?\d[\d,.]*\s*(?:thousand|million|billion|trillion)?)", re.I)
NUM_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
             "eight": "8", "nine": "9", "ten": "10"}


def _short_label(text, n=6):
    words = re.split(r"\s+", text.strip())
    stop = {"and", "but", "which", "who", "because", "so", "while", "although", "that"}
    out = []
    for w in words:
        if w.lower().strip(",.;:") in stop and out:
            break
        out.append(w.strip(",.;:"))
        if len(out) >= n or re.search(r"[,.;:!?]$", w):
            break
    return " ".join(out)


def auto_visual(sl):
    """A graphic for a slide that has none, from a number its narration says."""
    if sl.get("props") or sl.get("_endscreen") or _words(sl.get("narration")) > 70:
        return None
    nar = sl.get("narration") or ""
    m = ONE_IN.search(nar)
    if m:
        v = " ".join(NUM_WORDS.get(w.lower(), w) for w in m.group(1).split())
        return {"name": "pictogram", "value": v, "label": _short_label(m.group(2))}
    m = PCT.search(nar)
    if m and 0 < float(m.group(1)) <= 100:
        return {"name": "pictogram" if float(m.group(1)) >= 5 else "gauge", "value": m.group(1) + "%",
                "label": _short_label(m.group(2))}
    m = MONEY.search(nar)
    if m:
        return {"name": "chart", "type": "stat", "title": "", "unit": "",
                "data": [{"label": (sl.get("caption") or "")[:40], "value": m.group(1).replace(" ", ""),
                          "display": None}], "_auto": True}
    return None


STOP = set("""a an the and or but so of to in on at for with from by as is are was were be been it its this that these
those what why how when where who which your you we our they their his her them us my me i not no yes more most very
than then just only also into over under about after before up down out off again new old big small first last one two
three part how much many does did do can could would should will""".split())


def icon_for(sl):
    """An icon for a plain slide, from a clear word in its headline (or, failing that, its narration)."""
    from .icons import find_strict
    for text in (sl.get("caption") or "", (sl.get("narration") or "")[:160]):
        words = [w.strip(".,;:!?\"'()“”’").lower() for w in text.split()]
        words = [w for w in words if len(w) > 2 and w not in STOP]
        for w in sorted(words, key=len, reverse=True):
            ic = find_strict(w)
            if ic:
                return {"name": "icon:" + ic, "label": w.capitalize(), "_auto": True}
    return None


def prepare(slides, settings):
    out = [copy.deepcopy(s) for s in slides]
    if settings.get("no_filler", True) and not settings.get("_own_script"):
        from .filler import strip_filler
        kept = []
        for sl in out:
            if sl.get("_endscreen"):
                kept.append(sl)
                continue
            clean = strip_filler(sl.get("narration") or "")
            if clean:  # a slide that was nothing but filler ("Stay tuned!") is dropped
                sl["narration"] = clean
                kept.append(sl)
        out = kept or out
    if settings.get("auto_visuals", True):
        from .charts import clean_data
        for sl in out:
            v = auto_visual(sl)
            if not v:
                continue
            if v["name"] == "chart":  # money: keep the "$" with the number
                d = clean_data(v["data"])
                if not d:
                    continue
                cur = v["data"][0]["value"][:1]
                v["data"] = d
                v["unit"] = cur if cur in "$£€" else ""
            sl["props"] = [v]
            for f in sl.get("figures") or []:
                f.pop("position", None)
        if settings.get("icons", True):
            for sl in out:  # a slide with just a stick figure gets a picture of what it's about
                if not sl.get("props") and not sl.get("_endscreen") and sl.get("figures"):
                    ic = icon_for(sl)
                    if ic:
                        sl["props"] = [ic]
                        for f in sl["figures"]:
                            if not (f.get("holding") or f.get("above")):
                                f.pop("position", None)
    if settings.get("combine_qa", True) and settings.get("animate", True):
        out = combine_qa(out)
    return out
