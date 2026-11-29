"""Channel branding: a short intro sting and an outro end screen, built like normal animated slides."""
import hashlib
import json
import os

import numpy as np

from . import animate, sfx
from .tts import make_tts, write_wav, wav_duration, apply_pronunciations


def _h(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:12]


def _animated_segment(slide, style, wav, dur, out, settings, encoder, frames_dir, key, talks, encode_segment):
    tl = animate.timeline(wav, dur, talks=talks, seed=11)
    text = animate.build_frames(slide, style, frames_dir, key, tl)
    lst = os.path.join(frames_dir, key + ".txt")
    with open(lst, "w", encoding="utf-8") as f:
        f.write(text)
    encode_segment(None, wav, out + ".part.mp4", dur, settings, encoder, concat=lst)
    os.replace(out + ".part.mp4", out)
    return out


def make_intro(settings, style, out_dir, encoder, encode_segment, log=print):
    name = (settings.get("channel_name") or "").strip()
    logo = settings.get("logo_path") or ""
    if not name and not (logo and os.path.isfile(logo)):
        return None, 0.0
    dur = float(settings.get("intro_seconds", 3.0))
    props = [{"name": "logo", "_path": logo, "position": "center_right"}] if logo and os.path.isfile(logo) else \
        ([{"name": "text", "label": settings.get("intro_tagline"), "position": "center_right"}]
         if settings.get("intro_tagline") else [{"name": "star", "position": "center_right"}])
    slide = {"caption": name, "figures": [{"pose": "wave", "expression": "laugh", "position": "center_left"}],
             "props": props}
    key = "intro_" + _h(slide, style, dur)
    out = os.path.join(out_dir, "segments", key + ".mp4")
    if os.path.isfile(out):
        return out, dur
    log("Making the intro…")
    wav = os.path.join(out_dir, "audio", key + ".wav")
    write_wav(wav, np.zeros(int(24000 * dur), dtype=np.float32), 24000)
    if settings.get("sfx", "subtle") != "off":
        sfx.add_events(wav, wav, [(0.0, "whoosh"), (0.55, "ding")], volume=0.3)
    _animated_segment(slide, style, wav, dur, out, settings, encoder, os.path.join(out_dir, "frames"), key, False,
                      encode_segment)
    return out, dur


def make_outro(settings, style, out_dir, encoder, encode_segment, project, log=print):
    line = (settings.get("outro_line") or "").strip()
    speakers = project.get("speakers") or ["Narrator"]
    slide = {"caption": settings.get("outro_title") or "Thanks for watching!", "speaker": speakers[0],
             "_endscreen": True,
             "figures": [{"pose": "wave", "expression": "happy", "position": "far_left",
                          "say": settings.get("outro_bubble") or "Subscribe for more!"}], "props": []}
    key = "outro_" + _h(slide, style, line, settings.get("voice"), settings.get("outro_seconds", 12))
    out = os.path.join(out_dir, "segments", key + ".mp4")
    wav = os.path.join(out_dir, "audio", key + ".wav")
    if not os.path.isfile(wav):
        if line:
            log("Recording the outro…")
            tmp = wav + ".part.wav"
            make_tts(settings, log).synth(apply_pronunciations(line, settings.get("pronunciations")), tmp)
            os.replace(tmp, wav)
        else:
            write_wav(wav, np.zeros(24000, dtype=np.float32), 24000)
    dur = max(wav_duration(wav) + 1.0, float(settings.get("outro_seconds", 12)))
    if os.path.isfile(out):
        return out, dur
    _animated_segment(slide, style, wav, dur, out, settings, encoder, os.path.join(out_dir, "frames"), key, True,
                      encode_segment)
    return out, dur
