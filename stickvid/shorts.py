"""Vertical 1080x1920 Shorts cut from the finished slides: the strongest openings of sections,
under 60 seconds, with a title on top and big captions underneath."""
import os

from PIL import Image, ImageDraw

from .ffmpeg_util import ffmpeg_exe, run_quiet
from .fonts import get_font
from .slide import THEMES, fit_text

MAX_LEN = 58.0


def pick_ranges(slides, durs, count=3, max_len=MAX_LEN):
    """Pick slide ranges that start at section starts (natural hooks) and fit under max_len seconds."""
    starts = [0] + [i for i in range(1, len(slides)) if slides[i].get("section") != slides[i - 1].get("section")]
    cands = []
    for s in starts:
        t, e = 0.0, s
        while e < len(slides) and t + durs[e] <= max_len:
            t += durs[e]
            e += 1
        if e > s and t >= 15:
            cands.append((s, e, t))
    if len(cands) <= count:
        return cands
    # spread picks across the video (always keep the opening hook)
    picks = [cands[0]]
    step = (len(cands) - 1) / max(1, count - 1)
    for k in range(1, count):
        c = cands[min(len(cands) - 1, round(k * step))]
        if c not in picks:
            picks.append(c)
    return picks


def _ass_time(t):
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_ass(path, entries, font, theme):
    def col(hexc, alpha="00"):
        h = hexc.lstrip("#")
        return f"&H{alpha}{h[4:6]}{h[2:4]}{h[0:2]}".upper()
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},74,{col(theme['ink'])},{col(theme['ink'])},{col(theme['bg'])},&H00000000,1,0,0,0,100,100,0,0,1,7,0,8,70,70,1330,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Cap,,0,0,0,,{t.replace(chr(10), ' ')}"
             for a, b, t in entries]
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(lines) + "\n")


def make_background(path, title, theme, family, footer="Full video on the channel"):
    img = Image.new("RGB", (1080, 1920), theme["bg"])
    d = ImageDraw.Draw(img)
    f, lines, size = fit_text(d, title, family, 960, 3, 96, 52)
    lh = size * 1.15
    y0 = 330 - lh * len(lines) / 2
    for i, l in enumerate(lines):
        d.text((540, y0 + lh * i), l, font=f, fill=theme["ink"], anchor="mm")
    ff = get_font(34, family, True)
    tw = d.textlength(footer, font=ff)
    d.rounded_rectangle([540 - tw / 2 - 40, 1755, 540 + tw / 2 + 40, 1835], radius=40, fill=theme["accent"])
    d.text((540, 1795), footer, font=ff, fill=theme["bg"], anchor="mm")
    img.save(path)


def make_shorts(project, slides, segs, durs, sub_entries, settings, out_dir, encoder, log=print, count=3):
    theme = dict(THEMES.get(settings.get("theme", "Paper"), THEMES["Paper"]))
    if settings.get("accent"):
        theme["accent"] = settings["accent"]
    family = settings.get("font", "Hand (Segoe Print)")
    sdir = os.path.join(out_dir, "shorts")
    os.makedirs(sdir, exist_ok=True)
    starts = [0.0]
    for d in durs:
        starts.append(starts[-1] + d)
    made, notes = [], []
    for k, (a, b, length) in enumerate(pick_ranges(slides, durs, count), 1):
        title = slides[a].get("caption") or slides[a].get("section") or project.get("title", "")
        lst = os.path.join(sdir, f"list_{k}.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for p in segs[a:b]:
                f.write("file '" + os.path.abspath(p).replace("\\", "/").replace("'", "'\\''") + "'\n")
        joined = os.path.join(sdir, f"_joined_{k}.mp4")
        run_quiet([ffmpeg_exe(), "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
        t0, t1 = starts[a], starts[b]
        ents = [(max(0, s - t0), min(t1, e) - t0, t) for s, e, t in sub_entries if s < t1 and e > t0]
        write_ass(os.path.join(sdir, f"short_{k}.ass"), ents, "Segoe UI" if os.name == "nt" else "DejaVu Sans",
                  theme)
        make_background(os.path.join(sdir, f"bg_{k}.png"), title, theme, family)
        from .pipeline import title_slug
        name = f"Short-{k}-{title_slug(title, 50)}.mp4"
        venc = (["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23", "-b:v", "0"] if encoder == "nvenc"
                else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"])
        base = [ffmpeg_exe(), "-y", "-hide_banner", "-loop", "1", "-i", f"bg_{k}.png", "-i", os.path.basename(joined)]
        tail = ["-map", "[o]", "-map", "1:a", *venc, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                "-t", f"{length:.2f}", "-r", str(settings.get("fps", 30)), "-movflags", "+faststart", name]
        fc = "[1:v]scale=1080:-2[v];[0:v][v]overlay=0:(H-h)/2:shortest=1"
        try:
            run_quiet(base + ["-filter_complex", fc + f",subtitles=short_{k}.ass[o]"] + tail, cwd=sdir)
        except RuntimeError:
            log("  (captions skipped: this ffmpeg has no subtitle support)")
            run_quiet(base + ["-filter_complex", fc + "[o]"] + tail, cwd=sdir)
        for f in (joined, lst):
            try:
                os.remove(f)
            except OSError:
                pass
        made.append(os.path.join(sdir, name))
        notes.append(f"{name}: {title} #Shorts  ({length:.0f}s, from {slides[a].get('section', '')})")
        log(f"  Short {k}: {title[:50]} ({length:.0f}s)")
    with open(os.path.join(sdir, "shorts.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes) + "\n")
    return made
