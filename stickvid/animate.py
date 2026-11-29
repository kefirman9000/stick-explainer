"""Cheap, good-looking stick figure animation.

Each slide only needs a handful of distinct pictures (mouth open/closed x blink x gesture A/B).
A timeline built from the narration's loudness says which picture to show when, and ffmpeg's
concat demuxer turns that into video — no per-frame drawing.
"""
import math
import os
import random
import wave

import numpy as np

import re

from .slide import render_slide, talker_index, reveal_items

TICK = 1 / 12.0  # 12 drawings per second, like hand-drawn animation


def loudness_track(wav_path, tick=TICK):
    with wave.open(wav_path, "rb") as w:
        sr = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        if w.getnchannels() > 1:
            data = data.reshape(-1, w.getnchannels()).mean(axis=1)
    hop = max(1, int(sr * tick))
    n = int(math.ceil(len(data) / hop))
    rms = np.array([np.sqrt(np.mean(data[i * hop:(i + 1) * hop] ** 2) + 1e-12) for i in range(n)])
    if not len(rms) or rms.max() < 1e-4:
        return np.zeros(n, dtype=bool)
    thresh = max(0.01, np.percentile(rms, 90) * 0.28)
    return rms > thresh


def reveal_schedule(slide, speech_dur, mode="early"):
    """[(seconds from speech start, item id)].
    mode "early": graphics come in within the first second or so and stay (whiteboard lines fill in over the
    first half of the line) — the slide is never empty for long. "spoken": each thing appears when the narration
    mentions it. "all": everything is there from the start. Kinetic text always follows the speech, and the
    answer of a joined question-and-answer slide always waits for the answer."""
    items = reveal_items(slide)
    if not items:
        return []
    out = _spoken_schedule(slide, items, speech_dur)
    if mode == "spoken":
        return out
    from .diagrams import resolve
    props = [p for p in (slide.get("props") or []) if isinstance(p, dict)][:4]
    part_t = next((t for t, rid in out if rid == ("part", 2)), None)
    lines = sorted([r for r in out if r[1][0] == "line"], key=lambda r: (r[1][1], r[1][2]))
    early, k = [], 0
    for t, rid in out:
        kind = rid[0]
        if kind == "part":
            early.append((t, rid))
            continue
        p = props[rid[1]] if kind in ("prop", "line") and rid[1] < len(props) else {}
        if resolve((p.get("name") or "").lower()) == "kinetic":
            early.append((t, rid))  # words keep pace with the speech
            continue
        if p.get("_part") == 2 and part_t is not None:
            early.append((max(part_t + 0.3, min(t, part_t + 0.8)), rid))
            continue
        if kind == "line":
            j = lines.index((t, rid))
            gap = min(1.1, max(0.35, speech_dur * 0.45 / max(1, len(lines))))
            new = 0.5 + j * gap
        elif mode == "all":
            new = 0.0
        else:
            new = 0.35 + 0.45 * k
            k += 1
        early.append((min(t, new), rid))
    return sorted(early, key=lambda r: r[0])


def _spoken_schedule(slide, items, speech_dur):
    text = (slide.get("narration") or "").lower()
    L = max(1, len(text))
    out, unmatched = [], 0
    part_t = None
    if any(it.get("at") is not None for it in items):
        at = next(it["at"] for it in items if it.get("at") is not None)
        part_t = max(0.25, speech_dur * at / L - 0.1)
    for it in items:
        if it.get("at") is not None:
            out.append([part_t, it["id"]])
            continue
        best = None
        for w in it["words"]:
            if not w:
                continue
            m = re.search(r"(?<![\w])" + re.escape(w.lower()), text)
            if m and (best is None or m.start() < best):
                best = m.start()
        if best is not None:
            t = speech_dur * best / L - 0.1
        else:
            t = speech_dur * min(0.7, 0.08 + 0.18 * unmatched)
            unmatched += 1
        t = max(0.25, min(t, speech_dur * 0.85))
        if part_t is not None and it.get("after_part"):
            t = max(t, part_t + 0.3)  # the answer's graphic comes with the answer, never before
        elif part_t is not None and best is not None and t > part_t:
            pass
        out.append([t, it["id"]])
    # bullet lines of a board always appear top to bottom
    last = {}
    for row in out:
        if row[1][0] == "line":
            key = row[1][1]
            if key in last and row[0] < last[key] + 0.35:
                row[0] = last[key] + 0.35
            last[key] = row[0]
    return sorted(((t, i) for t, i in out), key=lambda r: r[0])


GROW_SECS = 1.0   # how long a chart or diagram takes to build itself
GROW_STEPS = 10   # distinct drawings while it builds
CAM_SECS = 1.3    # camera push-in toward the main graphic
CAM_STEPS = 12


def camera_target(slide):
    """The reveal id the camera moves toward: the answer of a joined Q&A slide, else the biggest graphic."""
    from .slide import BIG_PANELS
    from .diagrams import resolve
    props = [p for p in (slide.get("props") or []) if isinstance(p, dict)][:4]
    if not props:
        return None
    for i, p in enumerate(props):
        if p.get("_part") == 2:
            return ("prop", i)
    for i, p in enumerate(props):
        n = (p.get("name") or "").lower()
        if n in BIG_PANELS or resolve(n):
            return ("prop", i)
    return ("prop", 0) if len(props) == 1 else None


def growable(slide):
    """{reveal id: seconds} for props that build themselves (charts and diagrams). Kinetic text takes as long as
    saying its words."""
    from .diagrams import resolve
    out = {}
    for i, p in enumerate([p for p in (slide.get("props") or []) if isinstance(p, dict)][:4]):
        name = (p.get("name") or "").lower()
        if resolve(name) == "kinetic":
            out[("prop", i)] = max(1.0, len(str(p.get("label") or "").split()) / 2.6)
        elif name == "chart" or resolve(name):
            out[("prop", i)] = GROW_SECS
    return out


def timeline(wav_path, total_dur, talks=True, seed=0, tick=TICK, reveals=(), grow=(), cam=None):
    """[(state, seconds)] where state = (talk, blink, alt, items revealed, growing item, grow step).
    grow: reveal ids that build themselves over GROW_SECS after they appear."""
    rng = random.Random(seed)
    n = max(1, int(round(total_dur / tick)))
    loud = loudness_track(wav_path, tick) if talks else np.zeros(0, dtype=bool)
    speaking_until = len(loud)
    # mouth: open when loud, but never hold open for more than 3 ticks (reads as talking, not shouting)
    mouth = np.zeros(n, dtype=bool)
    run = 0
    for i in range(min(n, len(loud))):
        if loud[i] and run < 3:
            mouth[i] = True
            run += 1
        else:
            run = 0
    blink = np.zeros(n, dtype=bool)
    t = rng.uniform(0.8, 2.5)
    while t < n * tick:
        i = int(t / tick)
        blink[i:i + 2] = True
        t += rng.uniform(2.2, 5.0)
    alt = np.zeros(n, dtype=bool)
    if talks:
        state, t = False, rng.uniform(1.0, 2.0)
        i0 = 0
        while i0 < min(n, speaking_until):
            i1 = min(n, int(t / tick))
            alt[i0:i1] = state
            state = not state
            i0 = i1
            t += rng.uniform(1.4, 2.6)
    times = [t for t, _ in reveals]
    shown = [sum(1 for t in times if t <= i * tick) for i in range(n)]
    growing = [(-1, GROW_STEPS)] * n
    for gi, (t0, rid) in enumerate(reveals):
        if rid not in grow:
            continue
        secs = grow[rid] if isinstance(grow, dict) else GROW_SECS
        steps = GROW_STEPS if secs <= GROW_SECS else min(48, int(secs / tick))
        for i in range(int(t0 / tick), min(n, int((t0 + secs) / tick) + 1)):
            step = int((i * tick - t0) / secs * steps)
            if 0 <= step < steps:
                # never draw step 0 (empty) — the panel appears already moving
                growing[i] = (gi, round((step + 1) / steps * GROW_STEPS, 3) if steps != GROW_STEPS else step + 1)
    camstep = [0] * n
    t_cam = next((t0 for t0, rid in reveals if rid == cam), None) if cam is not None else None
    if t_cam is not None:
        for i in range(n):
            camstep[i] = max(0, min(CAM_STEPS, int((i * tick - t_cam) / CAM_SECS * CAM_STEPS) + 1)) \
                if i * tick >= t_cam else 0
    states = [(m, b, a, k, g[0], g[1], c) for m, b, a, k, g, c in
              zip(mouth.tolist(), blink.tolist(), alt.tolist(), shown, growing, camstep)]
    out = []
    for st in states:
        if out and out[-1][0] == st:
            out[-1][1] += tick
        else:
            out.append([st, tick])
    # make the total exact
    diff = total_dur - sum(d for _, d in out)
    out[-1][1] = max(tick / 2, out[-1][1] + diff)
    return [(tuple(s), d) for s, d in out]


def can_animate(slide):
    return any(isinstance(f, dict) for f in (slide.get("figures") or [])) or bool(reveal_items(slide))


def frame_jobs(slide, frames_dir, key, tl, reveals=(), cam_id=None):
    """Which pictures this slide's animation needs: ([(path, anim) still to draw], concat-list text)."""
    os.makedirs(frames_dir, exist_ok=True)
    order = [i for _, i in reveals]
    paths, jobs = {}, []
    for st, _ in tl:
        if st in paths:
            continue
        k = st[3] if len(st) > 3 else len(order)
        gi, gs = (st[4], st[5]) if len(st) > 5 else (-1, GROW_STEPS)
        cs = st[6] if len(st) > 6 else 0
        tag = f"_g{gi}-{gs}" if gi >= 0 and gs < GROW_STEPS else ""
        if cs:
            tag += f"_c{cs}"
        p = os.path.abspath(os.path.join(frames_dir, f"{key}_{int(st[0])}{int(st[1])}{int(st[2])}_{k}{tag}.png"))
        if not os.path.isfile(p):
            anim = {"talk": st[0], "blink": st[1], "alt": st[2], "hidden": set(order[k:])}
            if gi >= 0 and gs < GROW_STEPS:
                anim["grow"] = {order[gi]: gs / GROW_STEPS}
            if cs and cam_id is not None:
                anim["cam"] = (cam_id, cs / CAM_STEPS)
            jobs.append((p, anim))
        paths[st] = p
    lines = ["ffconcat version 1.0"]
    for st, d in tl:
        lines.append("file '" + paths[st].replace("\\", "/").replace("'", "'\\''") + "'")
        lines.append(f"duration {d:.4f}")
    lines.append("file '" + paths[tl[-1][0]].replace("\\", "/").replace("'", "'\\''") + "'")
    return jobs, "\n".join(lines) + "\n"


def build_frames(slide, style, frames_dir, key, tl, reveals=()):
    """Render each distinct state once (one after another). Returns concat-list text."""
    jobs, text = frame_jobs(slide, frames_dir, key, tl, reveals)
    for path, anim in jobs:
        render_slide(slide, style, out_path=path, anim=anim)
    return text


def slide_timeline(slide, wav_path, dur, seed, reveals=(), grow_on=True, cam_on=False):
    return timeline(wav_path, dur, talks=talker_index(slide) >= 0, seed=seed, reveals=reveals,
                    grow=growable(slide) if grow_on else (), cam=camera_target(slide) if cam_on else None)
