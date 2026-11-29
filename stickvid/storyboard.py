"""Storyboard: every slide as a small picture on one sheet, numbered, with likely problems flagged.
Takes seconds (no voice, no video), so mistakes get fixed before a long render."""
import json

from PIL import Image, ImageDraw

from .fonts import get_font
from .slide import render_slide

WORDS_PER_SEC = 2.5


def notes(slides, i, combine=True):
    """Friendly notes (not problems) for slide i."""
    fact = slides[i].get("_fact")
    if isinstance(fact, dict) and fact.get("status") == "fixed":
        return ["✓ fact fixed: " + str(fact.get("problem", ""))[:70]]
    from .layout import _can_pair
    if combine and i + 1 < len(slides) and _can_pair(slides[i], slides[i + 1]):
        return ["⇄ question: shown together with the next slide"]
    if combine and i > 0 and _can_pair(slides[i - 1], slides[i]):
        return ["⇄ answer: joins the slide before"]
    return []


def problems(slides, i):
    """Short warnings for slide i."""
    sl = slides[i]
    out = []
    figs = [f for f in (sl.get("figures") or []) if isinstance(f, dict)]
    props = [p for p in (sl.get("props") or []) if isinstance(p, dict)]
    words = len((sl.get("narration") or "").split())
    if not words:
        out.append("no narration")
    elif words / WORDS_PER_SEC > 40:
        out.append(f"on screen ~{round(words / WORDS_PER_SEC)} s")
    if not figs and not props:
        out.append("empty picture")
    fact = sl.get("_fact")
    if isinstance(fact, dict) and fact.get("status") == "flagged":
        out.append("check fact: " + str(fact.get("problem", ""))[:60])
    if len(sl.get("caption") or "") > 60:
        out.append("long headline")
    if i > 0:
        prev = slides[i - 1]

        def look(s):
            return json.dumps([[f.get("pose") for f in (s.get("figures") or []) if isinstance(f, dict)],
                               [p.get("name") for p in (s.get("props") or []) if isinstance(p, dict)]])
        if look(prev) == look(sl) and (figs or props):
            out.append("same picture as before")
    for p in props:
        if (p.get("name") or "") == "photo" and not p.get("_path"):
            out.append("photo not downloaded yet")
            break
    return out


def make(project, style, out_path=None, cols=4, thumb_w=480, progress=None, cancel=None):
    """Returns (sheet image, [(slide index, (x0, y0, x1, y1)) …] for click-to-open, number of flagged slides)."""
    slides = project.get("slides") or []
    th = thumb_w * 9 // 16
    pad, info_h = 16, 58
    rows = max(1, (len(slides) + cols - 1) // cols)
    W = pad + cols * (thumb_w + pad)
    H = pad + rows * (th + info_h + pad)
    sheet = Image.new("RGB", (W, H), "#e9ebf1")
    d = ImageDraw.Draw(sheet)
    fnum = get_font(22, "", True)
    fsm = get_font(16, "", False)
    fwarn = get_font(15, "", True)
    boxes, flagged = [], 0
    st = dict(style or {}, preview=True)
    t = 0.0
    for i, sl in enumerate(slides):
        if cancel and cancel():
            break
        r, c = divmod(i, cols)
        x0, y0 = pad + c * (thumb_w + pad), pad + r * (th + info_h + pad)
        shown = sl
        if st.get("auto_visuals", True):
            from .layout import prepare
            shown = prepare([sl], {"auto_visuals": True, "combine_qa": False})[0]
        try:
            img = render_slide(shown, st).convert("RGB").resize((thumb_w, th), Image.LANCZOS)
        except Exception as e:  # one broken slide shouldn't stop the storyboard
            img = Image.new("RGB", (thumb_w, th), "#fde2e2")
            ImageDraw.Draw(img).text((12, 12), f"Can't draw: {str(e)[:60]}", font=fsm, fill="#9b1c1c")
        sheet.paste(img, (x0, y0))
        warn = problems(slides, i)
        flagged += bool(warn)
        d.rectangle([x0, y0 + th, x0 + thumb_w, y0 + th + info_h], fill="#ffffff")
        if warn:
            d.rectangle([x0 - 3, y0 - 3, x0 + thumb_w + 3, y0 + th + info_h + 3], outline="#e85d04", width=3)
        d.rounded_rectangle([x0 + 8, y0 + th - 40, x0 + 64, y0 + th - 8], radius=12, fill="#1e2235")
        d.text((x0 + 36, y0 + th - 24), str(i + 1), font=fnum, fill="#ffffff", anchor="mm")
        secs = len((sl.get("narration") or "").split()) / WORDS_PER_SEC
        stamp = f"{int(t // 60)}:{int(t % 60):02d}"
        t += secs
        line1 = f"{stamp}  ·  {(sl.get('section') or '')[:40]}"
        d.text((x0 + 10, y0 + th + 16), line1, font=fsm, fill="#6b7285", anchor="lm")
        note = notes(slides, i, st.get("combine_qa", True)) if not warn else []
        if warn:
            d.text((x0 + 10, y0 + th + 40), "⚠ " + " · ".join(warn), font=fwarn, fill="#c2410c", anchor="lm")
        elif note:
            d.text((x0 + 10, y0 + th + 40), note[0], font=fwarn, fill="#4361ee", anchor="lm")
        else:
            nar = (sl.get("narration") or "").replace("\n", " ")
            while d.textlength(nar, font=fsm) > thumb_w - 20 and len(nar) > 8:
                nar = nar[: int(len(nar) * 0.9)].rstrip() + "…"
            d.text((x0 + 10, y0 + th + 40), nar, font=fsm, fill="#1f2430", anchor="lm")
        boxes.append((i, (x0, y0, x0 + thumb_w, y0 + th + info_h)))
        if progress:
            progress((i + 1) / max(1, len(slides)))
    if out_path:
        sheet.save(out_path)
    return sheet, boxes, flagged
