"""Font lookup. Prefers a hand-drawn looking font, falls back to anything readable."""
import os
from functools import lru_cache
from PIL import ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = os.path.join(os.path.dirname(HERE), "fonts")
WINFONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")

# name -> candidate files, in order of preference
FONT_FAMILIES = {
    "Hand (Segoe Print)": ["segoepr.ttf", "segoeprb.ttf"],
    "Comic (Comic Sans)": ["comic.ttf", "comicbd.ttf"],
    "Clean (Segoe UI)": ["segoeui.ttf", "segoeuib.ttf"],
    "Arial": ["arial.ttf", "arialbd.ttf"],
}
FALLBACKS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
FALLBACKS_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def _candidates(family, bold):
    files = FONT_FAMILIES.get(family, [])
    order = files[::-1] if bold else files
    paths = []
    for f in order:
        paths.append(os.path.join(BUNDLED, f))
        paths.append(os.path.join(WINFONTS, f))
    # any .ttf the user dropped into the fonts folder
    if os.path.isdir(BUNDLED):
        for f in sorted(os.listdir(BUNDLED)):
            if f.lower().endswith((".ttf", ".otf")):
                paths.append(os.path.join(BUNDLED, f))
    paths += FALLBACKS_BOLD if bold else FALLBACKS
    return paths


@lru_cache(maxsize=256)
def get_font(size, family="Hand (Segoe Print)", bold=False):
    size = max(6, int(size))
    for p in _candidates(family, bold):
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def family_names():
    return list(FONT_FAMILIES.keys())
