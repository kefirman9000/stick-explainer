"""Sound effects and background music made in code (no downloads, no licensing worries)."""
import os
import wave

import numpy as np

SR_MUSIC = 44100
MUSIC_TRACKS = {
    "calm_pad": "Built-in: Calm pad",
    "curious_plucks": "Built-in: Curious plucks",
    "soft_keys": "Built-in: Soft keys",
}
SFX_LEVELS = {"off": "No sound effects", "subtle": "Subtle (whoosh on new sections)",
              "more": "More (whoosh, pops on big numbers and ideas)"}


def _read(path):
    with wave.open(path, "rb") as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, sr


def _write(path, a, sr):
    a = np.clip(a, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def _lowpass(x, alpha):
    """One-pole lowpass; alpha may be an array (time-varying cutoff)."""
    y = np.empty_like(x)
    acc = 0.0
    al = np.broadcast_to(alpha, x.shape)
    for i in range(len(x)):  # short sounds only
        acc += al[i] * (x[i] - acc)
        y[i] = acc
    return y


# ---------------------------------------------------------------- effects
def whoosh(sr, dur=0.45, seed=1):
    rng = np.random.default_rng(seed)
    n = int(sr * dur)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal(n).astype(np.float32)
    cutoff = 0.02 + 0.25 * np.sin(np.pi * t) ** 2
    y = _lowpass(noise, cutoff)
    env = np.sin(np.pi * t) ** 1.5
    y = y * env
    return (y / (np.abs(y).max() + 1e-9) * 0.8).astype(np.float32)


def pop(sr, dur=0.09):
    n = int(sr * dur)
    t = np.arange(n) / sr
    f = 900 * np.exp(-t * 25) + 250
    ph = 2 * np.pi * np.cumsum(f) / sr
    return (np.sin(ph) * np.exp(-t * 45) * 0.8).astype(np.float32)


def ding(sr, dur=0.9, f0=1318.5):
    t = np.arange(int(sr * dur)) / sr
    y = sum(np.sin(2 * np.pi * f0 * k * t) * np.exp(-t * (3 + 2 * k)) / k for k in (1, 2.76, 5.4))
    return (y / np.abs(y).max() * 0.5).astype(np.float32)


EFFECTS = {"whoosh": whoosh, "pop": pop, "ding": ding}


def pick_effect(slide, prev_slide, level):
    if level == "off":
        return None
    if prev_slide is None or slide.get("section") != prev_slide.get("section"):
        return "whoosh"
    if level == "more":
        names = {(p.get("name") or "") for p in slide.get("props") or [] if isinstance(p, dict)}
        aboves = {f.get("above") for f in slide.get("figures") or [] if isinstance(f, dict)}
        if names & {"text", "number", "big_text", "stat"}:
            return "pop"
        if aboves & {"lightbulb", "exclamation"}:
            return "ding"
    return None


def add_effect(wav_in, wav_out, effect, volume=0.28):
    a, sr = _read(wav_in)
    fx = EFFECTS[effect](sr) * volume
    lead = int(sr * (0.18 if effect == "whoosh" else 0.0))
    out = np.concatenate([np.zeros(lead, dtype=np.float32), a]) if lead else a.copy()
    m = min(len(fx), len(out))
    out[:m] += fx[:m]
    _write(wav_out, out, sr)
    return wav_out


def add_events(wav_in, wav_out, events, lead=0.0, volume=0.22):
    """Mix effects at given times: events = [(seconds from speech start, effect name)]."""
    a, sr = _read(wav_in)
    for t, name in events:
        fx = EFFECTS[name](sr) * volume
        i = int(sr * (t + lead))
        if 0 <= i < len(a):
            m = min(len(fx), len(a) - i)
            a[i:i + m] += fx[:m]
    _write(wav_out, a, sr)
    return wav_out


# ---------------------------------------------------------------- music
NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}


def hz(name, octave):
    return 440.0 * 2 ** ((NOTE[name] + 12 * (octave + 1) - 69) / 12)


CHORDS = {"Am": ["A", "C", "E"], "F": ["F", "A", "C"], "C": ["C", "E", "G"], "G": ["G", "B", "D"],
          "Em": ["E", "G", "B"], "Dm": ["D", "F", "A"]}


def _pad_note(f, n, sr):
    t = np.arange(n) / sr
    y = np.zeros(n, dtype=np.float32)
    for det in (-0.12, 0.0, 0.13):
        ff = f * 2 ** (det / 12)
        for k in range(1, 6):
            y += np.sin(2 * np.pi * ff * k * t + k) / (k ** 1.6)
    att = np.minimum(1, t / 1.2)
    rel = np.minimum(1, (t[::-1]) / 1.2)
    return y * att * rel


def _pluck(f, n, sr, decay=4.0):
    t = np.arange(n) / sr
    y = sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (decay + k * 1.8)) / k for k in range(1, 6))
    return y * np.minimum(1, t * 400)


def _keys(f, n, sr):
    t = np.arange(n) / sr
    y = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 3)
    return y * np.exp(-t * 1.6) * np.minimum(1, t * 300)


def _place(buf, sig, start):
    end = min(len(buf), start + len(sig))
    if end > start:
        buf[start:end] += sig[:end - start]


def music_cycle(track, sr=SR_MUSIC, seed=3):
    rng = np.random.default_rng(seed)
    if track == "calm_pad":
        prog, bar = ["Am", "F", "C", "G"], 4.0
    elif track == "curious_plucks":
        prog, bar = ["C", "G", "Am", "F"], 2.4
    else:
        prog, bar = ["F", "C", "Dm", "Am"], 3.2
    cyc = int(sr * bar * len(prog) * 2)
    buf = np.zeros(cyc + sr * 3, dtype=np.float32)
    for rep in range(2):
        for ci, ch in enumerate(prog):
            start = int(sr * bar * (ci + rep * len(prog)))
            notes = [hz(n, 3 if i == 0 else 4) for i, n in enumerate(CHORDS[ch])]
            root = hz(CHORDS[ch][0], 2)
            if track == "calm_pad":
                L = int(sr * (bar + 1.2))
                for f in notes:
                    _place(buf, _pad_note(f, L, sr) * 0.10, start)
                _place(buf, _pad_note(root, L, sr) * 0.12, start)
            elif track == "curious_plucks":
                L = int(sr * (bar + 1.0))
                for f in notes:
                    _place(buf, _pad_note(f, L, sr) * 0.035, start)
                step = bar / 8
                pattern = [0, 1, 2, 1, 0, 2, 1, 2]
                for k, idx in enumerate(pattern):
                    f = notes[idx] * (2 if k in (3, 6) else 1)
                    _place(buf, _pluck(f, int(sr * 1.2), sr) * 0.16, start + int(sr * step * k))
                _place(buf, _pluck(root, int(sr * bar), sr, 1.5) * 0.25, start)
            else:
                L = int(sr * 2.5)
                for beat in (0, 2):
                    for f in notes:
                        _place(buf, _keys(f, L, sr) * 0.09, start + int(sr * bar / 4 * beat))
                scale = [hz(n, 5) for n in ("C", "D", "F", "G", "A")]
                for k in range(4):
                    if rng.random() < 0.7:
                        _place(buf, _keys(rng.choice(scale), int(sr * 1.5), sr) * 0.06,
                               start + int(sr * bar / 4 * k + sr * 0.1))
                _place(buf, _keys(root, int(sr * bar), sr) * 0.12, start)
    # wrap the tail back to the start so the loop is seamless
    tail = buf[cyc:]
    buf = buf[:cyc]
    buf[:len(tail)] += tail
    # gentle tone: soften highs
    kernel = np.ones(6) / 6
    buf = np.convolve(buf, kernel, mode="same")
    return (buf / (np.abs(buf).max() + 1e-9) * 0.7).astype(np.float32)


def make_music(track, seconds, out_path, sr=SR_MUSIC):
    cyc = music_cycle(track, sr)
    reps = int(np.ceil(seconds * sr / len(cyc))) + 1
    y = np.tile(cyc, reps)[:int(seconds * sr) + sr]
    _write(out_path, y, sr)
    return out_path
