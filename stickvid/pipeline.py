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

DEFAULTS = {
    "width": 1920, "height": 1080, "fps": 30, "theme": "Paper", "font": "Hand (Segoe Print)", "accent": "",
    "show_captions": True, "show_section": True, "ground_line": True, "wobble": 1.0,
    "image_mode": "code",  # code | comfy | mixed (comfy only for slides marked "visual": "comfy")
    "voice": "kokoro:af_heart", "voice2": "kokoro:am_michael", "voice3": "kokoro:bf_emma",
    "voice_style": "natural", "tts_speed": 1.0, "device": "auto",
    "cloud": {}, "openai_style": "", "clone_sample": "", "normalize_audio": True,
    "pause_after": 0.45, "fade": 0.25, "slow_zoom": False, "encoder": "auto",
    "music_path": "", "music_volume": 0.10, "burn_subtitles": False,
    "comfy_url": "http://127.0.0.1:8188", "comfy_workflow": "",
}


class Cancelled(Exception):
    pass


def slugify(t):
    t = re.sub(r"[^\w\s-]", "", t or "video").strip().lower()
    return re.sub(r"[\s_-]+", "-", t)[:60] or "video"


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


def style_from(settings):
    return {k: settings[k] for k in ("width", "height", "theme", "font", "accent", "show_captions",
                                     "show_section", "ground_line", "wobble")}


def render_slide_image(slide, settings, path, comfy=None, cancel=None):
    style = style_from(settings)
    use_comfy = settings["image_mode"] == "comfy" or (
        settings["image_mode"] == "mixed" and slide.get("visual") == "comfy")
    bg = None
    if use_comfy and comfy is not None:
        from .comfy import scene_to_prompt
        bg = comfy.generate(scene_to_prompt(slide), seed=int(_h(slide.get("narration"))[:7], 16), cancel=cancel)
    render_slide(slide, style, out_path=path, background=bg)
    return path


def encode_segment(img, wav, out, dur, settings, encoder):
    fps = settings["fps"]
    bg = THEMES.get(settings["theme"], THEMES["Paper"])["bg"].lstrip("#")
    fade = float(settings.get("fade", 0))
    W, H = settings["width"], settings["height"]
    frames = int(round(dur * fps))
    if settings.get("slow_zoom"):
        vin = ["-i", img]
        vf = (f"scale={W * 2}:{H * 2},zoompan=z='min(zoom+0.0004,1.08)':x='iw/2-(iw/zoom/2)':"
              f"y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={fps}")
    else:
        vin = ["-loop", "1", "-framerate", str(fps), "-i", img]
        vf = f"scale={W}:{H}"
    if fade > 0:
        vf += f",fade=t=in:st=0:d={fade}:c=0x{bg}"
    vf += ",format=yuv420p"
    if encoder == "nvenc":
        venc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23", "-b:v", "0"]
    else:
        venc = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "21"]
    cmd = [ffmpeg_exe(), "-y", "-hide_banner", *vin, "-i", wav, "-vf", vf, "-af", "apad",
           "-t", f"{dur:.3f}", "-r", str(fps), *venc, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           out]
    run_quiet(cmd)
    return out


def render_project(project, settings, out_dir, log=print, progress=None, cancel=None, only_images=False):
    s = dict(DEFAULTS)
    s.update({k: v for k, v in (settings or {}).items() if v is not None})
    slides = project["slides"]
    n = len(slides)
    if not n:
        raise ValueError("Project has no slides")
    for sub in ("slides", "audio", "segments"):
        os.makedirs(os.path.join(out_dir, sub), exist_ok=True)
    with open(os.path.join(out_dir, "project.json"), "w", encoding="utf-8") as f:
        json.dump(project, f, indent=2, ensure_ascii=False)

    def check():
        if cancel and cancel():
            raise Cancelled()

    def prog(stage, i, total, w0, w1):
        if progress:
            progress(w0 + (w1 - w0) * (i / max(1, total)), f"{stage} {i}/{total}")

    comfy = None
    if s["image_mode"] in ("comfy", "mixed"):
        from .comfy import ComfyClient
        comfy = ComfyClient(s["comfy_url"], s["comfy_workflow"])
        comfy.ping()

    # 1. images
    t0 = time.time()
    imgs = []
    for i, sl in enumerate(slides):
        check()
        key = scene_hash(sl, style_from(s)) + ("c" if comfy else "")
        p = os.path.join(out_dir, "slides", f"{i + 1:04d}_{key}.png")
        if not os.path.isfile(p):
            render_slide_image(sl, s, p, comfy, cancel)
        imgs.append(p)
        prog("Drawing slides", i + 1, n, 0.0, 0.15)
    log(f"Slides ready ({n}) in {time.time() - t0:.0f}s")
    if only_images:
        return {"images": imgs}

    # 2. narration (one voice per speaker: 1st speaker = voice, 2nd = voice2, 3rd = voice3)
    t0 = time.time()
    speakers = project.get("speakers") or []
    voices = [s["voice"], s.get("voice2") or s["voice"], s.get("voice3") or s["voice"]]

    def voice_for(sl):
        spk = sl.get("speaker")
        i = speakers.index(spk) if spk in speakers else 0
        return voices[min(i, 2)]

    engines = {}
    wavs, durs = [], []
    pause = float(s["pause_after"]) * voice_style(s["voice_style"])["pause"]
    common = [s["voice_style"], s["tts_speed"], s.get("clone_sample", ""), s.get("openai_style")]
    for i, sl in enumerate(slides):
        check()
        vid = voice_for(sl)
        p = os.path.join(out_dir, "audio", f"{i + 1:04d}_{_h(sl['narration'], vid, common)}.wav")
        if not os.path.isfile(p):
            if vid not in engines:
                engines[vid] = make_tts(dict(s, voice=vid), log)
            tmp = p + ".part.wav"
            engines[vid].synth(sl["narration"], tmp)
            os.replace(tmp, p)
        wavs.append(p)
        # a shorter beat between lines of a conversation, the full pause when a slide ends a speaker's turn
        nxt = slides[i + 1] if i + 1 < n else None
        same = nxt is not None and nxt.get("speaker") == sl.get("speaker")
        durs.append(wav_duration(p) + (pause if (same or len(speakers) < 2) else pause * 0.6))
        prog("Recording narration", i + 1, n, 0.15, 0.55)
    log(f"Narration ready: {fmt_ts(sum(durs))} total ({time.time() - t0:.0f}s)")

    # 3. segments
    encoder = s["encoder"]
    if encoder == "auto":
        encoder = "nvenc" if nvenc_available() else "x264"
    log(f"Encoding with {'NVIDIA NVENC' if encoder == 'nvenc' else 'x264 (CPU)'}")
    t0 = time.time()
    segs = []
    vkey = [s["fps"], s["fade"], s["slow_zoom"], encoder, s["width"], s["height"], s["theme"]]
    for i in range(n):
        check()
        p = os.path.join(out_dir, "segments", f"{i + 1:04d}_{_h(imgs[i], wavs[i], durs[i], vkey)}.mp4")
        if not os.path.isfile(p):
            encode_segment(imgs[i], wavs[i], p + ".part.mp4", durs[i], s, encoder)
            os.replace(p + ".part.mp4", p)
        segs.append(p)
        prog("Encoding clips", i + 1, n, 0.55, 0.9)
    log(f"Clips encoded in {time.time() - t0:.0f}s")

    # 4. subtitles, chapters, description
    srt, t, k = [], 0.0, 1
    chapters, last_sec = [], None
    for sl, d, w in zip(slides, durs, wavs):
        sec = sl.get("section") or ""
        if sec and sec != last_sec:
            chapters.append((t, sec))
            last_sec = sec
        speech = max(0.5, d - pause)
        chunks = subtitle_chunks(sl["narration"])
        total_chars = sum(len(c) for c in chunks) or 1
        ct = t
        for c in chunks:
            cd = speech * len(c) / total_chars
            srt.append(f"{k}\n{fmt_ts(ct, True)} --> {fmt_ts(ct + cd, True)}\n{c}\n")
            ct += cd
            k += 1
        t += d
    total = t
    with open(os.path.join(out_dir, "subtitles.srt"), "w", encoding="utf-8") as f:
        f.write("\n".join(srt))
    chap_lines = []
    if chapters and chapters[0][0] > 0.01:
        chapters.insert(0, (0.0, "Intro"))
    if len(chapters) >= 3:
        chap_lines = [f"{fmt_ts(ts)} {name}" for ts, name in chapters]
    with open(os.path.join(out_dir, "youtube_description.txt"), "w", encoding="utf-8") as f:
        f.write(project.get("title", "") + "\n\n" + project.get("description", "") + "\n\n")
        if chap_lines:
            f.write("Chapters\n" + "\n".join(chap_lines) + "\n")

    # 5. join + music + optional burned subtitles
    check()
    lst = os.path.join(out_dir, "segments", "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for p in segs:
            f.write(f"file '{os.path.basename(p)}'\n")
    body = os.path.join(out_dir, "segments", "_joined.mp4")
    run_quiet([ffmpeg_exe(), "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", "list.txt",
               "-c", "copy", os.path.basename(body)], cwd=os.path.join(out_dir, "segments"))
    final_name = slugify(project.get("title")) + ".mp4"
    final = os.path.join(out_dir, final_name)
    music = s.get("music_path") or ""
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
            fc.append(f"[1:a]volume={vol},afade=t=in:d=2,afade=t=out:st={fo:.2f}:d=3[m];"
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
            venc = (["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23", "-b:v", "0"] if encoder == "nvenc"
                    else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"])
        else:
            vmap = ["-map", "0:v"]
            venc = ["-c:v", "copy"]
        if fc:
            cmd += ["-filter_complex", ";".join(fc)]
        cmd += vmap + amap + venc + ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final_name]
        run_quiet(cmd, cwd=out_dir)
        os.remove(body)
    if progress:
        progress(1.0, "Done")
    log(f"Finished: {final}  ({fmt_ts(total)})")
    return {"video": final, "duration": total, "srt": os.path.join(out_dir, "subtitles.srt"),
            "description": os.path.join(out_dir, "youtube_description.txt")}
