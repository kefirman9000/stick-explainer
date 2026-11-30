"""Project -> finished MP4 (+ subtitles, chapters, YouTube description).

Every step is cached by content hash, so re-rendering after editing one slide only redoes that slide.
"""
import hashlib
import json
import os
import re
import shutil
import time

from .ffmpeg_util import ffmpeg_exe, run_quiet, nvenc_available
from .slide import render_slide, scene_hash, THEMES
from .tts import make_tts, wav_duration, style as voice_style
from . import animate, sfx

DEFAULTS = {
    "width": 1920, "height": 1080, "fps": 30, "theme": "Paper", "font": "Hand (Segoe Print)", "accent": "",
    "show_captions": True, "show_section": True, "ground_line": True, "wobble": 1.0,
    "image_mode": "code",  # code | comfy | mixed (comfy only for slides marked "visual": "comfy")
    "voice": "kokoro:af_heart", "voice2": "kokoro:am_michael", "voice3": "kokoro:bf_emma",
    "voice_style": "natural", "tts_speed": 1.0, "device": "auto",
    "cloud": {}, "openai_style": "", "clone_sample": "", "normalize_audio": True,
    "smart_reading": True,       # narrator-style numbers/dates/abbreviations + punctuation pauses (Shelf Reader rules)
    "verify_numbers": True,      # drop chart numbers the narration never says
    "animate_charts": True,      # bars grow, lines draw, diagrams build in
    "section_colors": True, "backdrop": True, "texture": True,   # livelier slides
    "balanced": True, "combine_qa": True, "auto_visuals": True,  # smarter layout
    "camera_moves": False, "icons": True,                        # slow push in toward graphics (off); Lucide icons
    "reveal_timing": "early",    # early | spoken | all — when graphics appear on a slide
    "desc_ai": True, "desc_hashtags": 3, "desc_learn": True, "desc_chapters": True, "desc_credits": True,
    "desc_footer": "", "desc_cta": "",
    "queue_autostart": True, "suggest_related": True,
    "wiki_images": True,          # pictures from the topic's Wikipedia article (free for monetized videos only)
    "wiki_images_every": 2,       # at most one slide in N gets one
    "photo_allow_sa": False,      # also allow CC BY-SA pictures (off: public domain, CC0, CC BY only)
    "voice_polish": "clean",      # off / clean / warm / crisp / radio (voicefx.py)
    "smart_pacing": True,         # slower on key facts and answers, quicker transitions, a beat before reveals
    "pron_check": False,          # listen back with speech-to-text and flag misread words (needs faster-whisper)
    "pron_model": "small",        # Whisper size: base / small / medium
    "review_pictures": True,      # show every real picture before rendering: keep / swap / pick another / remove
    "factcheck_mode": "fix",      # fact check: "fix" the lines it finds, or only "flag" them
    "photo_people": True,         # pictures of people allowed (informational use; never children, never thumbnails)
    "src_nasa": True,             # when Commons has nothing: NASA Image Library (public domain; no logos)
    "src_openverse": True,        # Openverse: CC0 / public domain / CC BY with commercial use (no logos)
    "src_smithsonian": True,      # Smithsonian Open Access, CC0 only (needs the free api.data.gov key below)
    "src_met": True,              # The Met Open Access: public-domain artworks (CC0)
    "si_api_key": "",             # free key from https://api.data.gov/signup/
    "photo_captions": True,
    "photo_style": "mixed",       # mixed | framed | polaroid | full — how photos are shown
    "picture_amount": "some",     # some | lots — lots: plain slides also get a matching real photo       # a short caption under each photo saying what it shows
    "credits_on_screen": True,    # each picture's credit in the corner of the photo itself
    "open_question": False, "no_filler": True,   # start with a question; drop "stay tuned" lines
    "emphasis": True, "analogies": True, "recap": True, "kinetic": True,
    "pause_after": 0.45, "fade": 0.25, "slow_zoom": False, "encoder": "auto",
    "music_path": "", "music_volume": 0.10, "burn_subtitles": False,
    "studiolab_path": "",         # Studio Lab folder ('' = look in the usual places); music_path "studiolab:<style>"
    "studiolab_credit": True,     # "Music: original … made with Studio Lab" line in the description
    "comfy_url": "http://127.0.0.1:8188", "comfy_workflow": "",
    "animate": True,             # blink, lip movement, gestures
    "sfx": "subtle",             # off | subtle | more
    "make_thumbnail": True, "make_shorts": True, "shorts_count": 3,
    "wan_mode": "off",           # off | ticked | sections  (ComfyUI image-to-video clips)
    "wan_workflow": "", "wan_max": 6,
    "free_vram": True,           # unload Ollama's model before voices/ComfyUI run
    "real_pictures": True,       # fetch Wikimedia Commons pictures for "photo" props
    "duck_music": True,          # music gets quieter while someone talks
    "workers": 0,                # CPU cores for drawing frames (0 = automatic)
    "pronunciations": {},        # word -> how to say it
    "channel_name": "", "logo_path": "", "intro": False, "intro_tagline": "", "intro_seconds": 3.0,
    "outro": False, "outro_title": "Thanks for watching!", "outro_bubble": "Subscribe for more!",
    "outro_line": "Thanks for watching! If you learned something new, subscribe for more videos like this.",
    "outro_seconds": 12, "watermark": False,
    "host_looks": None, "use_host_looks": True, "show_host_names": False,
    "ollama_url": "http://localhost:11434",
}


class Cancelled(Exception):
    pass


def slugify(t):
    t = re.sub(r"[^\w\s-]", "", t or "video").strip().lower()
    return re.sub(r"[\s_-]+", "-", t)[:60] or "video"


def title_slug(t, limit=80):
    """'How compound interest quietly makes people rich' -> 'How-Compound-Interest-Quietly-Makes-People-Rich'.
    Words that already have capitals inside (NASA, iPhone, McDonald's) keep them."""
    words = re.sub(r"[^\w\s'-]", " ", t or "").replace("'", "").replace("_", " ").replace("-", " ").split()
    out = []
    for w in words:
        out.append(w if any(c.isupper() for c in w[1:]) or w[:1].isupper() and len(w) > 1 and w.isupper()
                   else w[:1].upper() + w[1:].lower())
    name = ""
    for w in out:
        if len(name) + len(w) + 1 > limit:
            break
        name = f"{name}-{w}" if name else w
    return name or "Video"


def _h(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:12]


def fmt_ts(sec, srt=False):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    if srt:
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def subtitle_chunks(text, max_words=9):
    words = text.split()
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or (len(cur) >= 4 and re.search(r"[.!?,;:]$", w)):
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        if chunks and len(cur) <= 2:
            chunks[-1] += " " + " ".join(cur)
        else:
            chunks.append(" ".join(cur))
    return chunks


def style_from(settings, project=None):
    st = {k: settings[k] for k in ("width", "height", "theme", "font", "accent", "show_captions",
                                   "show_section", "ground_line", "wobble")}
    for k in ("host_looks", "use_host_looks", "show_host_names", "watermark", "channel_name", "logo_path",
              "section_colors", "backdrop", "texture", "balanced", "combine_qa",
              "auto_visuals", "icons", "kinetic", "credits_on_screen",
              "photo_style"):
        if k in settings:
            st[k] = settings[k]
    if project is not None:
        st["speakers"] = project.get("speakers") or []
    return st


def render_slide_image(slide, settings, path, comfy=None, cancel=None):
    style = style_from(settings)
    use_comfy = settings["image_mode"] == "comfy" or (
        settings["image_mode"] == "mixed" and slide.get("visual") == "comfy")
    bg = None
    if use_comfy and comfy is not None:
        from .comfy import scene_to_prompt
        bg = comfy.generate(scene_to_prompt(slide), seed=int(_h(slide.get("narration"))[:7], 16), cancel=cancel)
    render_slide(slide, style, out_path=path, background=bg)
    return path, bg is not None


def venc_args(encoder, still=False):
    if encoder == "nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", *(["-tune", "stillimage"] if still else []), "-crf", "21"]


CAM_SECS = 1.4    # camera push-in length
CAM_ZOOM = 0.08   # how far it pushes in


def camera_filter(W, H, dur, cam=None, slow=False):
    """Smooth zoom done by ffmpeg on every output frame (30 fps), at double resolution so it moves in
    quarter-pixel steps instead of jumping whole pixels. cam = (start seconds, focus 0..1 across the slide):
    eases in toward the graphic and holds, top edge fixed so the headline stays. slow = gentle push over the
    whole slide."""
    Wd, Hd = W * 2, H * 2
    z = "1"
    if slow:
        z = f"(1+0.05*t/{max(0.5, dur):.3f})"
    if cam:
        t0, fx = cam
        p = f"clip((t-{t0:.3f})/{CAM_SECS},0,1)"
        z = f"{z}*(1+{CAM_ZOOM}*(1-pow(1-{p},3)))"
        lean = 0.5 + (fx - 0.5) * 0.7
        x = f"clip(iw*{lean:.4f}-{Wd / 2:.0f},0,iw-{Wd})"
        y = "0"
    else:
        x, y = f"(iw-{Wd})/2", f"(ih-{Hd})/2"
    return (f"scale=w='trunc({Wd}*{z}/2)*2':h='trunc({Hd}*{z}/2)*2':eval=frame:flags=bicubic,"
            f"crop={Wd}:{Hd}:x='{x}':y='{y}',scale={W}:{H}:flags=lanczos")


def _photos(slides):
    for i, sl in enumerate(slides):
        for k, p in enumerate(sl.get("props") or []):
            if isinstance(p, dict) and p.get("name") == "photo" and p.get("_path"):
                yield i, k, p


def picture_credits(slides):
    """One line per real picture: what it was for, its credit (author, license, source) and its page."""
    out = []
    for _, _, p in _photos(slides):
        line = f"{p.get('query', '')}: {p.get('_credit', '')} {p.get('_page', '')}".strip()
        if line not in out:
            out.append(line)
    return out


def review_items(slides, topic=""):
    """The real pictures, for the review window."""
    from .commons import short_credit
    from .imagesources import source_of
    items = []
    for i, k, p in _photos(slides):
        sl = slides[i]
        items.append({"slide": i, "prop": k, "headline": sl.get("caption", ""), "narration": sl.get("narration", ""),
                      "path": p["_path"], "credit": p.get("_credit", ""), "short": short_credit(p.get("_credit", "")),
                      "source": source_of(p.get("_credit", "")) or "Wikimedia Commons", "page": p.get("_page", ""),
                      "caption": p.get("_caption", ""), "query": p.get("_search") or p.get("query", ""),
                      "tried": [p.get("_page", "")], "action": "keep", "topic": topic})
    return items


def swap_picture(item, s, out_dir):
    """The next free picture for the same search, skipping the ones already tried. Returns a new item or None."""
    from . import commons
    q = item.get("query") or ""
    if not q or re.match(r"(?i)^file:", q):
        return None
    path, credit, page = commons.fetch_photo(q, os.path.join(out_dir, "photos"), lambda m: None,
                                             skip=[x for x in item.get("tried") or [] if x], topic=item.get("topic", ""))
    if not path:
        return None
    from .imagesources import source_of
    return dict(item, path=path, credit=credit, page=page, short=commons.short_credit(credit),
                source=source_of(credit) or "Wikimedia Commons",
                caption=commons.LAST_CAPTION.get(q, "") if s.get("photo_captions", True) else "",
                tried=(item.get("tried") or []) + [page], action="keep")


def picture_choices(query, s, out_dir, item=None, cancel=None):
    """Up to 8 free pictures for a search (for the review window's 'More pictures'). Each comes back as a review
    item for the same slide, ready to use."""
    from . import commons
    topic = (item or {}).get("topic", "")
    found = commons.choices(query, os.path.join(out_dir, "photos", "choices"), topic, n=8, log=lambda m: None,
                            cancel=cancel)
    out = []
    for c in found:
        it = dict(item or {}, path=c["path"], credit=c["credit"], page=c["page"], short=c["short"],
                  source=c["source"], caption=c["caption"] if s.get("photo_captions", True) else "",
                  query=query, action="keep", relevance=c["relevance"])
        it["tried"] = list((item or {}).get("tried") or []) + [c["page"]]
        out.append(it)
    return out


def apply_review(slides, items, s):
    """Put the reviewed pictures back: kept/swapped ones replace the photo, removed ones are taken out."""
    drop = {}
    for it in items:
        sl = slides[it["slide"]]
        props = sl.get("props") or []
        k = it["prop"]
        if k < 0:  # a picture you added to a slide that had none
            if it.get("action") != "remove" and it.get("path"):
                sl["props"] = props + [{"name": "photo", "query": it.get("query", ""), "_path": it["path"],
                                        "_credit": it["credit"], "_page": it.get("page", ""), "_auto": True,
                                        "_caption": it.get("caption", "") if s.get("photo_captions", True) else ""}]
            continue
        if k >= len(props):
            continue
        if it.get("action") == "remove":
            drop.setdefault(it["slide"], set()).add(k)
            continue
        p = props[k]
        if it.get("path") and it["path"] != p.get("_path"):
            p.update(_path=it["path"], _credit=it["credit"], _page=it.get("page", ""),
                     _caption=it.get("caption", "") if s.get("photo_captions", True) else "")
    for i, ks in drop.items():
        slides[i]["props"] = [p for k, p in enumerate(slides[i].get("props") or []) if k not in ks]


def studiolab_music(project, s, total, out_dir, log=print, check=None):
    """Original background music from Studio Lab, long enough for the whole video. Falls back to the built-in
    music if Studio Lab isn't found or fails, so the video is still made."""
    from . import studiolab
    preset = str(s.get("music_path")).split(":", 1)[1] or studiolab.AUTO
    folder = studiolab.find(s.get("studiolab_path", ""))
    project.pop("music_credit", None)
    try:
        if not folder:
            raise RuntimeError("Studio Lab wasn't found — choose its folder in the Render tab")
        path, line = studiolab.music_for_video(folder, preset, total, out_dir, project.get("title", ""), log,
                                               (lambda: check() or False) if check else None)
        if s.get("studiolab_credit", True):
            project["music_credit"] = line
        return path
    except Cancelled:
        raise
    except Exception as e:
        log(f"Studio Lab music skipped ({str(e).splitlines()[0][:160]}) — using the built-in music instead")
        path = os.path.join(out_dir, "music_calm.wav")
        if not os.path.isfile(path) or wav_duration(path) < total:
            sfx.make_music(next(iter(sfx.MUSIC_TRACKS)), total + 2, path)
        return path


def pronunciation_pass(slides, wavs, s, out_dir, log=print, check=None):
    """Optional: listen back to every slide's voice and list words that came out wrong
    (pronunciation_check.txt). Never stops the video: problems are only reported."""
    if not s.get("pron_check"):
        return []
    from . import pronounce
    from .tts import voice_lang
    if not pronounce.available():
        log("Pronunciation check skipped: the checker isn't installed yet (Voice tab → Install).")
        return []
    if str(s.get("voice", "")).startswith("silent"):
        return []
    log("Listening back for misread words…")
    try:
        lang = voice_lang(s.get("voice", ""), s)
        issues = pronounce.check(slides, wavs, lang, s.get("pron_model", "small"), s.get("device", "auto"), log,
                                 cancel=(lambda: check() or False) if check else None)
    except Cancelled:
        raise
    except Exception as e:
        log(f"Pronunciation check skipped: {e}")
        return []
    with open(os.path.join(out_dir, "pronunciation_check.txt"), "w", encoding="utf-8") as f:
        f.write(pronounce.report(issues))
    log(f"Pronunciation check: {len(issues)} word(s) to listen to" if issues else
        "Pronunciation check: every word sounded like the script")
    return issues


def picture_license_text(credits, s):
    """picture_licenses.txt: every picture with its source, license, author and page."""
    lic = "public domain, CC0, CC BY or CC BY-SA" if s.get("photo_allow_sa") else "public domain, CC0 or CC BY"
    head = ("Pictures in this video. Every one is free for any use including monetized videos (" + lic + ");\n"
            "the credit lines are also in the YouTube description. Each line: what it was for, then the author,\n"
            "license and source ('via ...'), then the page to check it on.\n\n"
            "Sources and what was checked:\n"
            "- Wikimedia Commons: license read from each file; files flagged for trademarks or insignia are never\n"
            "  used" + ("." if s.get("photo_people", True) else ", nor files flagged for personality rights.") + "\n"
            "- NASA Image Library: NASA pictures are generally not copyrighted; NASA logos/insignia and anything\n"
            "  crediting someone else or mentioning copyright are skipped.\n"
            "- Openverse: only CC0 / public domain / CC BY" + (" / CC BY-SA" if s.get("photo_allow_sa") else "")
            + " marked for commercial use; pictures tagged with\n"
            "  logos are skipped. Openverse gathers licenses from other sites, so check the page for important uses.\n"
            "- Smithsonian Open Access: only media marked CC0.\n"
            "- The Met Open Access: only objects marked public domain (CC0).\n"
            "- Pictures of children are never used.\n"
            + ("People: pictures of identifiable people are used only to inform (who they are, what they did).\n"
               "Their publicity / personality rights limit using them to sell or endorse something, so don't put\n"
               "these pictures in thumbnails, ads or sponsor segments, and don't suggest the person backs you.\n"
               if s.get("photo_people", True) else "Pictures of people were turned off.\n")
            + "CC0 and public domain cover copyright only; trademarks and some buildings can carry other rights,\n"
            "which is why those are avoided.\n\n")
    return head + ("\n".join(credits) if credits else "(no real pictures)") + "\n"


def add_more_pictures(project, slides, s, out_dir, credits, log=print, check=None):
    """'Lots of pictures': plain slides get a real photo found with their headline and the video's topic —
    free for monetized videos like every picture, never on two slides in a row."""
    from . import commons
    topic = project.get("topic") or project.get("title", "")

    def has_photo(i):
        return 0 <= i < len(slides) and any(p.get("name") == "photo" and p.get("_path")
                                            for p in slides[i].get("props") or [])
    n = 0
    for i, sl in enumerate(slides):
        if commons.slide_busy(sl) or has_photo(i - 1) or has_photo(i + 1):
            continue
        q = commons.search_query(sl, topic)
        if not q:
            continue
        if check:
            check()
        path, credit, page = commons.fetch_photo(q, os.path.join(out_dir, "photos"), lambda m: None, topic=topic)
        if not path:
            continue
        sl["props"] = [{"name": "photo", "query": q, "_path": path, "_credit": credit, "_auto": True, "_page": page,
                        "_caption": commons.LAST_CAPTION.get(q, "") if s.get("photo_captions", True) else ""}]
        for f in sl.get("figures") or []:
            f.pop("position", None)
        credits.append(f"{q}: {credit} {page}".strip())
        n += 1
    if n:
        log(f"Added {n} more picture(s) to plain slides")
    return n


def add_article_pictures(project, slides, s, out_dir, credits, log=print):
    """Pictures from the Wikipedia article about the video (the source link, or the article found for the
    topic), each on the slide that talks about it. Only Commons files that are free for monetized videos."""
    from . import commons
    src = (project.get("source") or {}).get("url") or ""
    lang = {"English": "en", "Spanish": "es", "French": "fr", "Italian": "it", "Portuguese": "pt", "German": "de",
            "Dutch": "nl", "Polish": "pl", "Russian": "ru", "Czech": "cs", "Swedish": "sv", "Turkish": "tr",
            "Chinese": "zh", "Hindi": "hi", "Danish": "da", "Norwegian": "no"}.get(project.get("language") or "", "en")
    title, lang = commons.find_article(src or project.get("topic") or project.get("title", ""), lang)
    if not title:
        return 0
    try:
        imgs = commons.article_images(title, lang)
    except Exception as e:
        log(f"  couldn't read the pictures of '{title}' on Wikipedia ({e.__class__.__name__})")
        return 0
    if not imgs:
        log(f"  '{title}' on Wikipedia has no pictures that are free for monetized videos and fit the screen")
        return 0
    n = 0
    for i, img in commons.assign(slides, imgs, max_share=int(s.get("wiki_images_every", 3))):
        path = commons.download(img, os.path.join(out_dir, "photos"))
        if not path:
            continue
        keep = [p for p in slides[i].get("props") or [] if p.get("_part") == 2]
        slides[i]["props"] = [{"name": "photo", "query": img["file"], "_path": path, "_credit": img["credit"],
                               "_page": img["page"], "_search": commons.search_query(slides[i], project.get("topic")
                                                                                     or project.get("title", "")),
                               "_caption": img.get("caption", "") if s.get("photo_captions", True) else "",
                               "_auto": True}] + keep
        credits.append(f"{img['file']}: {img['credit']} {img['page']}".strip())
        n += 1
    if n:
        log(f"Added {n} picture(s) from the Wikipedia article '{title}'")
    return n


def encode_segment(img, wav, out, dur, settings, encoder, concat=None, clip=None, cam=None):
    """One slide -> one clip. Video comes from a still image, an animation list (concat), or a video clip.
    cam: (seconds, focus x 0..1) for a smooth camera push toward the main graphic."""
    fps = settings["fps"]
    bg = THEMES.get(settings["theme"], THEMES["Paper"])["bg"].lstrip("#")
    fade = float(settings.get("fade", 0))
    W, H = settings["width"], settings["height"]
    zoom = settings.get("slow_zoom")
    move = bool(zoom or cam) and not clip
    if clip:
        vin = ["-stream_loop", "-1", "-i", clip]
        vf = (f"fps={fps},scale={W}:{H}:force_original_aspect_ratio=decrease,"
              f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x{bg}")
    elif concat:
        vin = ["-f", "concat", "-safe", "0", "-i", concat]
        vf = f"fps={fps}," + (camera_filter(W, H, dur, cam, zoom) if move else f"scale={W}:{H}")
    else:
        vin = ["-loop", "1", "-framerate", str(fps), "-i", img]
        vf = camera_filter(W, H, dur, cam, zoom) if move else f"scale={W}:{H}"
    tail = (f",fade=t=in:st=0:d={fade}:c=0x{bg}" if fade > 0 else "") + ",format=yuv420p"

    def cmd(v):
        return [ffmpeg_exe(), "-y", "-hide_banner", *vin, "-i", wav, "-map", "0:v", "-map", "1:a", "-vf", v + tail,
                "-af", "apad", "-t", f"{dur:.3f}", "-r", str(fps),
                *venc_args(encoder, still=not (clip or concat or move)),
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", out]
    try:
        run_quiet(cmd(vf))
    except RuntimeError:
        if not move:
            raise
        # an older ffmpeg without per-frame scaling: make the slide without the camera move
        run_quiet(cmd(f"fps={fps},scale={W}:{H}" if concat else f"scale={W}:{H}"))
    return out


def _render_job(job):
    slide, style, path, anim = job
    render_slide(slide, style, out_path=path, anim=anim)
    return path


def run_parallel(fn, items, workers, processes=False, check=None, on_done=None):
    """Run fn over items with a pool (falls back to one-by-one if the pool can't start)."""
    if not items:
        return
    if workers <= 1 or len(items) < 4:
        for k, it in enumerate(items, 1):
            if check:
                check()
            fn(it)
            if on_done:
                on_done(k)
        return
    import concurrent.futures as cf
    try:
        ex = cf.ProcessPoolExecutor(workers) if processes else cf.ThreadPoolExecutor(workers)
    except Exception:
        return run_parallel(fn, items, 1, False, check, on_done)
    done = 0
    try:
        futs = [ex.submit(fn, it) for it in items]
        for f in cf.as_completed(futs):
            f.result()
            done += 1
            if on_done:
                on_done(done)
            if check:
                try:
                    check()
                except Exception:
                    for x in futs:
                        x.cancel()
                    raise
    except cf.process.BrokenProcessPool:
        ex.shutdown(cancel_futures=True)
        remaining = [it for it in items if not (isinstance(it, tuple) and len(it) == 4 and os.path.isfile(it[2]))]
        return run_parallel(fn, remaining, 1, False, check, on_done)
    finally:
        ex.shutdown(wait=True, cancel_futures=True)


def free_ollama_vram(url, log=print):
    try:
        import requests
        ps = requests.get(url.rstrip("/") + "/api/ps", timeout=3).json().get("models", [])
        for m in ps:
            requests.post(url.rstrip("/") + "/api/generate", json={"model": m["name"], "keep_alive": 0},
                          timeout=10)
        if ps:
            log("Freed the GPU memory Ollama was using")
    except Exception:
        pass


def render_project(project, settings, out_dir, log=print, progress=None, cancel=None, only_images=False,
                   review_pictures=None):
    """review_pictures(items, swap) -> items or None: lets the person keep, swap or remove each real picture
    before anything is drawn (None cancels the render). See review_items / apply_review."""
    s = dict(DEFAULTS)
    s.update({k: v for k, v in (settings or {}).items() if v is not None})
    slides = project["slides"]
    n = len(slides)
    if not n:
        raise ValueError("Project has no slides")
    for sub in ("slides", "audio", "segments", "frames"):
        os.makedirs(os.path.join(out_dir, sub), exist_ok=True)
    with open(os.path.join(out_dir, "project.json"), "w", encoding="utf-8") as f:
        json.dump(project, f, indent=2, ensure_ascii=False)
    if any(isinstance(sl.get("_fact"), dict) for sl in slides):
        from .script_gen import fact_report
        with open(os.path.join(out_dir, "fact_check.txt"), "w", encoding="utf-8") as f:
            f.write(fact_report(project))

    def check():
        if cancel and cancel():
            raise Cancelled()

    def prog(stage, i, total, w0, w1):
        if progress:
            progress(w0 + (w1 - w0) * (i / max(1, total)), f"{stage} {i}/{total}")

    if s.get("free_vram"):
        free_ollama_vram(s.get("ollama_url", "http://localhost:11434"), log)

    comfy = None
    if s["image_mode"] in ("comfy", "mixed") or s.get("wan_mode", "off") != "off":
        from .comfy import ComfyClient
        comfy = ComfyClient(s["comfy_url"], s["comfy_workflow"])
        try:
            comfy.ping()
        except Exception:
            raise RuntimeError(f"ComfyUI isn't running at {s['comfy_url']}. Press Start next to ComfyUI "
                               "in the toolbar, or switch pictures back to 'Drawn stick figures'.")

    # 0. real pictures from Wikimedia Commons
    credits = []
    slides = [dict(sl, props=[dict(p) for p in sl.get("props") or [] if isinstance(p, dict)]) for sl in slides]
    from .layout import prepare
    n_before = len(slides)
    slides = prepare(slides, dict(s, _own_script=bool(project.get("own_script"))))
    if len(slides) < n_before:
        log(f"Combined {n_before - len(slides)} question-and-answer pair(s) into single slides")
    n = len(slides)
    from . import commons
    commons.ALLOW_SA = bool(s.get("photo_allow_sa", False))
    from . import imagesources
    imagesources.ALLOW_SA = commons.ALLOW_SA
    commons.ALLOW_PEOPLE = imagesources.ALLOW_PEOPLE = bool(s.get("photo_people", True))
    imagesources.SI_KEY = str(s.get("si_api_key", "") or "")
    for k in imagesources.ORDER:
        imagesources.ENABLED[k] = bool(s.get("src_" + k, True))
    for sl in slides:
        if not s.get("real_pictures"):
            sl["props"] = [p for p in sl["props"] if p.get("name") != "photo"]
            continue
        for p in sl["props"]:
            if p.get("name") == "photo" and p.get("query") and not p.get("_path"):
                check()
                from .commons import fetch_photo
                path, credit, page = fetch_photo(p["query"], os.path.join(out_dir, "photos"), log,
                                                 topic=project.get("topic") or project.get("title", ""))
                if path:
                    p["_path"], p["_credit"], p["_page"] = path, credit, page
                    if not p.get("label") and s.get("photo_captions", True):
                        from .commons import LAST_CAPTION
                        p["_caption"] = LAST_CAPTION.get(p["query"], "")
                    credits.append(f"{p['query']}: {credit} {page}".strip())
        sl["props"] = [p for p in sl["props"] if p.get("name") != "photo" or p.get("_path")]
    if s.get("real_pictures") and s.get("wiki_images", True) and not project.get("own_script"):
        check()
        add_article_pictures(project, slides, s, out_dir, credits, log)
    if s.get("real_pictures") and s.get("picture_amount", "some") == "lots":
        add_more_pictures(project, slides, s, out_dir, credits, log, check)
    if review_pictures and s.get("real_pictures"):
        from .commons import slide_busy, search_query
        topic_ = project.get("topic") or project.get("title", "")
        items = review_items(slides, topic_)
        free = [{"slide": i, "prop": -1, "headline": sl.get("caption", ""), "narration": sl.get("narration", ""),
                 "query": search_query(sl, topic_) or sl.get("caption", ""), "topic": topic_, "tried": []}
                for i, sl in enumerate(slides) if not slide_busy(sl)]
        if items or free:
            log(f"Waiting for you to review {len(items)} picture(s)…")
            got = review_pictures(items, lambda it: swap_picture(it, s, out_dir),
                                  lambda q, it=None, cancel=None: picture_choices(q, s, out_dir, it, cancel), free)
            if got is None:
                raise Cancelled()
            apply_review(slides, got, s)
    credits = picture_credits(slides)
    if credits:
        from collections import Counter
        by = Counter(imagesources.source_of(c) or "Wikimedia Commons" for c in credits)
        log(f"Real pictures: {len(credits)} (" + ", ".join(f"{v} from {k}" for k, v in by.items()) + ")")
    with open(os.path.join(out_dir, "picture_licenses.txt"), "w", encoding="utf-8") as f:
        f.write(picture_license_text(credits, s))

    # 1. images
    t0 = time.time()
    style = style_from(s, project)
    imgs, generated = [], []
    for i, sl in enumerate(slides):
        check()
        uses_comfy = s["image_mode"] == "comfy" or (s["image_mode"] == "mixed" and sl.get("visual") == "comfy")
        key = scene_hash(sl, style) + ("c" if uses_comfy else "")
        p = os.path.join(out_dir, "slides", f"{i + 1:04d}_{key}.png")
        if not os.path.isfile(p):
            render_slide_image(sl, s, p, comfy if uses_comfy else None, cancel)
        imgs.append(p)
        generated.append(uses_comfy)
        prog("Drawing slides", i + 1, n, 0.0, 0.1)
    log(f"Slides ready ({n}) in {time.time() - t0:.0f}s")
    if only_images:
        return {"images": imgs}

    # 1b. optional image-to-video clips (Wan 2.2 etc. through ComfyUI)
    clips = [None] * n
    wan_mode = s.get("wan_mode", "off")
    if wan_mode != "off":
        if not s.get("wan_workflow"):
            raise RuntimeError("Pick your ComfyUI image-to-video workflow (Look tab) or turn video clips off.")
        if wan_mode == "ticked":
            want = [i for i, sl in enumerate(slides) if sl.get("clip")]
        else:
            want = [i for i in range(n) if i == 0 or slides[i].get("section") != slides[i - 1].get("section")]
        want = want[:int(s.get("wan_max", 6))]
        if want:
            from .comfy import ComfyClient, scene_to_prompt
            wan = ComfyClient(s["comfy_url"], s["wan_workflow"], style_prefix="", negative="")
            os.makedirs(os.path.join(out_dir, "clips"), exist_ok=True)
            for k, i in enumerate(want, 1):
                check()
                p = os.path.join(out_dir, "clips", f"{i + 1:04d}_{_h(imgs[i], s['wan_workflow'])}.mp4")
                if not os.path.isfile(p):
                    log(f"Animating slide {i + 1} with ComfyUI ({k}/{len(want)})…")
                    prompt = ("gentle hand-drawn cartoon animation, the stick figures move and gesture, "
                              "camera still, " + scene_to_prompt(slides[i]))
                    wan.generate_video(prompt, imgs[i], p, seed=int(_h(imgs[i])[:7], 16), cancel=cancel)
                clips[i] = p
                prog("Animating with ComfyUI", k, len(want), 0.1, 0.25)

    # 2. narration (one voice per speaker: 1st speaker = voice, 2nd = voice2, 3rd = voice3)
    t0 = time.time()
    speakers = project.get("speakers") or []
    voices = [s["voice"], s.get("voice2") or s["voice"], s.get("voice3") or s["voice"]]

    def voice_for(sl):
        spk = sl.get("speaker")
        i = speakers.index(spk) if spk in speakers else 0
        return voices[min(i, 2)]

    engines = {}
    voice_wavs, wavs, durs, leads, reveals, raw_wavs = [], [], [], [], [], []
    from .tts import apply_pronunciations
    pron = s.get("pronunciations") or {}
    pause = float(s["pause_after"]) * voice_style(s["voice_style"])["pause"]
    common = [s["voice_style"], s["tts_speed"], s.get("clone_sample", ""), s.get("openai_style"), pron,
              ("read3" if s.get("smart_reading", True) else "plain") + ("+emph" if s.get("emphasis", True) else "")
              + ("+pace" if s.get("emphasis", True) and s.get("smart_pacing", True) else "")]
    for i, sl in enumerate(slides):
        check()
        vid = voice_for(sl)
        p = os.path.join(out_dir, "audio", f"{i + 1:04d}_{_h(sl['narration'], vid, common)}.wav")
        if not os.path.isfile(p):
            if vid not in engines:
                engines[vid] = make_tts(dict(s, voice=vid), log)
            tmp = p + ".part.wav"
            engines[vid].synth(apply_pronunciations(sl["narration"], pron), tmp)
            os.replace(tmp, p)
        raw_wavs.append(p)
        pol = s.get("voice_polish", "clean")
        if pol and pol != "off" and not vid.startswith("silent"):
            pp = p[:-4] + f"_{pol}.wav"
            if not os.path.isfile(pp):
                from .voicefx import polish
                polish(p, pp, pol)
            p = pp
        voice_wavs.append(p)
        fx = sfx.pick_effect(sl, slides[i - 1] if i else None, s.get("sfx", "off"))
        lead = 0.0
        if fx:
            fp = p[:-4] + f"_{fx}.wav"
            if not os.path.isfile(fp):
                sfx.add_effect(p, fp, fx)
            lead = 0.18 if fx == "whoosh" else 0.0
            p = fp
        rv = []
        if s.get("animate") and not generated[i] and not clips[i]:
            rv = animate.reveal_schedule(sl, wav_duration(voice_wavs[-1]), mode=s.get("reveal_timing", "early"))
            pops = [(t, "pop") for t, iid in rv if iid[0] in ("prop", "above", "holding")][:3]
            if pops and s.get("sfx") == "more":
                pp = p[:-4] + f"_pops{_h(pops)}.wav"
                if not os.path.isfile(pp):
                    sfx.add_events(p, pp, pops, lead=lead)
                p = pp
        reveals.append(rv)
        wavs.append(p)
        leads.append(lead)
        # a shorter beat between lines of a conversation, the full pause when a slide ends a speaker's turn
        nxt = slides[i + 1] if i + 1 < n else None
        same = nxt is not None and nxt.get("speaker") == sl.get("speaker")
        durs.append(wav_duration(p) + (pause if (same or len(speakers) < 2) else pause * 0.6))
        prog("Recording narration", i + 1, n, 0.25, 0.55)
    engines.clear()
    log(f"Narration ready: {fmt_ts(sum(durs))} total ({time.time() - t0:.0f}s)")
    pron_issues = pronunciation_pass(slides, raw_wavs, s, out_dir, log, check)

    # 3. segments
    encoder = s["encoder"]
    if encoder == "auto":
        encoder = "nvenc" if nvenc_available() else "x264"
    log(f"Encoding with {'NVIDIA NVENC' if encoder == 'nvenc' else 'x264 (CPU)'}"
        + (", animated figures" if s.get("animate") else ""))
    t0 = time.time()
    segs = []
    vkey = [s["fps"], s["fade"], s["slow_zoom"], encoder, s["width"], s["height"], s["theme"]]
    plan, jobs = [], []
    for i, sl in enumerate(slides):
        concat_text, akey, cam = None, "still", None
        if clips[i]:
            akey = "clip:" + clips[i]
        elif s.get("animate") and not generated[i] and animate.can_animate(sl):
            tl = animate.slide_timeline(sl, voice_wavs[i], max(0.2, durs[i] - leads[i]), seed=i * 13 + 7,
                                        reveals=reveals[i], grow_on=s.get("animate_charts", True))
            if leads[i]:
                tl = [((False, False, False, 0), leads[i])] + tl
            target = animate.camera_target(sl) if s.get("camera_moves", False) else None
            t_cam = next((t for t, rid in reveals[i] if rid == target), None) if target else None
            if t_cam is not None:  # the camera is moved smoothly by ffmpeg, not drawn frame by frame
                from .slide import camera_focus
                cam = (round(leads[i] + t_cam, 3), round(camera_focus(sl, style, target), 4))
            akey = _h(tl, imgs[i], cam)
        p = os.path.join(out_dir, "segments", f"{i + 1:04d}_{_h(imgs[i], wavs[i], durs[i], vkey, akey)}.mp4")
        concat = None
        if not os.path.isfile(p) and akey != "still" and not clips[i]:
            key = os.path.basename(imgs[i])[:-4]
            sj, concat_text = animate.frame_jobs(sl, os.path.join(out_dir, "frames"), key, tl, reveals[i])
            jobs += [(sl, style, path, anim) for path, anim in sj]
            concat = os.path.join(out_dir, "frames", f"{i + 1:04d}.txt")
            with open(concat, "w", encoding="utf-8") as f:
                f.write(concat_text)
        plan.append((i, p, concat, cam))
        segs.append(p)

    workers = int(s.get("workers") or 0) or max(1, min(8, (os.cpu_count() or 2) - 1))
    if jobs:
        log(f"Drawing {len(jobs)} animation frames on {workers} CPU core(s)…")
        run_parallel(_render_job, jobs, workers, processes=True, check=check,
                     on_done=lambda k: prog("Drawing animation frames", k, len(jobs), 0.55, 0.72))
    todo = [item for item in plan if not os.path.isfile(item[1])]
    enc_workers = 2 if encoder == "nvenc" else max(1, min(3, workers))

    def enc(item):
        i, p, concat, cam = item
        encode_segment(imgs[i], wavs[i], p + ".part.mp4", durs[i], s, encoder, concat=concat, clip=clips[i],
                       cam=cam)
        os.replace(p + ".part.mp4", p)
    run_parallel(enc, todo, enc_workers, processes=False, check=check,
                 on_done=lambda k: prog("Encoding clips", k, len(todo), 0.72, 0.88))
    log(f"Clips encoded in {time.time() - t0:.0f}s")
    intro_seg, intro_dur, outro_seg, outro_dur = None, 0.0, None, 0.0
    if s.get("intro") or s.get("outro"):
        from . import branding
        if s.get("intro"):
            intro_seg, intro_dur = branding.make_intro(s, style, out_dir, encoder, encode_segment, log)
        if s.get("outro"):
            check()
            outro_seg, outro_dur = branding.make_outro(s, style, out_dir, encoder, encode_segment, project, log)

    # 4. subtitles, chapters, description
    entries, t = [], intro_dur
    chapters, last_sec = [], None
    for sl, d, lead in zip(slides, durs, leads):
        sec = sl.get("section") or ""
        if sec and sec != last_sec:
            chapters.append((t, sec))
            last_sec = sec
        speech = max(0.5, d - pause - lead)
        chunks = subtitle_chunks(sl["narration"])
        total_chars = sum(len(c) for c in chunks) or 1
        ct = t + lead
        for c in chunks:
            cd = speech * len(c) / total_chars
            entries.append((ct, ct + cd, c))
            ct += cd
        t += d
    total = t + outro_dur
    tl_rows, tt = [], intro_dur
    for i, (sl, d) in enumerate(zip(slides, durs)):
        tl_rows.append({"slide": i + 1, "start": round(tt, 2), "end": round(tt + d, 2), "section": sl.get("section", ""),
                        "caption": sl.get("caption", ""), "narration": sl.get("narration", "")})
        tt += d
    with open(os.path.join(out_dir, "timeline.json"), "w", encoding="utf-8") as f:
        json.dump({"title": project.get("title", ""), "duration": total, "intro": intro_dur, "outro": outro_dur,
                   "slides": tl_rows}, f, indent=1, ensure_ascii=False)
    with open(os.path.join(out_dir, "subtitles.srt"), "w", encoding="utf-8") as f:
        f.write("\n".join(f"{k}\n{fmt_ts(a, True)} --> {fmt_ts(b, True)}\n{c}\n"
                          for k, (a, b, c) in enumerate(entries, 1)))
    chap_lines = []
    if chapters and chapters[0][0] <= intro_dur + 0.01:
        chapters[0] = (0.0, chapters[0][1])  # the branded intro belongs to the first chapter
    elif chapters and chapters[0][0] > 0.01:
        chapters.insert(0, (0.0, "Intro"))
    # YouTube needs chapters of at least 10 seconds
    ends = [c[0] for c in chapters[1:]] + [total]
    chapters = [c for c, e in zip(chapters, ends) if e - c[0] >= 10 or c[0] == 0.0]
    if len(chapters) >= 3:
        chap_lines = [f"{fmt_ts(ts)} {name}" for ts, name in chapters]
    from .describe import compose
    for name, lines in (("chapters.txt", chap_lines), ("credits.txt", credits)):  # for the Description window
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
    studio_music = ""
    if str(s.get("music_path") or "").startswith("studiolab:"):
        studio_music = studiolab_music(project, s, total, out_dir, log, check)
    with open(os.path.join(out_dir, "youtube_description.txt"), "w", encoding="utf-8") as f:
        f.write(compose(project, s, chap_lines, credits))

    # 5. join + music + optional burned subtitles
    check()
    lst = os.path.join(out_dir, "segments", "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for p in [x for x in [intro_seg] + segs + [outro_seg] if x]:
            f.write(f"file '{os.path.basename(p)}'\n")
    body = os.path.join(out_dir, "segments", "_joined.mp4")
    run_quiet([ffmpeg_exe(), "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", "list.txt",
               "-c", "copy", os.path.basename(body)], cwd=os.path.join(out_dir, "segments"))
    final_name = title_slug(project.get("title")) + ".mp4"
    final = os.path.join(out_dir, final_name)
    music = s.get("music_path") or ""
    if music.startswith("studiolab:"):
        music = studio_music
    if music.startswith("builtin:"):
        track = music.split(":", 1)[1]
        music = os.path.join(out_dir, f"music_{track}.wav")
        if not os.path.isfile(music) or wav_duration(music) < total:
            log("Making background music…")
            sfx.make_music(track, total + 2, music)
    burn = bool(s.get("burn_subtitles"))
    norm = bool(s.get("normalize_audio"))
    if not music and not burn and not norm:
        shutil.move(body, final)
    else:
        log("Final mix (levelling volume" + (", music" if music else "") + (", subtitles" if burn else "") + ")…")
        loud = ",loudnorm=I=-16:TP=-1.5:LRA=11" if norm else ""
        cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-i", os.path.join("segments", "_joined.mp4")]
        fc = []
        if music and os.path.isfile(music):
            cmd += ["-stream_loop", "-1", "-i", os.path.abspath(music)]
            vol = float(s["music_volume"])
            fo = max(0.0, total - 3)
            music_chain = (f"[1:a]aformat=channel_layouts=stereo:sample_rates=48000,volume={vol},"
                           f"afade=t=in:d=2,afade=t=out:st={fo:.2f}:d=3")
            if s.get("duck_music", True):
                # music dips under the voice and swells back in the pauses
                fc.append(f"[0:a]aformat=channel_layouts=stereo:sample_rates=48000,asplit=2[vo][sc];"
                          f"{music_chain}[m0];"
                          f"[m0][sc]sidechaincompress=threshold=0.015:ratio=8:attack=20:release=450:makeup=1[m];"
                          f"[vo][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0{loud}[a]")
            else:
                fc.append(f"{music_chain}[m];"
                          f"[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0{loud}[a]")
            amap = ["-map", "[a]"]
        elif norm:
            fc.append(f"[0:a]{loud.lstrip(',')}[a]")
            amap = ["-map", "[a]"]
        else:
            amap = ["-map", "0:a"]
        if burn:
            font = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
            fc.append(f"[0:v]subtitles=subtitles.srt:force_style='FontName={font},FontSize=18,"
                      f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=3,Outline=2,Shadow=0,"
                      f"MarginV=28'[v]")
            vmap = ["-map", "[v]"]
            venc = venc_args(encoder)
        else:
            vmap = ["-map", "0:v"]
            venc = ["-c:v", "copy"]
        if fc:
            cmd += ["-filter_complex", ";".join(fc)]
        cmd += vmap + amap + venc + ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final_name]
        run_quiet(cmd, cwd=out_dir)
        os.remove(body)
    log(f"Finished: {final}  ({fmt_ts(total)})")
    result = {"video": final, "duration": total, "pron_issues": pron_issues, "srt": os.path.join(out_dir, "subtitles.srt"),
              "description": os.path.join(out_dir, "youtube_description.txt"), "folder": out_dir}

    # 6. extras
    if s.get("make_thumbnail"):
        from .thumbnail import make_thumbnail
        result["thumbnail"] = make_thumbnail(project, style, os.path.join(out_dir, "thumbnail.png"))
        alts = [t for t in project.get("thumbnail_options") or [] if t and t != project.get("thumbnail_text")][:2]
        for k, txt in enumerate(alts, 2):
            make_thumbnail(dict(project, thumbnail_text=txt), style, os.path.join(out_dir, f"thumbnail_{k}.png"),
                           seed=k)
        log("Thumbnail made" + (f" (+{len(alts)} alternatives for A/B testing)" if alts else ""))
    if s.get("make_shorts") and total > 30:
        check()
        from .shorts import make_shorts
        log("Cutting Shorts…")
        body_entries = [(a - intro_dur, b - intro_dur, c) for a, b, c in entries]
        result["shorts"] = make_shorts(project, slides, segs, durs, body_entries, s, out_dir, encoder, log,
                                       int(s.get("shorts_count", 3)))
    if progress:
        progress(1.0, "Done")
    return result
