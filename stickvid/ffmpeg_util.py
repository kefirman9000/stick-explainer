import os
import shutil
import subprocess
import sys
from functools import lru_cache

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@lru_cache(maxsize=1)
def ffmpeg_exe():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    local = os.path.join(here, "tools", "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    if os.path.isfile(local):
        return local
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError("ffmpeg not found. Close the app and double-click 'Start Stick Explainer.bat' again.")


def run_quiet(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError("ffmpeg failed:\n" + "\n".join(err[-12:]))
    return r


@lru_cache(maxsize=4)
def nvenc_available():
    try:
        run_quiet([ffmpeg_exe(), "-hide_banner", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                   "-c:v", "h264_nvenc", "-f", "null", "-"])
        return True
    except Exception:
        return False
