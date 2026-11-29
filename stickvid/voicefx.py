"""Voice polish: a light studio chain for the narration, run by ffmpeg on each slide's voice.

Every preset: level matching (each line brought to the same speaking loudness, so hosts and engines match),
low rumble removed, harsh "s" sounds softened (de-esser), gentle compression so quiet and loud words even out,
and a limiter so nothing clips. The presets only differ in tone. The final mix still sets YouTube's loudness.
"""
import os
import shutil
import wave

import numpy as np

from .ffmpeg_util import ffmpeg_exe, run_quiet

PRESETS = {
    "off": "Off (voice as recorded)",
    "clean": "Clean — light touch (recommended)",
    "warm": "Warm — fuller, softer highs",
    "crisp": "Crisp — clearer, brighter",
    "radio": "Radio — punchy broadcast sound",
}

_CHAINS = {
    "clean": ["highpass=f=75", "deesser=i=0.35:m=0.5:f=0.5",
              "acompressor=threshold=0.125:ratio=2:attack=15:release=200:makeup=1.5"],
    "warm": ["highpass=f=70", "equalizer=f=180:t=q:w=1:g=2.5", "equalizer=f=3200:t=q:w=1.5:g=-1.5",
             "deesser=i=0.45:m=0.5:f=0.5", "acompressor=threshold=0.1:ratio=3:attack=12:release=180:makeup=2"],
    "crisp": ["highpass=f=95", "equalizer=f=260:t=q:w=1:g=-2", "equalizer=f=4500:t=q:w=1.2:g=2.5",
              "equalizer=f=10000:t=q:w=1:g=1.5", "deesser=i=0.5:m=0.5:f=0.5",
              "acompressor=threshold=0.1:ratio=3.5:attack=10:release=160:makeup=2"],
    "radio": ["highpass=f=120", "lowpass=f=9500", "equalizer=f=1800:t=q:w=1.2:g=2.5",
              "equalizer=f=200:t=q:w=1:g=1.5", "deesser=i=0.5:m=0.5:f=0.5",
              "acompressor=threshold=0.063:ratio=5:attack=6:release=120:makeup=3"],
}
TARGET_RMS_DB = -20.0  # speaking loudness every line is brought to before the chain


def chain(preset):
    return _CHAINS.get(preset, _CHAINS["clean"]) + ["alimiter=limit=0.93:attack=5:release=50:level=false"]


def speech_gain_db(path, target=TARGET_RMS_DB, max_db=9.0):
    """Gain (dB) that brings the spoken parts of a wav to the target loudness (pauses ignored)."""
    try:
        with wave.open(path, "rb") as w:
            if w.getsampwidth() != 2:
                return 0.0
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            if w.getnchannels() > 1:
                a = a.reshape(-1, w.getnchannels()).mean(axis=1)
            sr = w.getframerate()
    except Exception:
        return 0.0
    if a.size < sr // 10:
        return 0.0
    win = max(1, sr // 50)  # 20 ms frames
    n = a.size // win
    frames = a[: n * win].reshape(n, win)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    voiced = rms[rms > max(1e-4, rms.max() * 0.06)]
    if voiced.size == 0:
        return 0.0
    level = 20 * np.log10(np.sqrt((voiced ** 2).mean()))
    return float(np.clip(target - level, -max_db, max_db))


def polish(src, dst, preset="clean"):
    """Writes the polished voice to dst. Falls back to a plain copy if ffmpeg can't do it."""
    if preset in (None, "", "off"):
        shutil.copyfile(src, dst)
        return dst
    gain = speech_gain_db(src)
    af = ",".join([f"volume={gain:.2f}dB"] + chain(preset))
    tmp = dst + ".part.wav"
    try:
        run_quiet([ffmpeg_exe(), "-y", "-hide_banner", "-i", src, "-af", af, "-c:a", "pcm_s16le", tmp])
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 100:
            raise RuntimeError("no output")
        os.replace(tmp, dst)
    except Exception:
        if os.path.isfile(tmp):
            os.remove(tmp)
        shutil.copyfile(src, dst)
    return dst
