"""Keeps charts honest: every number a chart, pictogram or gauge shows must be said in the narration
(of that slide or the one before/after it), in digits ("8.1 billion", "70%") or in words ("eight billion").
Numbers the narration never mentions were probably invented by the AI writer, so they're removed."""
import re

from .charts import clean_data, parse_value
from .diagrams import ratio

SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALE = {"hundred": 100, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
FRACTIONS = {"half": 0.5, "a third": 1 / 3, "a quarter": 0.25, "one third": 1 / 3, "two thirds": 2 / 3,
             "three quarters": 0.75, "a dozen": 12, "dozen": 12, "a fifth": 0.2, "a tenth": 0.1}
NUM_WORD = "|".join(list(SMALL) + list(TENS) + list(SCALE) + ["and", "a"])
WORD_RUN = re.compile(r"\b(?:(?:" + NUM_WORD + r")[\s-]+)*(?:" + "|".join(list(SMALL) + list(TENS) + list(SCALE))
                      + r")\b", re.I)
MULT = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9,
        "trillion": 1e12, "tn": 1e12}


def _words_value(run):
    total, cur, seen = 0.0, 0.0, False
    for w in re.split(r"[\s-]+", run.lower()):
        if w in ("and", "a", ""):
            if w == "a":
                cur = cur or 1
            continue
        seen = True
        if w in SMALL:
            cur += SMALL[w]
        elif w in TENS:
            cur += TENS[w]
        elif w == "hundred":
            cur = (cur or 1) * 100
        elif w in SCALE:
            total += (cur or 1) * SCALE[w]
            cur = 0
    return total + cur if seen else None


def numbers_in(text):
    """Every number the text says, plus the useful variants (8.1 billion -> 8.1 and 8.1e9; 1 in 4 -> 0.25, 25)."""
    t = (text or "").lower().replace(",", "")
    out = set()
    for m in re.finditer(r"(\d+(?:\.\d+)?)(?:\s*(?:-|–|to)\s*(\d+(?:\.\d+)?))?\s*(thousand|million|billion|trillion|"
                         r"bn|tn|k|m|b)?\b", t):
        for g in (m.group(1), m.group(2)):
            if g:
                v = float(g)
                out.add(v)
                if m.group(3):
                    out.add(v * MULT[m.group(3)])
        if m.group(2):
            out.add((float(m.group(1)) + float(m.group(2))) / 2 * MULT.get(m.group(3) or "", 1))
    for m in WORD_RUN.finditer(t):
        v = _words_value(m.group(0))
        if v is not None:
            out.add(v)
            for sc, mul in SCALE.items():  # "eight billion" also counts as 8 (unit in the chart)
                if m.group(0).lower().rstrip().endswith(sc) and mul >= 1e3:
                    out.add(v / mul)
    for k, v in FRACTIONS.items():
        if re.search(r"\b" + k + r"\b", t):
            out.add(v)
            out.add(v * 100)
    for m in re.finditer(r"(\S+)\s+(?:in|out of)\s+(\S+)", t):
        a, b = parse_value(m.group(1))[0], parse_value(m.group(2))[0]
        if a is None:
            a = _words_value(m.group(1))
        if b is None:
            b = _words_value(m.group(2))
        if a is not None and b:
            out.add(a / b)
            out.add(a / b * 100)
    for v in list(out):
        if 0 < v <= 100:
            out.add(v / 100)
    return out


def said(v, nums):
    if v is None:
        return False
    for n in nums:  # sign-free: "753 BC" is -753 on a timeline, "fell 12%" is -12 on a chart
        if abs(abs(n) - abs(v)) <= max(abs(v) * 0.03, 1e-9):
            return True
    return False


def check_slides(slides, log=print):
    """Removes or trims number visuals whose numbers the narration doesn't say. Returns how many were changed."""
    changed = 0
    for i, sl in enumerate(slides):
        ctx = " ".join((slides[j].get("narration") or "") for j in (i - 1, i, i + 1) if 0 <= j < len(slides))
        ctx += " " + (sl.get("caption") or "")
        nums = numbers_in(ctx)
        keep = []
        for p in sl.get("props") or []:
            name = (p.get("name") or "").lower()
            if name == "chart":
                data = clean_data(p.get("data"))
                ok = [d for d in data if said(d["value"], nums)]
                need = 1 if len(data) == 1 else 2
                if len(ok) >= need and len(ok) >= len(data) / 2:
                    if len(ok) < len(data):
                        log(f"  slide {i + 1}: chart keeps {len(ok)} of {len(data)} values (the rest aren't said)")
                        p = dict(p, data=ok)
                        changed += 1
                    keep.append(p)
                else:
                    log(f"  slide {i + 1}: removed a chart whose numbers aren't in the narration")
                    changed += 1
                continue
            if name in ("pictogram", "gauge"):
                r = ratio(p.get("value"))
                parts = [parse_value(x)[0] for x in re.findall(r"\d+(?:\.\d+)?", str(p.get("value") or ""))]
                if r is not None and (said(r, nums) or said(r * 100, nums) or (parts and all(said(x, nums) for x in parts))):
                    keep.append(p)
                else:
                    log(f"  slide {i + 1}: removed a {name} whose number isn't in the narration")
                    changed += 1
                continue
            keep.append(p)
        sl["props"] = keep
        if not sl["props"] and not sl.get("figures"):
            sl["figures"] = [{"pose": "explain", "expression": "happy"}]
    return changed
