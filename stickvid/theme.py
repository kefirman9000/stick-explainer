"""Flat, modern ttk theme for Stick Explainer.

Built on ttk's "clam" engine (the only built-in theme that honours custom colours on every platform),
so the app looks the same on Windows, macOS and Linux instead of the dated Windows "vista" look.
"""
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

# ---- palette -------------------------------------------------------------------------------
BG = "#f4f5f9"          # window background
SURFACE = "#ffffff"     # inputs, lists, cards
HEADER = "#1e2235"      # top title bar
HEADER_FG = "#ffffff"
HEADER_MUTED = "#a9afc8"
BORDER = "#d9dce6"
BORDER_FOCUS = "#6c63ff"
TEXT = "#1f2430"
MUTED = "#6b7285"
ACCENT = "#6c63ff"
ACCENT_HOVER = "#5a51f0"
ACCENT_PRESSED = "#4a42d6"
ACCENT_SOFT = "#ecebff"
BTN = "#ffffff"
BTN_HOVER = "#eef0f6"
BTN_PRESSED = "#e2e5ee"
DISABLED = "#b4b8c5"
OK = "#1a9a4a"
OFF = "#9aa0b2"
DANGER = "#d64545"
DANGER_HOVER = "#c03838"
HEADER_HOVER = "#2c3149"
HEADER_PRESSED = "#363c58"
BORDER_HOVER = "#c5c9d6"
DANGER_BORDER = "#f0c4c4"
TROUGH = "#e3e5ee"
SCROLL = "#cfd3de"
SCROLL_HOVER = "#aeb3c2"
LOG_BG = "#151827"
SHEET_BG = "#e9ebf1"
DARK = False

DARK_PALETTE = dict(
    BG="#15171e", SURFACE="#1e2129", HEADER="#0d0f14", HEADER_FG="#f2f3f7", HEADER_MUTED="#8a90a6",
    BORDER="#2f3341", BORDER_FOCUS="#8b85ff", TEXT="#e7e9f0", MUTED="#9aa1b5", ACCENT="#7c75ff",
    ACCENT_HOVER="#8f89ff", ACCENT_PRESSED="#6b63f0", ACCENT_SOFT="#2b2950", BTN="#252935", BTN_HOVER="#2e3342",
    BTN_PRESSED="#383e50", DISABLED="#596073", OK="#3fcf72", OFF="#6c7286", DANGER="#ff6b6b",
    DANGER_HOVER="#ff5252", HEADER_HOVER="#1c1f28", HEADER_PRESSED="#262a36", BORDER_HOVER="#444a5c",
    DANGER_BORDER="#5a2e33", TROUGH="#2a2e3b", SCROLL="#3a3f4f", SCROLL_HOVER="#4d5367", LOG_BG="#0f1117",
    SHEET_BG="#101218")


def set_dark(on):
    """Switch the palette (call before apply(); widgets made before it keep their colours)."""
    global DARK
    if on and not DARK:
        globals().update(DARK_PALETTE)
        DARK = True

FAMILY = "Segoe UI" if sys.platform == "win32" else ("Helvetica Neue" if sys.platform == "darwin" else "DejaVu Sans")
MONO = "Consolas" if sys.platform == "win32" else ("Menlo" if sys.platform == "darwin" else "DejaVu Sans Mono")


def enable_dpi_awareness():
    """Call BEFORE creating the Tk root: stops Windows from bitmap-stretching (blurring) the whole UI."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def ui_scale(root):
    """Screen scale factor vs a standard 96-dpi display (1.0, 1.25, 1.5 …)."""
    try:
        return max(1.0, root.winfo_fpixels("1i") / 96.0)
    except Exception:
        return 1.0


def _flat(style, name, bg, border=None, **kw):
    border = border or bg
    style.configure(name, background=bg, bordercolor=border, lightcolor=bg, darkcolor=bg, **kw)


def apply(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        return style

    # default fonts for everything (tk + ttk)
    for name, size, weight in (("TkDefaultFont", 10, "normal"), ("TkTextFont", 10, "normal"),
                               ("TkMenuFont", 10, "normal"), ("TkHeadingFont", 10, "bold"),
                               ("TkCaptionFont", 11, "bold"), ("TkTooltipFont", 9, "normal")):
        try:
            tkfont.nametofont(name).configure(family=FAMILY, size=size, weight=weight)
        except tk.TclError:
            pass
    try:
        tkfont.nametofont("TkFixedFont").configure(family=MONO, size=10)
    except tk.TclError:
        pass

    root.configure(background=BG)

    # classic tk widgets (Text, Listbox, Toplevel, combobox drop-downs) via the option database
    for pat, val in (("*Toplevel.background", BG),
                     ("*Text.background", SURFACE), ("*Text.foreground", TEXT),
                     ("*Text.insertBackground", TEXT), ("*Text.selectBackground", ACCENT_SOFT),
                     ("*Text.selectForeground", TEXT), ("*Text.relief", "flat"),
                     ("*Text.borderWidth", 0), ("*Text.highlightThickness", 1),
                     ("*Text.highlightBackground", BORDER), ("*Text.highlightColor", BORDER_FOCUS),
                     ("*Text.padX", 8), ("*Text.padY", 6),
                     ("*Listbox.background", SURFACE), ("*Listbox.foreground", TEXT),
                     ("*Listbox.selectBackground", ACCENT), ("*Listbox.selectForeground", "#ffffff"),
                     ("*Listbox.relief", "flat"), ("*Listbox.borderWidth", 0),
                     ("*Listbox.highlightThickness", 1), ("*Listbox.highlightBackground", BORDER),
                     ("*Listbox.highlightColor", BORDER_FOCUS),
                     ("*TCombobox*Listbox.background", SURFACE), ("*TCombobox*Listbox.foreground", TEXT),
                     ("*TCombobox*Listbox.selectBackground", ACCENT),
                     ("*TCombobox*Listbox.selectForeground", "#ffffff"),
                     ("*TCombobox*Listbox.font", (FAMILY, 10)),
                     ("*Menu.background", SURFACE), ("*Menu.foreground", TEXT),
                     ("*Menu.activeBackground", ACCENT), ("*Menu.activeForeground", "#ffffff"),
                     ("*Menu.relief", "flat")):
        root.option_add(pat, val)

    style.configure(".", background=BG, foreground=TEXT, bordercolor=BORDER, lightcolor=BG, darkcolor=BG,
                    troughcolor=BTN_PRESSED, focuscolor=ACCENT, selectbackground=ACCENT,
                    selectforeground="#ffffff", insertcolor=TEXT, font=(FAMILY, 10))
    style.map(".", foreground=[("disabled", DISABLED)])

    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("H.TLabel", font=(FAMILY, 11, "bold"))
    style.configure("Title.TLabel", font=(FAMILY, 18, "bold"))
    style.configure("Sub.TLabel", font=(FAMILY, 10), foreground=MUTED)

    # header bar
    style.configure("Header.TFrame", background=HEADER)
    style.configure("Header.TLabel", background=HEADER, foreground=HEADER_FG, font=(FAMILY, 11))
    style.configure("Brand.TLabel", background=HEADER, foreground=HEADER_FG, font=(FAMILY, 14, "bold"))
    style.configure("HeaderMuted.TLabel", background=HEADER, foreground=HEADER_MUTED, font=(FAMILY, 10))
    _flat(style, "Header.TButton", HEADER, foreground=HEADER_FG, padding=(10, 5), relief="flat",
          focuscolor=HEADER)
    style.map("Header.TButton", background=[("pressed", HEADER_PRESSED), ("active", HEADER_HOVER)],
              lightcolor=[("pressed", HEADER_PRESSED), ("active", HEADER_HOVER)],
              darkcolor=[("pressed", HEADER_PRESSED), ("active", HEADER_HOVER)],
              bordercolor=[("pressed", HEADER_PRESSED), ("active", HEADER_HOVER)])

    # service strip / status bar
    style.configure("Strip.TFrame", background=SURFACE)
    style.configure("Strip.TLabel", background=SURFACE, foreground=TEXT)
    style.configure("StripMuted.TLabel", background=SURFACE, foreground=MUTED)
    style.configure("StripH.TLabel", background=SURFACE, foreground=TEXT, font=(FAMILY, 10, "bold"))
    style.configure("Strip.TSeparator", background=BORDER)

    # buttons
    _flat(style, "TButton", BTN, border=BORDER, foreground=TEXT, padding=(12, 6), relief="flat",
          anchor="center", focuscolor=BTN, focusthickness=0)
    style.map("TButton",
              background=[("disabled", BG), ("pressed", BTN_PRESSED), ("active", BTN_HOVER)],
              lightcolor=[("disabled", BG), ("pressed", BTN_PRESSED), ("active", BTN_HOVER)],
              darkcolor=[("disabled", BG), ("pressed", BTN_PRESSED), ("active", BTN_HOVER)],
              bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_HOVER)],
              foreground=[("disabled", DISABLED)])
    style.configure("Small.TButton", padding=(8, 3))
    for name, size, pad in (("Accent.TButton", 10, (14, 7)), ("Big.TButton", 11, (18, 9)),
                            ("Huge.TButton", 14, (28, 13))):
        _flat(style, name, ACCENT, foreground="#ffffff", padding=pad, font=(FAMILY, size, "bold"),
              relief="flat", focuscolor=ACCENT)
        style.map(name,
                  background=[("disabled", DISABLED), ("pressed", ACCENT_PRESSED), ("active", ACCENT_HOVER)],
                  lightcolor=[("disabled", DISABLED), ("pressed", ACCENT_PRESSED), ("active", ACCENT_HOVER)],
                  darkcolor=[("disabled", DISABLED), ("pressed", ACCENT_PRESSED), ("active", ACCENT_HOVER)],
                  bordercolor=[("disabled", DISABLED), ("pressed", ACCENT_PRESSED), ("active", ACCENT_HOVER)],
                  foreground=[("disabled", "#ffffff")])
    _flat(style, "Danger.TButton", SURFACE, border=DANGER_BORDER, foreground=DANGER, padding=(12, 6),
          relief="flat", focuscolor=SURFACE)
    style.map("Danger.TButton",
              background=[("pressed", DANGER_HOVER), ("active", DANGER)],
              lightcolor=[("pressed", DANGER_HOVER), ("active", DANGER)],
              darkcolor=[("pressed", DANGER_HOVER), ("active", DANGER)],
              bordercolor=[("active", DANGER)],
              foreground=[("active", "#ffffff"), ("pressed", "#ffffff")])

    # inputs
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(name, fieldbackground=SURFACE, background=SURFACE, foreground=TEXT,
                        bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE, padding=(6, 4),
                        arrowcolor=MUTED, insertcolor=TEXT, arrowsize=13)
        style.map(name,
                  bordercolor=[("focus", BORDER_FOCUS), ("hover", BORDER_HOVER)],
                  lightcolor=[("focus", SURFACE)], darkcolor=[("focus", SURFACE)],
                  fieldbackground=[("readonly", SURFACE), ("disabled", BG)],
                  background=[("readonly", SURFACE), ("active", SURFACE), ("pressed", SURFACE)],
                  foreground=[("disabled", DISABLED), ("readonly", TEXT)],
                  selectbackground=[("readonly", SURFACE), ("!focus", SURFACE)],
                  selectforeground=[("readonly", TEXT), ("!focus", TEXT)],
                  arrowcolor=[("active", ACCENT), ("disabled", DISABLED)])

    # check / radio
    for name in ("TCheckbutton", "TRadiobutton"):
        style.configure(name, background=BG, foreground=TEXT, indicatorbackground=SURFACE,
                        indicatorforeground=ACCENT, indicatormargin=(0, 0, 6, 0), upperbordercolor=BORDER,
                        lowerbordercolor=BORDER, focuscolor=BG, padding=(2, 2))
        style.map(name, background=[("active", BG)],
                  indicatorbackground=[("selected", ACCENT), ("pressed", ACCENT_SOFT), ("active", ACCENT_SOFT)],
                  indicatorforeground=[("selected", "#ffffff")],
                  upperbordercolor=[("selected", ACCENT), ("active", ACCENT)],
                  lowerbordercolor=[("selected", ACCENT), ("active", ACCENT)])

    # notebook (tabs)
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 6, 0, 0),
                    bordercolor=BORDER, lightcolor=BG, darkcolor=BG)
    style.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(16, 8),
                    font=(FAMILY, 10, "bold"), bordercolor=BG, lightcolor=BG, darkcolor=BG, focuscolor=BG)
    style.map("TNotebook.Tab",
              background=[("selected", SURFACE), ("active", BTN_HOVER)],
              foreground=[("selected", ACCENT), ("active", TEXT)],
              bordercolor=[("selected", BORDER)],
              lightcolor=[("selected", SURFACE)],
              expand=[("selected", (0, 2, 0, 0))])

    # group boxes -> soft cards
    style.configure("TLabelframe", background=BG, bordercolor=BORDER, lightcolor=BG, darkcolor=BG,
                    relief="solid", borderwidth=1, padding=10)
    style.configure("TLabelframe.Label", background=BG, foreground=ACCENT, font=(FAMILY, 10, "bold"))

    # progress, scale, scrollbars, separators
    style.configure("TProgressbar", background=ACCENT, troughcolor=TROUGH, bordercolor=TROUGH,
                    lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)
    style.configure("Horizontal.TProgressbar", thickness=8)
    style.configure("TScale", background=ACCENT, troughcolor=TROUGH, bordercolor=BG,
                    lightcolor=ACCENT, darkcolor=ACCENT, sliderthickness=16, sliderlength=16)
    style.map("TScale", background=[("active", ACCENT_HOVER)])
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar", background=SCROLL, troughcolor=BG, bordercolor=BG,
                        lightcolor=SCROLL, darkcolor=SCROLL, arrowcolor=MUTED, relief="flat",
                        gripcount=0, arrowsize=12)
        style.map(f"{orient}.TScrollbar", background=[("active", SCROLL_HOVER), ("pressed", ACCENT)],
                  lightcolor=[("active", SCROLL_HOVER)], darkcolor=[("active", SCROLL_HOVER)])
    style.configure("TSeparator", background=BORDER)

    # tables
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE, rowheight=26)
    style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=BG, foreground=MUTED, relief="flat",
                    font=(FAMILY, 10, "bold"), bordercolor=BORDER, lightcolor=BG, darkcolor=BG, padding=(6, 4))
    style.map("Treeview.Heading", background=[("active", BTN_HOVER)])
    return style
