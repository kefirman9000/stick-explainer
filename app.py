"""Stick Explainer — long informational videos with stick figure slides.

Topic -> Ollama script -> stick figure slides -> natural narration -> MP4 + subtitles + chapters.
"""
import copy
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import traceback
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser

from PIL import Image, ImageTk

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

from stickvid import net  # noqa: E402

net.use_system_certificates()  # trust Windows' certificates too (antivirus HTTPS scanning)
from stickvid import theme  # noqa: E402
from stickvid import analytics, selftest, script_gen, services, sfx, sources, tts, updater, youtube  # noqa: E402
from stickvid.pipeline import DEFAULTS, render_project, slugify, Cancelled, fmt_ts, style_from  # noqa: E402
from stickvid.slide import render_slide, THEMES, DEFAULT_LOOKS  # noqa: E402
from stickvid.fonts import family_names  # noqa: E402
from stickvid.stickfig import POSES, PROPS, EXPRESSIONS, ACCESSORIES  # noqa: E402

SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")
PROJECTS_DIR = os.path.join(APP_DIR, "projects")
APP_DEFAULTS = dict(DEFAULTS)
APP_DEFAULTS.update({
    "ollama_url": "http://localhost:11434", "ollama_model": "", "minutes": 10, "audience": "curious adults",
    "tone": "friendly, clear, a little funny", "github_repo": "kefirman9000/stick-explainer",
    "github_branch": "main", "last_project": "", "check_updates_on_start": True,
})
TONES = ["friendly, clear, a little funny", "calm and authoritative documentary", "energetic YouTuber",
         "serious and academic", "storytelling, suspenseful", "simple, for kids"]
SCENE_HELP = (f"Poses: {', '.join(POSES)}\nExpressions: {', '.join(EXPRESSIONS)}\n"
              f"Props: board, text, sign, {', '.join(sorted(PROPS))}\n"
              "Positions: far_left, left, center_left, center, center_right, right, far_right\n"
              "Figure extras: holding, above, say, think, facing (left/right)")


def load_settings():
    s = copy.deepcopy(APP_DEFAULTS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    if not s.get("_review_on_v130"):  # v1.0.30: approving pictures is on by default
        s["review_pictures"] = True
        s["_review_on_v130"] = True
    if not s.get("_zoom_off_v119"):  # v1.0.19: the camera zoom is off by default (it can still be turned on)
        s["camera_moves"] = False
        s["slow_zoom"] = False
        s["_zoom_off_v119"] = True
    return s


def play_wav(path):
    if sys.platform == "win32":
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    elif sys.platform == "darwin":
        subprocess.Popen(["afplay", path])
    else:
        subprocess.Popen(["xdg-open", path])


def stop_sound():
    if sys.platform == "win32":
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)


def open_path(path):
    if sys.platform == "win32":
        os.startfile(path)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class App(tk.Tk):
    def __init__(self):
        theme.enable_dpi_awareness()
        super().__init__()
        self.title("Stick Explainer")
        k = theme.ui_scale(self)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(int(1280 * k), sw - 40), min(int(840 * k), sh - 80)
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
        self.minsize(min(int(1050 * k), sw - 40), min(int(680 * k), sh - 80))
        self.s = load_settings()
        self.project = None
        self.project_dir = None
        self.sel = None
        self.q = queue.Queue()
        self.busy = False
        self.cancel_flag = threading.Event()
        self._preview_img = None
        self.voice_map = {}  # label -> id

        theme.set_dark(bool(self.s.get("dark_mode")))
        theme.apply(self)

        self.ollama_svc = services.OllamaService(self.s.get("ollama_url", "http://localhost:11434"))
        self.comfy_svc = services.ComfyService(self.s.get("comfy_url", "http://127.0.0.1:8188"),
                                               self.s.get("comfy_dir", ""))
        self.yt = None
        self.last_result = None
        self.batch_running = False
        self._build_toolbar()
        self._build_services_bar()
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=14, pady=(4, 0))
        self._build_script_tab()
        self._build_easy_tab()
        self.nb.insert(0, self.tab_easy)
        self.nb.select(self.tab_easy)
        self._build_slides_tab()
        self._build_voice_tab()
        self._build_look_tab()
        self._build_render_tab()
        self._build_batch_tab()
        self._build_channel_tab()
        self.status = tk.StringVar(value="Ready")
        bar = ttk.Frame(self, style="Strip.TFrame", padding=(14, 6))
        bar.pack(fill="x", side="bottom", before=self.nb)
        self.pbar = ttk.Progressbar(bar, length=260, mode="determinate", maximum=1000)
        self.pbar.pack(side="right", pady=2)
        ttk.Label(bar, textvariable=self.status, style="StripMuted.TLabel").pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._poll)
        if self.s.get("last_project") and os.path.isfile(self.s["last_project"]):
            try:
                self.load_project(self.s["last_project"])
            except Exception:
                pass
        if self.s.get("check_updates_on_start"):
            self.after(1500, lambda: self.check_updates(quiet=True))
        self.after(400, self.refresh_models)
        self._status_loop()
        if not self.s.get("selftest_offered"):
            self.after(2500, self._offer_selftest)

    # ------------------------------------------------------------ helpers
    def _px(self, n):
        return int(n * theme.ui_scale(self))

    def _scaled(self, w, h):
        k = theme.ui_scale(self)
        return f"{min(int(w * k), self.winfo_screenwidth() - 40)}x{min(int(h * k), self.winfo_screenheight() - 80)}"

    def save_settings(self):
        self._collect_settings()
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.s, f, indent=2)
        except OSError as e:
            self.log(f"Couldn't save settings: {e}")

    def log(self, msg):
        self.q.put(("log", str(msg)))

    def progress(self, frac, msg=None):
        self.q.put(("progress", (frac, msg)))

    def run_bg(self, label, fn, done=None, quiet=False):
        if self.busy:
            if quiet:
                return
            messagebox.showinfo("Busy", "Something is already running. Stop it first or wait.")
            return
        self.busy = True
        self.cancel_flag.clear()
        self.status.set(label + "…")
        self.pbar["value"] = 0

        def work():
            try:
                res = fn()
                self.q.put(("done", (done, res)))
            except Cancelled:
                self.q.put(("log", "Stopped."))
                self.q.put(("done", (None, None)))
            except Exception as e:
                if "Cancelled" in str(e):
                    self.q.put(("log", "Stopped."))
                else:
                    self.q.put(("log", "ERROR: " + str(e)))
                    self.q.put(("log", traceback.format_exc(limit=3)))
                    self.q.put(("error", str(e)))
                self.q.put(("done", (None, None)))

        threading.Thread(target=work, daemon=True).start()

    def run_side(self, fn, done=None):
        """Run something small in the background without blocking other jobs (start/stop buttons)."""
        def work():
            try:
                res = fn()
                if done:
                    self.q.put(("call", lambda: done(res)))
            except Exception as e:
                self.q.put(("log", "ERROR: " + str(e)))
                self.q.put(("error", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _status_loop(self):
        def check():
            o = self.ollama_svc.running()
            c = self.comfy_svc.running()
            loaded = self.ollama_svc.loaded_models() if o else []
            return o, c, loaded

        def show(r):
            o, c, loaded = r
            self._ollama_up, self._comfy_up = o, c
            self.ollama_dot.configure(text="● running" + (f" · {loaded[0]}" if loaded else "") if o
                                      else "○ stopped", foreground=theme.OK if o else theme.OFF)
            self.comfy_dot.configure(text="● running" if c else "○ stopped",
                                     foreground=theme.OK if c else theme.OFF)
            self.ollama_btn.configure(text="■ Stop" if o else "▶ Start")
            self.comfy_btn.configure(text="■ Stop" if c else "▶ Start")
            self.after(4000, self._status_loop)
        self.run_side(check, show)

    def _build_services_bar(self):
        sb = ttk.Frame(self, style="Strip.TFrame", padding=(14, 6))
        sb.pack(fill="x")
        ttk.Separator(self).pack(fill="x")
        self._ollama_up = self._comfy_up = False

        def svc(label, dot_w, toggle, free):
            ttk.Label(sb, text=label, style="StripH.TLabel").pack(side="left")
            dot = ttk.Label(sb, text="…", width=dot_w, style="Strip.TLabel")
            dot.pack(side="left", padx=(6, 4))
            btn = ttk.Button(sb, text="▶ Start", style="Small.TButton", width=8, command=toggle)
            btn.pack(side="left")
            ttk.Button(sb, text="Free GPU", style="Small.TButton", command=free).pack(side="left", padx=(4, 0))
            ttk.Separator(sb, orient="vertical", style="Strip.TSeparator").pack(side="left", fill="y", padx=16)
            return dot, btn

        self.ollama_dot, self.ollama_btn = svc(
            "Ollama  (AI writer)", 22,
            lambda: self.run_side(lambda: (self.ollama_svc.stop if self._ollama_up else self.ollama_svc.start)(self.log)),
            lambda: self.run_side(lambda: self.ollama_svc.free_vram(self.log)))
        self.comfy_dot, self.comfy_btn = svc(
            "ComfyUI", 11,
            lambda: self.run_side(lambda: self.comfy_svc.stop(self.log)) if self._comfy_up else self.start_comfy(),
            lambda: self.run_side(lambda: self.comfy_svc.free_vram(self.log)))
        ttk.Button(sb, text="🔇 Stop sound", style="Small.TButton", command=stop_sound).pack(side="left")
        ttk.Button(sb, text="⏹ Stop current job", style="Danger.TButton", command=self.stop).pack(side="right")

    def start_comfy(self):
        if hasattr(self, "comfy_dir"):
            self.comfy_svc.folder = self.comfy_dir.get().strip()
        if not self.comfy_svc.folder:
            d = filedialog.askdirectory(title="Where is ComfyUI? (the folder with run_nvidia_gpu.bat or main.py)")
            if not d:
                return
            self.comfy_svc.folder = d
            if hasattr(self, "comfy_dir"):
                self.comfy_dir.set(d)
        self.run_side(lambda: self.comfy_svc.start(self.log))

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.logbox.configure(state="normal")
                    self.logbox.insert("end", val + "\n")
                    self.logbox.see("end")
                    self.logbox.configure(state="disabled")
                    self.status.set(val.splitlines()[0][:120] if val else "")
                elif kind == "progress":
                    frac, msg = val
                    self.pbar["value"] = int(max(0, min(1, frac)) * 1000)
                    if msg:
                        self.status.set(msg)
                elif kind == "error":
                    messagebox.showerror("Stick Explainer", val[:800])
                elif kind == "done":
                    self.busy = False
                    cb, res = val
                    if cb:
                        cb(res)
                    if self.status.get().endswith("…"):
                        self.status.set("Ready")
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def stop(self):
        self.cancel_flag.set()
        self.log("Stopping after the current step…")

    def on_close(self):
        self.save_settings()
        if self.project:
            self.save_project(quiet=True)
        self.destroy()

    def _build_toolbar(self):
        tb = ttk.Frame(self, style="Header.TFrame", padding=(14, 8))
        tb.pack(fill="x")
        ttk.Label(tb, text="🎬  Stick Explainer", style="Brand.TLabel").pack(side="left", padx=(0, 18))
        for txt, cmd in (("New", self.new_project), ("Open…", self.open_project), ("Save", self.save_project),
                         ("Load sample", self.load_sample)):
            ttk.Button(tb, text=txt, style="Header.TButton", command=cmd).pack(side="left", padx=1)
        self.title_var = tk.StringVar(value="(no project)")
        ttk.Label(tb, textvariable=self.title_var, style="HeaderMuted.TLabel").pack(side="left", padx=18)
        ttk.Button(tb, text="⟳ Update", style="Header.TButton", command=self.check_updates).pack(side="right")
        ttk.Button(tb, text="🗂 Storyboard", style="Header.TButton", command=self.open_storyboard).pack(
            side="right", padx=4)
        ttk.Button(tb, text="📝 Description", style="Header.TButton", command=self.open_description).pack(
            side="right", padx=4)
        ttk.Button(tb, text="☀ Light" if theme.DARK else "🌙 Dark", style="Header.TButton",
                   command=self.toggle_dark).pack(side="right", padx=4)
        ttk.Button(tb, text="🩺 Check my setup", style="Header.TButton", command=self.open_selftest).pack(
            side="right", padx=4)
        ver = updater.local_version().get("commit", "")[:7]
        ttk.Label(tb, text=f"v {ver or 'dev'}", style="HeaderMuted.TLabel").pack(side="right", padx=10)

    # ------------------------------------------------------------ tab 0: easy
    EASY_VOICES = {
        "Heart — woman, American": "kokoro:af_heart", "Michael — man, American": "kokoro:am_michael",
        "Emma — woman, British": "kokoro:bf_emma", "George — man, British": "kokoro:bm_george",
        "Bella — woman, American": "kokoro:af_bella", "Fenrir — man, American": "kokoro:am_fenrir",
        "Nicole — woman, American (soft)": "kokoro:af_nicole", "Puck — man, American (playful)": "kokoro:am_puck",
        "Lily — woman, British": "kokoro:bf_lily", "Fable — man, British (storyteller)": "kokoro:bm_fable",
        "Aoede — woman, American": "kokoro:af_aoede", "Adam — man, American (deep)": "kokoro:am_adam",
    }
    EASY_PARTNER = {"kokoro:af_heart": "kokoro:am_michael", "kokoro:am_michael": "kokoro:af_heart",
                    "kokoro:bf_emma": "kokoro:bm_george", "kokoro:bm_george": "kokoro:bf_emma",
                    "kokoro:af_bella": "kokoro:am_fenrir", "kokoro:am_fenrir": "kokoro:af_bella",
                    "kokoro:af_nicole": "kokoro:am_puck", "kokoro:am_puck": "kokoro:af_nicole",
                    "kokoro:bf_lily": "kokoro:bm_fable", "kokoro:bm_fable": "kokoro:bf_lily",
                    "kokoro:af_aoede": "kokoro:am_adam", "kokoro:am_adam": "kokoro:af_aoede"}

    def _build_easy_tab(self):
        f = ttk.Frame(self.nb, padding=(28, 22))
        self.nb.add(f, text="★  Easy")
        self.tab_easy = f
        ttk.Label(f, text="What should the video be about?", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text="Type a topic  ·  or paste a Wikipedia link  ·  or paste a whole article. "
                          "The app figures out which one it is.",
                  style="Sub.TLabel").pack(anchor="w", pady=(2, 10))
        self.easy_text = tk.Text(f, height=7, wrap="word", font=(theme.FAMILY, 12), undo=True, padx=12, pady=10)
        self.easy_text.pack(fill="x")
        ir = ttk.Frame(f)
        ir.pack(fill="x", pady=6)
        ttk.Button(ir, text="🎲  Give me an idea", command=self.easy_idea).pack(side="left")
        ttk.Button(ir, text="💡 Suggest topics", command=self.suggest_related).pack(side="left", padx=(6, 0))
        ttk.Button(ir, text="Clear", command=lambda: self.easy_text.delete("1.0", "end")).pack(side="left",
                                                                                              padx=6)
        self.easy_kind = tk.StringVar(value="")
        ttk.Label(ir, textvariable=self.easy_kind, foreground=theme.OK).pack(side="left", padx=12)
        self.easy_text.bind("<KeyRelease>", lambda e: self._easy_detect())
        self.easy_text.bind("<<Paste>>", lambda e: self.after(50, self._easy_detect))

        o = ttk.Frame(f)
        o.pack(fill="x", pady=12)
        big = (theme.FAMILY, 11)
        ttk.Label(o, text="How long?", font=big).grid(row=0, column=0, sticky="w", padx=(0, 8))
        m0 = int(self.s.get("minutes", 10) or 0)
        self.easy_len = tk.StringVar(value=f"{m0} minutes" if m0 else self.AUTO_LEN)
        ttk.Combobox(o, textvariable=self.easy_len, state="readonly", width=20, font=big,
                     values=[self.AUTO_LEN] + [f"{m} minutes" for m in (3, 5, 10, 15, 20, 30, 45, 60)]).grid(
            row=0, column=1, sticky="w")
        self._sync_length()
        ttk.Label(o, text="Who talks?", font=big).grid(row=0, column=2, sticky="w", padx=(30, 8))
        self.easy_fmt = tk.StringVar(value="One narrator")
        ttk.Combobox(o, textvariable=self.easy_fmt, state="readonly", width=16, font=big,
                     values=["One narrator", "Two hosts chatting", "Three hosts (panel)"]).grid(row=0, column=3,
                                                                                            sticky="w")
        ttk.Label(o, text="Voice", font=big).grid(row=0, column=4, sticky="w", padx=(30, 8))
        self.easy_voice = tk.StringVar(value=self.s.get("easy_voice") or next(iter(self.EASY_VOICES)))
        self.easy_vfilter = tk.StringVar(value=self.s.get("easy_voice_filter", "Best picks"))
        self.easy_voice_box = ttk.Combobox(o, textvariable=self.easy_voice, state="readonly", width=34, font=big,
                                           values=self._easy_voice_names(), height=20,
                                           postcommand=lambda: self.easy_voice_box.configure(
                                               values=self._easy_voice_names()))
        self.easy_voice_box.grid(row=0, column=5, sticky="w")
        if self.easy_voice.get() not in self.EASY_VOICES and self.easy_voice.get() != self.SIGNATURE \
                and not self.s.get("easy_voice_id"):
            self.easy_voice.set(next(iter(self.EASY_VOICES)))
        ttk.Button(o, text="▶", width=3, command=lambda: self._speak(
            "Hi! This is how I'll sound in your video.", self._easy_voice_id())).grid(row=0, column=6, padx=6)

        o2 = ttk.Frame(f)
        o2.pack(fill="x", pady=(0, 6))
        ttk.Label(o2, text="Language", font=big).pack(side="left", padx=(0, 8))
        lang_box = ttk.Combobox(o2, textvariable=self.lang_var, state="readonly", width=12, font=big,
                                values=list(tts.LANGUAGE_VOICES))
        lang_box.pack(side="left")
        lang_box.bind("<<ComboboxSelected>>", lambda e: self._lang_changed())
        self._build_easy_voices(f, big)
        o3 = ttk.Frame(f)
        o3.pack(fill="x", pady=(6, 2))
        ttk.Label(o3, text="Script", font=big, width=7).pack(side="left")
        ttk.Checkbutton(o3, text="Fact-check it", variable=self.fc_on).pack(side="left", padx=(4, 0))
        ttk.Checkbutton(o3, text="Check the outline first", variable=self.review_on).pack(side="left",
                                                                                           padx=(16, 0))
        self.vn_on = tk.BooleanVar(value=self.s.get("verify_numbers", True))
        ttk.Checkbutton(o3, text="Honest charts", variable=self.vn_on).pack(side="left", padx=(16, 0))
        self.oq_on = tk.BooleanVar(value=self.s.get("open_question", False))
        ttk.Checkbutton(o3, text="Start with a question", variable=self.oq_on).pack(side="left", padx=(16, 0))
        self.nf_on = tk.BooleanVar(value=self.s.get("no_filler", True))
        ttk.Checkbutton(o3, text="No “stay tuned” filler", variable=self.nf_on).pack(side="left", padx=(16, 0))
        self._build_easy_more(f)
        o4 = ttk.Frame(f)
        o4.pack(fill="x", pady=(2, 6))
        ttk.Label(o4, text="Video", font=big, width=7).pack(side="left")
        self.cs_on = tk.BooleanVar(value=self.s.get("check_slides", False))
        ttk.Checkbutton(o4, text="Check the slides first", variable=self.cs_on).pack(side="left", padx=(4, 0))
        self.ac_on = tk.BooleanVar(value=self.s.get("animate_charts", True))
        ttk.Checkbutton(o4, text="Animate charts", variable=self.ac_on).pack(side="left", padx=(16, 0))
        self.burn_on = tk.BooleanVar(value=self.s.get("burn_subtitles", False))  # shared with the Render tab
        ttk.Checkbutton(o4, text="Captions on the video", variable=self.burn_on).pack(side="left", padx=(16, 0))
        self.easy_thumb = tk.BooleanVar(value=self.s.get("make_thumbnail", True))
        self.extras_on = tk.BooleanVar(value=self.s.get("make_shorts", True))  # Shorts
        ttk.Checkbutton(o4, text="Thumbnail", variable=self.easy_thumb).pack(side="left", padx=(16, 0))
        ttk.Checkbutton(o4, text="3 Shorts", variable=self.extras_on).pack(side="left", padx=(16, 0))
        # same switches as the Render tab, kept in step both ways
        self.easy_thumb.trace_add("write", lambda *a: hasattr(self, "thumb_on") and
                                  self.thumb_on.get() != self.easy_thumb.get() and self.thumb_on.set(self.easy_thumb.get()))
        self.extras_on.trace_add("write", lambda *a: hasattr(self, "shorts_on") and
                                 self.shorts_on.get() != self.extras_on.get() and self.shorts_on.set(self.extras_on.get()))
        ttk.Label(o2, text="Upload to YouTube", font=big).pack(side="left", padx=(24, 8))
        self.auto_up = tk.StringVar(value=self.s.get("auto_upload", "Don't upload"))
        ttk.Combobox(o2, textvariable=self.auto_up, state="readonly", width=16, font=big,
                     values=["Don't upload", "private", "unlisted", "public", "scheduled"]).pack(side="left")

        b = ttk.Frame(f)
        b.pack(fill="x", pady=10)
        ttk.Button(b, text="🎬  Make my video", style="Huge.TButton", command=self.easy_make).pack(side="left")
        ttk.Button(b, text="＋ Add to queue", command=self.easy_queue).pack(side="left", padx=(12, 0))
        ttk.Button(b, text="Stop", style="Danger.TButton", command=self.stop).pack(side="left", padx=12)
        self.queue_var = tk.StringVar(value="")
        ql = ttk.Label(b, textvariable=self.queue_var, foreground=theme.MUTED, cursor="hand2")
        ql.pack(side="left", padx=6)
        ql.bind("<Button-1>", lambda e: self.nb.select(self.tab_batch))
        self.easy_open = ttk.Button(b, text="📂  Open my video", command=self.open_output)
        self.easy_desc = ttk.Button(b, text="📝  YouTube description", command=self.open_description)
        self.easy_desc.pack(side="left", padx=(10, 0))
        self.easy_step = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.easy_step, font=(theme.FAMILY, 12)).pack(anchor="w", pady=(4, 4))
        self.easy_bar = ttk.Progressbar(f, mode="determinate", maximum=1000)
        self.easy_bar.pack(fill="x")
        self.related_frame = ttk.Frame(f)
        self.related_frame.pack(fill="x", pady=(10, 0))
        ttk.Label(f, text="That's it. The other tabs are optional, for editing slides, more voices and looks.\n"
                          "The first video takes longer: the AI writer and the voice download once.",
                  style="Sub.TLabel").pack(anchor="w", pady=(16, 0))

    def _sync_length(self):
        """The Easy tab's length and the Script tab's are the same setting: keep them in step."""
        if not hasattr(self, "auto_len_on"):
            return

        def from_easy(*a):
            m = self._len_minutes()
            if self.auto_len_on.get() != (m == 0):
                self.auto_len_on.set(m == 0)
            if m and self.min_var.get() != m:
                self.min_var.set(m)
            self._len_auto_toggle()

        def from_script(*a):
            try:
                m = 0 if self.auto_len_on.get() else int(self.min_var.get() or 10)
            except (tk.TclError, ValueError):
                return
            want = self.AUTO_LEN if m == 0 else f"{m} minutes"
            if self.easy_len.get() != want:
                self.easy_len.set(want)
        self.easy_len.trace_add("write", from_easy)
        self.auto_len_on.trace_add("write", from_script)
        self.min_var.trace_add("write", from_script)
        from_easy()

    AUTO_LEN = "Auto (natural length)"

    def _len_minutes(self):
        """Minutes chosen on the Easy tab; 0 = Auto."""
        v = self.easy_len.get()
        return 0 if v == self.AUTO_LEN or not v[:1].isdigit() else int(v.split()[0])

    EASY_FILTERS = ["Best picks", "Women", "Men", "English (US)", "English (UK)", "Other languages",
                    "Premium & cloned", "All"]
    AUTO_VOICE = "Auto (a voice that goes well with the first)"

    def _build_easy_voices(self, f, big):
        """Voice row on the Easy tab: which voices to list, reading style, speed, and the 2nd/3rd host's voice."""
        ov = ttk.Frame(f)
        ov.pack(fill="x", pady=(6, 0))
        ttk.Label(ov, text="Voices", font=big, width=7).pack(side="left")
        ttk.Label(ov, text="List").pack(side="left", padx=(4, 4))
        fb = ttk.Combobox(ov, textvariable=self.easy_vfilter, values=self.EASY_FILTERS, state="readonly", width=16)
        fb.pack(side="left")

        def filter_changed(e=None):
            names = self._easy_voice_names()
            self.easy_voice_box.configure(values=names)
            for box in self.easy_host_boxes:
                box.configure(values=[self.AUTO_VOICE] + [n for n in names if n != self.SIGNATURE])
            self.easy_kind.set(f"{len(names)} voice(s) in the Voice list — pick one, then ▶ to hear it" if names else
                               "No voices of that kind yet — premium voices and your cloned voice are set up "
                               "in the Voice tab")
        fb.bind("<<ComboboxSelected>>", filter_changed)
        self.style_names = {k: d["name"] for k, d in tts.STYLES.items()}
        if not hasattr(self, "style_var"):
            self.style_var = tk.StringVar(value=self.style_names.get(self.s.get("voice_style", "natural"), "Natural"))
        ttk.Label(ov, text="Reading style").pack(side="left", padx=(18, 4))
        ttk.Combobox(ov, textvariable=self.style_var, values=list(self.style_names.values()), state="readonly",
                     width=16).pack(side="left")
        if not hasattr(self, "speed_var"):
            self.speed_var = tk.DoubleVar(value=float(self.s.get("tts_speed", 1.0)))
        ttk.Label(ov, text="Speed").pack(side="left", padx=(18, 4))
        ttk.Scale(ov, from_=0.75, to=1.5, variable=self.speed_var, length=130).pack(side="left")
        spl = ttk.Label(ov, width=6)
        spl.pack(side="left", padx=4)
        self.speed_var.trace_add("write", lambda *a: spl.configure(text=f"{self.speed_var.get():.2f}×"))
        spl.configure(text=f"{self.speed_var.get():.2f}×")

        oh = ttk.Frame(f)
        oh.pack(fill="x", pady=(4, 0))
        ttk.Label(oh, text="", width=7).pack(side="left")
        self.easy_host_vars, self.easy_host_boxes = [], []
        for k, (txt, key) in enumerate([("2nd host", "easy_voice2"), ("3rd host", "easy_voice3")]):
            ttk.Label(oh, text=txt).pack(side="left", padx=(4 if k == 0 else 18, 4))
            v = tk.StringVar(value=self.s.get(key) or self.AUTO_VOICE)
            box = ttk.Combobox(oh, textvariable=v, state="readonly", width=30, height=20,
                               values=[self.AUTO_VOICE] + list(self.EASY_VOICES))
            box.configure(postcommand=lambda b=box: b.configure(
                values=[self.AUTO_VOICE] + [n for n in self._easy_voice_names() if n != self.SIGNATURE]))
            box.pack(side="left")
            ttk.Button(oh, text="▶", width=3, command=lambda v=v: self._speak(
                "And I'm the other voice in your video.", self._easy_name_to_id(v.get())
                or self._easy_partner(self._easy_voice_id()))).pack(side="left", padx=(4, 0))
            self.easy_host_vars.append(v)
            self.easy_host_boxes.append(box)
        ttk.Label(oh, text="  (used with two or three hosts)", foreground=theme.MUTED).pack(side="left")

        def fmt_changed(*a):
            n = 3 if self.easy_fmt.get().startswith("Three") else 2 if self.easy_fmt.get().startswith("Two") else 1
            for k, box in enumerate(self.easy_host_boxes):
                box.configure(state="readonly" if n >= k + 2 else "disabled")
        self.easy_fmt.trace_add("write", fmt_changed)
        fmt_changed()

    def _easy_name_to_id(self, name):
        """Voice id for a name in the Easy lists ('' for Auto)."""
        if not name or name == self.AUTO_VOICE:
            return ""
        if name == self.SIGNATURE and self.s.get("voice_blend"):
            return "kokoro:" + self.s["voice_blend"]
        return self.EASY_VOICES.get(name) or self.voice_map.get(name, "")

    def _easy_partner(self, v1):
        base = tts.parse_blend(v1.split(":", 1)[1])[0] if v1.startswith("kokoro:") else ""
        return self.EASY_PARTNER.get(v1) or ("kokoro:am_michael" if base[1:2] == "f" else "kokoro:af_heart")

    def _music_choices(self):
        from stickvid import studiolab
        ch = {"No music": ""}
        ch["🎹 Studio Lab · Auto (fits the topic)"] = "studiolab:auto"
        ch.update({f"🎹 Studio Lab · {v[0]}": "studiolab:" + k for k, v in studiolab.PRESETS.items()})
        ch.update({label: "builtin:" + k for k, label in sfx.MUSIC_TRACKS.items()})
        return ch

    def _build_easy_more(self, f):
        """'More options' on the Easy tab. Its switches are the same ones the other tabs use."""
        holder = ttk.Frame(f)
        holder.pack(fill="x")
        more = ttk.Frame(f, padding=(0, 4, 0, 4))
        btn = ttk.Button(holder, text="More options ▾", style="Small.TButton")
        btn.pack(anchor="w", pady=(2, 2))

        state = {"open": False}

        def toggle():
            state["open"] = not state["open"]
            if state["open"]:
                more.pack(fill="x", after=holder)
            else:
                more.pack_forget()
            btn.configure(text="Fewer options ▴" if state["open"] else "More options ▾")
            self.s["easy_more_open"] = state["open"]
        btn.configure(command=toggle)

        g = ttk.Frame(more)
        g.pack(fill="x")

        def lab(text, row, col):
            ttk.Label(g, text=text).grid(row=row, column=col, sticky="w", padx=(0 if col == 0 else 24, 8), pady=3)
        lab("Audience", 0, 0)
        ttk.Combobox(g, textvariable=self.aud_var, width=22, values=[
            "curious adults", "complete beginners", "teenagers", "kids (8-12)", "students", "experts",
            "busy professionals"]).grid(row=0, column=1, sticky="w")
        lab("Tone", 0, 2)
        ttk.Combobox(g, textvariable=self.tone_var, values=TONES, width=30).grid(row=0, column=3, sticky="w")
        self.style_names = {k: d["name"] for k, d in tts.STYLES.items()}
        if not hasattr(self, "style_var"):
            self.style_var = tk.StringVar(value=self.style_names.get(self.s.get("voice_style", "natural"), "Natural"))
        lab("Reading style", 1, 0)
        ttk.Combobox(g, textvariable=self.style_var, values=list(self.style_names.values()), state="readonly",
                     width=22).grid(row=1, column=1, sticky="w")
        if not hasattr(self, "speed_var"):
            self.speed_var = tk.DoubleVar(value=float(self.s.get("tts_speed", 1.0)))
        lab("Speaking speed", 1, 2)
        spf = ttk.Frame(g)
        spf.grid(row=1, column=3, sticky="w")
        ttk.Scale(spf, from_=0.75, to=1.5, variable=self.speed_var, length=180).pack(side="left")
        sl = ttk.Label(spf, width=6)
        sl.pack(side="left", padx=6)
        self.speed_var.trace_add("write", lambda *a: sl.configure(text=f"{self.speed_var.get():.2f}×"))
        sl.configure(text=f"{self.speed_var.get():.2f}×")
        self._voice_sound_vars()
        vs = ttk.Frame(g)
        vs.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(vs, text="Voice polish").pack(side="left", padx=(0, 8))
        ttk.Combobox(vs, textvariable=self.polish_var, values=list(self.POLISH), state="readonly", width=30).pack(
            side="left")
        ttk.Checkbutton(vs, text="Smart pacing", variable=self.pace_var).pack(side="left", padx=(16, 0))
        ttk.Checkbutton(vs, text="Check pronunciation (listens back; install it in the Voice tab)",
                        variable=self.pronchk_var).pack(side="left", padx=(16, 0))
        self.theme_var = tk.StringVar(value=self.s["theme"])
        lab("Look", 2, 0)
        ttk.Combobox(g, textvariable=self.theme_var, values=list(THEMES), state="readonly", width=22).grid(
            row=2, column=1, sticky="w")
        self.music_choices = self._music_choices()
        mp = self.s.get("music_path", "")
        self.music_label = tk.StringVar(value=next((l for l, v in self.music_choices.items() if v == mp),
                                                   mp or "No music"))
        lab("Background music", 2, 2)
        ttk.Combobox(g, textvariable=self.music_label, values=list(self.music_choices), width=30).grid(
            row=2, column=3, sticky="w")
        self.pics_on = tk.BooleanVar(value=self.s.get("real_pictures", True))
        self.wiki_on = tk.BooleanVar(value=self.s.get("wiki_images", True))
        self.anim_on = tk.BooleanVar(value=self.s.get("animate", True))
        self.cam_on = tk.BooleanVar(value=self.s.get("camera_moves", False))
        chk = ttk.Frame(g)
        chk.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Checkbutton(chk, text="Real photos (free licenses)", variable=self.pics_on).pack(side="left")
        ttk.Checkbutton(chk, text="Pictures from the Wikipedia article", variable=self.wiki_on).pack(side="left",
                                                                                               padx=(16, 0))
        self.lots_on = tk.BooleanVar(value=self.s.get("picture_amount", "some") == "lots")
        ttk.Checkbutton(chk, text="Lots of pictures", variable=self.lots_on).pack(side="left", padx=(16, 0))
        self.revpic_on = tk.BooleanVar(value=self.s.get("review_pictures", True))
        ttk.Checkbutton(chk, text="Approve pictures first", variable=self.revpic_on).pack(side="left", padx=(16, 0))
        ttk.Checkbutton(chk, text="Animated figures", variable=self.anim_on).pack(side="left", padx=(16, 0))
        ttk.Checkbutton(chk, text="Camera moves", variable=self.cam_on).pack(side="left", padx=(16, 0))
        ttk.Label(chk, text="   ·  everything else is on the other tabs", foreground=theme.MUTED).pack(side="left")
        if self.s.get("easy_more_open"):
            toggle()

    def _easy_kind(self, text):
        if sources.is_url(text):
            return "link", "✓ Link: the video will be based on that page"
        if script_gen.word_count(text) > 250:
            return "article", f"✓ Article ({script_gen.word_count(text):,} words): the video will use its facts"
        if text:
            return "topic", "✓ Topic"
        return "", ""

    def _easy_detect(self):
        self.easy_kind.set(self._easy_kind(self.easy_text.get("1.0", "end").strip())[1])

    def easy_idea(self):
        url = self.ollama_url.get().strip()
        cached = getattr(self, "_easy_ideas", [])

        def work():
            import random
            if not cached:
                llm = script_gen.Ollama(url)
                llm.auto_model(self.model_var.get().strip(), log=self.log, cancel=self.cancel_flag.is_set)
                cached.extend(script_gen.suggest_topics(llm, self.niche_var.get().strip(), 12, log=self.log))
            random.shuffle(cached)
            return cached.pop() if cached else None

        def done(idea):
            self._easy_ideas = cached
            if idea:
                self.easy_text.delete("1.0", "end")
                self.easy_text.insert("1.0", idea["title"])
                self._easy_detect()
                self.easy_kind.set(f"✓ Topic  —  {idea.get('hook', '')}")
        self.run_bg("Thinking of an idea", work, done)

    def _lang_changed(self):
        lang = self.lang_var.get()
        if lang != "English":
            v1, v2 = tts.LANGUAGE_VOICES.get(lang, tts.LANGUAGE_VOICES["English"])
            self.s.update(voice=v1, voice2=v2)
            self.rebuild_voice_list()
            self.easy_kind.set(f"Voices switched to {lang} ones (see the Voice tab)")

    def easy_options(self):
        """Snapshot of the Easy tab's choices (also used by Batch)."""
        lang = self.lang_var.get()
        v1 = self._easy_voice_id()
        picks = [self._easy_name_to_id(v.get()) for v in getattr(self, "easy_host_vars", [])] + ["", ""]
        v2 = picks[0] or self._easy_partner(v1)
        if lang != "English":
            l1, l2 = tts.LANGUAGE_VOICES.get(lang, (v1, v2))
            if tts.voice_lang(v1, self.s) == "en":   # an English voice can't read another language well
                v1 = l1
            if not picks[0] or tts.voice_lang(v2, self.s) == "en":
                v2 = l2
        fmt = "trio" if self.easy_fmt.get().startswith("Three") else "duo" if self.easy_fmt.get().startswith("Two") \
            else "narrator"
        v3 = picks[1] or next(v for v in ("kokoro:bf_emma", "kokoro:bm_george", "kokoro:af_nicole") if v not in (v1, v2))
        if lang != "English" and tts.voice_lang(v3, self.s) == "en":
            v3 = tts.LANGUAGE_VOICES.get(lang, (v1, v2))[0]
        return {"minutes": self._len_minutes(), "duo": fmt != "narrator", "fmt": fmt,
                "voice": v1, "voice2": v2, "voice3": v3, "language": lang, "factcheck": self.fc_on.get(),
                "thumb": self.easy_thumb.get(), "shorts": self.extras_on.get(), "upload": self.auto_up.get(),
                "review": self.review_on.get(), "check_slides": self.cs_on.get()}

    def make_video_job(self, text, opts, settings, step, prog, cancel):
        """Everything from a box of text to a finished (and optionally uploaded) video. Runs in a thread."""
        kind, _ = self._easy_kind(text)
        fmt = opts.get("fmt") or ("duo" if opts.get("duo") else "narrator")
        settings = dict(settings, voice=opts["voice"], voice2=opts["voice2"], make_thumbnail=opts.get("thumb", True),
                        make_shorts=opts.get("shorts", False))
        if opts.get("voice3"):
            settings["voice3"] = opts["voice3"]
        hosts = {"trio": ["Alex", "Sam", "Jo"], "duo": ["Alex", "Sam"]}.get(fmt, ["Narrator"])
        step("Step 1 of 3 — getting the AI writer ready…")
        llm = script_gen.Ollama(settings.get("ollama_url", "http://localhost:11434"))
        model = llm.auto_model(settings.get("ollama_model", ""), log=self.log, cancel=cancel)
        self.q.put(("call", lambda: self.model_var.set(model)))
        src, topic = None, text
        if kind == "link":
            step("Step 1 of 3 — reading the page…")
            src = sources.load_source(text)
            topic = src["title"]
        elif kind == "article":
            src = sources.from_pasted(text)
            topic = src["title"]
        step(f"Step 2 of 3 — writing a {str(opts['minutes']) + '-minute' if opts['minutes'] else 'natural-length'} "
             f"script about “{topic[:60]}”…")
        proj = script_gen.generate_project(llm, topic, opts["minutes"], settings.get("audience", "curious adults"),
                                           settings.get("tone", TONES[0]), "", log=self.log,
                                           progress=lambda p: prog(0.35 * p), cancel=cancel, source=src,
                                           fmt=fmt, speakers=hosts,
                                           language=opts["language"], factcheck=opts["factcheck"],
                                           fact_mode=settings.get("factcheck_mode", "fix"),
                                           photos=settings.get("real_pictures", True),
                                           lessons=settings.get("channel_lessons", "") if settings.get("use_lessons")
                                           else "", review=self._review_outline if opts.get("review") else None,
                                           verify_numbers=settings.get("verify_numbers", True),
                                           yt_meta=settings.get("desc_ai", True),
                                           open_question=settings.get("open_question", False),
                                           no_filler=settings.get("no_filler", True),
                                           analogies=settings.get("analogies", True),
                                           recap=settings.get("recap", True))
        folder = os.path.join(PROJECTS_DIR, slugify(proj["title"]))
        self.q.put(("call", lambda: self.set_project(proj, folder)))
        related = []
        if settings.get("suggest_related", True):  # while the AI writer is still loaded
            try:
                related = script_gen.ideas_from_topic(llm, proj["title"], 6, "Mixed",
                                                      [proj["title"]] + [it["text"] for it in self.batch_items][-40:],
                                                      log=lambda m: None, cancel=cancel)
            except Exception as e:
                if "Cancelled" in str(e):
                    raise
                related = []
        if opts.get("check_slides"):
            step("Check the slides — the video is made after you say so…")
            from stickvid import storyboard
            sheet, boxes, flagged = storyboard.make(proj, style_from(dict(DEFAULTS, **settings), proj), cancel=cancel)
            answer = self._wait_for(lambda box, ev: self._storyboard_window(sheet, boxes, flagged, proj, box, ev))
            if answer != "go":
                self.q.put(("call", lambda: self.save_project(quiet=True)))
                if answer == "edit":
                    self.log("The script is in the Slides tab. Fix what you like, then press 🎬 Render video "
                             "on the Render tab.")
                raise Cancelled()
            proj = self.project or proj  # any edits made while the storyboard was open
        step("Step 3 of 3 — drawing, animating, recording the voice and making the video…")
        res = render_project(proj, settings, folder, log=self.log,
                             progress=lambda f, m=None: prog(0.35 + 0.6 * f, m), cancel=cancel,
                             review_pictures=self._review_pictures if settings.get("review_pictures") else None)
        res["folder"] = folder
        res["project"] = proj
        res["related"] = related
        if res.get("pron_issues"):
            issues = res["pron_issues"]
            self.q.put(("call", lambda: self.show_pron_issues(issues, proj)))
        if opts["upload"] in youtube.PRIVACY + ["scheduled"]:
            step("Uploading to YouTube…")
            yt = self._youtube(settings)
            res["links"] = self._upload(yt, proj, res, opts["upload"], opts.get("shorts", False),
                                        lambda f: prog(0.95 + 0.05 * f), cancel)
        prog(1.0)
        return res

    _slot_lock = threading.Lock()

    def _upload(self, yt, proj, res, privacy, shorts, progress, cancel):
        """Upload now, or at the next free schedule slot (slots are handed out one at a time, also in Batch)."""
        when = None
        if privacy == "scheduled":
            with self._slot_lock:
                when = youtube.next_slots(self.s, 1)[0]
                self.s["yt_last_slot"] = when.isoformat()
            self.q.put(("call", self.save_settings))
            self.q.put(("call", self.refresh_slot_label))
        return youtube.upload_result(yt, proj, res, "private" if when else privacy, shorts=shorts, log=self.log,
                                     progress=progress, cancel=cancel, publish_at=when)

    def _wait_for(self, show):
        """From a worker thread: open a window on the main thread and wait for its answer."""
        ev, box = threading.Event(), {}
        self.q.put(("call", lambda: show(box, ev)))
        while not ev.wait(0.25):
            if self.cancel_flag.is_set():
                return None
        return box.get("result")

    def toggle_dark(self):
        if not messagebox.askyesno("Dark mode", f"Switch to {'light' if theme.DARK else 'dark'} mode? "
                                                "The app restarts (your project is saved first)."):
            return
        self.s["dark_mode"] = not theme.DARK
        self.save_settings()
        if self.project:
            self.save_project(quiet=True)
        self.destroy()
        updater.restart()

    def open_description(self, proj=None, folder=None):
        """YouTube description: hook, what you'll learn, chapters, your links, credits, hashtags."""
        from stickvid import describe
        if proj is None and getattr(self, "last_result", None) and self.last_result.get("project") \
                and self.last_result.get("folder") == self.project_dir:
            proj, folder = self.last_result["project"], self.last_result["folder"]
        proj = proj or self.project
        if not proj:
            messagebox.showinfo("Description", "Make a video first (or open a project) — then the YouTube "
                                               "description with chapters, credits and hashtags is here.")
            return
        folder = folder or self.project_dir or ""
        win = tk.Toplevel(self)
        win.title(f"YouTube description — {proj.get('title', '')}")
        win.geometry(self._scaled(900, 720))
        top = ttk.Frame(win, padding=(14, 12, 14, 4))
        top.pack(fill="x")
        n_var = tk.IntVar(value=int(self.s.get("desc_hashtags", 3)))
        learn_var = tk.BooleanVar(value=self.s.get("desc_learn", True))
        chap_var = tk.BooleanVar(value=self.s.get("desc_chapters", True))
        cred_var = tk.BooleanVar(value=self.s.get("desc_credits", True))
        ttk.Label(top, text="Hashtags").pack(side="left")
        ttk.Spinbox(top, from_=0, to=15, textvariable=n_var, width=4, command=lambda: refresh()).pack(side="left",
                                                                                                   padx=(6, 4))
        ttk.Label(top, text="(YouTube shows the first 3 above the title)", foreground=theme.MUTED).pack(side="left")
        for txt, var in (("What you'll learn", learn_var), ("Chapters", chap_var), ("Image credits", cred_var)):
            ttk.Checkbutton(top, text=txt, variable=var, command=lambda: refresh()).pack(side="left", padx=(16, 0))
        ft = ttk.LabelFrame(win, text="Your links and info — added to every video (saved)", padding=8)
        ft.pack(fill="x", padx=14, pady=(6, 0))
        footer = tk.Text(ft, height=3, wrap="word")
        footer.pack(fill="x")
        footer.insert("1.0", self.s.get("desc_footer", ""))
        cta_var = tk.StringVar(value=self.s.get("desc_cta", ""))
        cr = ttk.Frame(ft)
        cr.pack(fill="x", pady=(6, 0))
        ttk.Label(cr, text="Extra line (optional)").pack(side="left")
        ttk.Entry(cr, textvariable=cta_var, width=70).pack(side="left", padx=6)
        pv = ttk.LabelFrame(win, text="Description (you can edit it here)", padding=8)
        pv.pack(fill="both", expand=True, padx=14, pady=8)
        box = tk.Text(pv, wrap="word", undo=True)
        box.pack(fill="both", expand=True)
        count = ttk.Label(win, foreground=theme.MUTED)
        count.pack(anchor="e", padx=16)
        chapters = describe.read_lines(folder, "chapters.txt")
        credits = describe.read_lines(folder, "credits.txt")

        def opts():
            o = dict(desc_hashtags=n_var.get(), desc_learn=learn_var.get(), desc_chapters=chap_var.get(),
                     desc_credits=cred_var.get(), desc_footer=footer.get("1.0", "end").strip(),
                     desc_cta=cta_var.get().strip())
            self.s.update(o)
            return o

        def refresh(*a):
            try:
                text = describe.compose(proj, opts(), chapters, credits)
            except (tk.TclError, ValueError):
                return
            box.delete("1.0", "end")
            box.insert("1.0", text)
            n = len(text)
            count.configure(text=f"{n:,} / 5,000 characters" + ("" if chapters else
                            "   ·   chapters appear after the video is rendered"),
                            foreground=theme.DANGER if n > 5000 else theme.MUTED)
        footer.bind("<KeyRelease>", refresh)
        cta_var.trace_add("write", refresh)
        n_var.trace_add("write", refresh)
        refresh()
        bar = ttk.Frame(win, padding=(14, 4, 14, 14))
        bar.pack(fill="x")

        def ai():
            url = self.ollama_url.get().strip()

            def work():
                llm = script_gen.Ollama(url)
                llm.auto_model(self.model_var.get().strip(), log=self.log)
                return describe.meta(llm, proj, log=self.log)

            def done(m):
                if m:
                    proj["yt"] = m
                    self.save_project(quiet=True)
                    if win.winfo_exists():
                        refresh()
            self.run_bg("Writing the description", work, done)

        def copy():
            self.clipboard_clear()
            self.clipboard_append(box.get("1.0", "end").strip())
            self.log("Description copied.")

        def save():
            text = box.get("1.0", "end").strip() + "\n"
            self.save_settings()
            if not folder:
                messagebox.showinfo("Description", "Render the video once first, then save the description.",
                                    parent=win)
                return
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "youtube_description.txt"), "w", encoding="utf-8") as fh:
                fh.write(text)
            self.log("Saved: the upload uses this description.")
        ttk.Button(bar, text="✨ New hook, list and hashtags (AI)", command=ai).pack(side="left")
        ttk.Button(bar, text="💾 Save for upload", style="Accent.TButton", command=save).pack(side="right")
        ttk.Button(bar, text="📋 Copy", command=copy).pack(side="right", padx=8)
        win.protocol("WM_DELETE_WINDOW", lambda: (opts(), self.save_settings(), win.destroy()))

    def open_storyboard(self):
        if not self.project or not self.project.get("slides"):
            messagebox.showinfo("Storyboard", "Make or open a project first.")
            return
        if self.sel is not None:
            self.apply_slide(quiet=True)
        self._collect_settings()
        proj = self.project
        style = style_from(dict(DEFAULTS, **self.s), proj)

        def work():
            from stickvid import storyboard
            return storyboard.make(proj, style, progress=lambda f: self.progress(f, "Drawing the storyboard…"),
                                   cancel=self.cancel_flag.is_set)
        self.run_bg("Drawing the storyboard", work,
                    lambda r: r and self._storyboard_window(r[0], r[1], r[2], proj, None, None))

    def _storyboard_window(self, sheet, boxes, flagged, proj, box, ev):
        """Every slide on one sheet. Click a slide to open it in the Slides tab.
        With box/ev it's an approval step: the answer goes in box["result"] ("go", "edit" or None)."""
        win = tk.Toplevel(self)
        win.title(f"Storyboard — {proj.get('title', '')}")
        win.geometry(self._scaled(1180, 760))
        n = len(proj.get("slides") or [])
        head = ttk.Frame(win, padding=(14, 12, 14, 6))
        head.pack(fill="x")
        mins = sum(len((s.get("narration") or "").split()) for s in proj.get("slides") or []) / 150
        ttk.Label(head, text=f"{n} slides  ·  about {mins:.0f} min", style="H.TLabel").pack(side="left")
        ttk.Label(head, text=(f"   ⚠ {flagged} slide(s) flagged in orange" if flagged else "   ✓ nothing flagged")
                  + "   ·   click a slide to open it", foreground=theme.MUTED).pack(side="left")
        outer = ttk.Frame(win)
        outer.pack(fill="both", expand=True, padx=14)
        cv = tk.Canvas(outer, highlightthickness=0, background=theme.SHEET_BG)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        state = {"scale": 1.0, "w": 0}

        def redraw(e=None):
            w = max(300, cv.winfo_width())
            if abs(w - state["w"]) < 4:
                return
            state["w"] = w
            k = w / sheet.width
            state["scale"] = k
            img = sheet.resize((w, max(1, int(sheet.height * k))), Image.LANCZOS)
            state["img"] = ImageTk.PhotoImage(img)
            cv.delete("all")
            cv.create_image(0, 0, image=state["img"], anchor="nw")
            cv.configure(scrollregion=(0, 0, img.width, img.height))
        cv.bind("<Configure>", redraw)

        def click(e):
            x, y = cv.canvasx(e.x) / state["scale"], cv.canvasy(e.y) / state["scale"]
            for i, (x0, y0, x1, y1) in boxes:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    if self.project is proj or self.project == proj:
                        self.nb.select(self.tab_slides)
                        self.slide_list.selection_clear(0, "end")
                        self.slide_list.selection_set(i)
                        self.slide_list.see(i)
                        self.select_slide(i)
                    break
        cv.bind("<Button-1>", click)
        cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units"))
        bar = ttk.Frame(win, padding=14)
        bar.pack(fill="x")

        def finish(result):
            if result == "go" and self.sel is not None and self.project is proj:
                self.apply_slide(quiet=True)  # keep an edit made while the storyboard was open
            if box is not None:
                box["result"] = result
            win.destroy()
            if ev is not None:
                ev.set()
        if ev is not None:
            win.protocol("WM_DELETE_WINDOW", lambda: finish(None))
            ttk.Button(bar, text="🎬  Looks good — make the video", style="Accent.TButton",
                       command=lambda: finish("go")).pack(side="right")
            ttk.Button(bar, text="✎  Stop here and edit the slides", command=lambda: finish("edit")).pack(
                side="right", padx=8)
            ttk.Button(bar, text="Cancel", command=lambda: finish(None)).pack(side="left")
        else:
            ttk.Button(bar, text="Close", command=win.destroy).pack(side="right")
            ttk.Button(bar, text="⟳ Redraw", command=lambda: (win.destroy(), self.open_storyboard())).pack(
                side="right", padx=8)

    def _review_pictures(self, items, swap, choices=None, free=None):
        """From the render thread: show the picture review window and wait. Returns the items or None."""
        return self._wait_for(lambda box, ev: self._pictures_window(items, swap, box, ev, choices, free))

    def _picture_chooser(self, parent, item, choices, on_pick):
        """'More pictures': search (the words are editable) and pick one of up to 8 free pictures."""
        win = tk.Toplevel(parent)
        win.title(f"More pictures — slide {item['slide'] + 1}")
        win.geometry(self._scaled(1120, 760))
        top = ttk.Frame(win, padding=(14, 12, 14, 6))
        top.pack(fill="x")
        ttk.Label(top, text=f"Slide {item['slide'] + 1}: {item.get('headline', '')}", style="H.TLabel").pack(
            anchor="w")
        ttk.Label(top, text=(item.get("narration") or "")[:260], foreground=theme.MUTED, wraplength=1080,
                  justify="left").pack(anchor="w", pady=(2, 6))
        sr = ttk.Frame(top)
        sr.pack(fill="x")
        ttk.Label(sr, text="Search for").pack(side="left")
        q = tk.StringVar(value=item.get("query", ""))
        ent = ttk.Entry(sr, textvariable=q, width=50)
        ent.pack(side="left", padx=6)
        status = tk.StringVar(value="")
        ttk.Label(sr, textvariable=status, foreground=theme.MUTED).pack(side="left", padx=8)
        ttk.Label(top, text="Every picture here is free for monetized videos (licenses checked the same way). "
                            "Best matches first.", foreground=theme.MUTED).pack(anchor="w", pady=(4, 0))
        outer = ttk.Frame(win)
        outer.pack(fill="both", expand=True, padx=14, pady=6)
        cv = tk.Canvas(outer, highlightthickness=0, background=theme.SHEET_BG)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        grid = ttk.Frame(cv, padding=6)
        cv.create_window(0, 0, window=grid, anchor="nw")
        grid.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        keep = []
        busy = {"on": False}

        def show(found):
            for w in grid.winfo_children():
                w.destroy()
            keep.clear()
            if not found:
                ttk.Label(grid, text="No free pictures found for those words. Try simpler or different words "
                                     "(a place, an object, a name).").grid(row=0, column=0, sticky="w")
                return
            for k, c in enumerate(found):
                r, col = divmod(k, 4)
                fr = ttk.Frame(grid, padding=6)
                fr.grid(row=r, column=col, sticky="nsew", padx=4, pady=4)
                try:
                    im = Image.open(c["path"]).convert("RGB")
                    im.thumbnail((250, 160))
                    ph = ImageTk.PhotoImage(im)
                    keep.append(ph)
                    ttk.Label(fr, image=ph).pack(anchor="w")
                except Exception:
                    ttk.Label(fr, text="(can't show)").pack(anchor="w")
                if c.get("caption"):
                    ttk.Label(fr, text=c["caption"][:70], wraplength=250).pack(anchor="w")
                ttk.Label(fr, text=c["short"], foreground=theme.MUTED, wraplength=250).pack(anchor="w")
                ttk.Label(fr, text=f"Source: {c['source']}", foreground=theme.MUTED).pack(anchor="w")
                row = ttk.Frame(fr)
                row.pack(anchor="w", pady=(4, 0))
                ttk.Button(row, text="✓ Use this", style="Small.TButton",
                           command=lambda c=c: (on_pick(c), win.destroy())).pack(side="left")
                if c.get("page"):
                    ttk.Button(row, text="License ↗", style="Small.TButton",
                               command=lambda u=c["page"]: webbrowser.open(u)).pack(side="left", padx=4)

        def search(*a):
            if busy["on"] or not q.get().strip():
                return
            busy["on"] = True
            status.set("Searching every source… (up to a minute)")
            words = q.get().strip()

            def say(m):
                self.q.put(("call", lambda: win.winfo_exists() and busy["on"] and status.set(m)))

            def work():
                try:
                    found = choices(words, item, cancel=lambda: not stop.get("open", True), progress=say)
                except Exception as e:
                    found, err = [], str(e)
                else:
                    err = ""

                def done():
                    busy["on"] = False
                    if not win.winfo_exists():
                        return
                    status.set(f"{len(found)} picture(s)" if not err else f"Search failed: {err[:80]}")
                    show(found)
                self.q.put(("call", done))
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(sr, text="🔎 Search", command=search).pack(side="left")
        ent.bind("<Return>", search)
        stop = {"open": True}

        def close():
            stop["open"] = False  # a search still running stops downloading
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", close)
        ttk.Button(win, text="Close", command=close).pack(side="right", padx=14, pady=(0, 12))
        search()

    def _pictures_window(self, items, swap, box, ev, choices=None, free=None):
        """Every real picture with where it's from and its license: keep it, swap it for the next free one, or
        remove it. The render goes on when you press 'Use these pictures'."""
        win = tk.Toplevel(self)
        win.title("Check the pictures")
        win.geometry(self._scaled(1180, 780))
        head = ttk.Frame(win, padding=(14, 12, 14, 6))
        head.pack(fill="x")
        ttk.Label(head, text=f"{len(items)} real picture(s) in this video", style="H.TLabel").pack(side="left")
        ttk.Label(head, text="   All free for monetized videos. Keep the good ones; ⟳ Swap tries the next result, "
                             "🔎 More pictures lets you search and pick, ✕ Remove leaves the slide drawn.",
                  foreground=theme.MUTED).pack(side="left")
        outer = ttk.Frame(win)
        outer.pack(fill="both", expand=True, padx=14)
        cv = tk.Canvas(outer, highlightthickness=0, background=theme.SHEET_BG)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        inner = ttk.Frame(cv, padding=6)
        cv.create_window(0, 0, window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units"))
        items = [dict(it) for it in items]
        thumbs = {}
        cols = 3

        def thumb(path, faded=False):
            try:
                im = Image.open(path).convert("RGB")
                im.thumbnail((340, 200))
                if faded:
                    im = Image.blend(im, Image.new("RGB", im.size, "#888888"), 0.65)
                return ImageTk.PhotoImage(im)
            except Exception:
                return None

        def card(k):
            it = items[k]
            r, c = divmod(k, cols)
            fr = ttk.Frame(inner, padding=8, style="Card.TFrame")
            fr.grid(row=r, column=c, sticky="nsew", padx=6, pady=6)
            img = thumb(it["path"], it["action"] == "remove")
            thumbs[k] = img
            ttk.Label(fr, image=img).pack(anchor="w") if img else ttk.Label(fr, text="(can't show)").pack()
            ttk.Label(fr, text=f"Slide {it['slide'] + 1} · {it['headline'][:48]}", font=("", 10, "bold")).pack(
                anchor="w", pady=(6, 0))
            if it.get("caption"):
                ttk.Label(fr, text=f"Caption: {it['caption']}", wraplength=330).pack(anchor="w")
            ttk.Label(fr, text=it["short"], foreground=theme.MUTED, wraplength=330).pack(anchor="w")
            ttk.Label(fr, text=f"Source: {it['source']}", foreground=theme.MUTED).pack(anchor="w")
            row = ttk.Frame(fr)
            row.pack(anchor="w", pady=(6, 0))
            if it["action"] == "remove":
                ttk.Label(row, text="Removed", foreground=theme.OFF).pack(side="left")
                ttk.Button(row, text="Undo", style="Small.TButton",
                           command=lambda: set_action(k, "keep")).pack(side="left", padx=6)
            elif it.get("_busy"):
                ttk.Label(row, text="Looking for another free picture… (up to 40 s)").pack(side="left")
            else:
                ttk.Button(row, text="⟳ Swap", style="Small.TButton",
                           command=lambda: do_swap(k)).pack(side="left")
                if choices:
                    ttk.Button(row, text="🔎 More pictures", style="Small.TButton",
                               command=lambda: self._picture_chooser(win, items[k], choices,
                                                                     lambda c: pick(k, c))).pack(side="left", padx=(6, 0))
                ttk.Button(row, text="✕ Remove", style="Small.TButton",
                           command=lambda: set_action(k, "remove")).pack(side="left", padx=6)
            if it.get("page"):
                ttk.Button(row, text="License page ↗", style="Small.TButton",
                           command=lambda: webbrowser.open(it["page"])).pack(side="left")
            if it.get("_note"):
                ttk.Label(fr, text=it["_note"], foreground=theme.OFF, wraplength=330).pack(anchor="w")
            return fr

        frames = {}

        def refresh(k):
            if k in frames:
                frames[k].destroy()
            frames[k] = card(k)

        def set_action(k, a):
            items[k]["action"] = a
            items[k].pop("_note", None)
            refresh(k)

        def pick(k, c):
            items[k] = dict(c, action="keep")
            refresh(k)

        def do_swap(k):
            items[k]["_busy"] = True
            items[k].pop("_note", None)
            refresh(k)

            def work():
                try:
                    new = swap(items[k])
                except Exception:
                    new = None

                def show():
                    if not win.winfo_exists():
                        return
                    items[k].pop("_busy", None)
                    if new:
                        items[k] = dict(new)
                    else:
                        items[k]["_note"] = "No other free picture found for this slide — keep it or remove it."
                    refresh(k)
                self.q.put(("call", show))
            threading.Thread(target=work, daemon=True).start()

        for k in range(len(items)):
            refresh(k)
        bar = ttk.Frame(win, padding=14)
        bar.pack(fill="x")

        def finish(result):
            if box is not None:
                box["result"] = result
            win.destroy()
            if ev is not None:
                ev.set()

        def go():
            if any(it.get("_busy") for it in items):
                messagebox.showinfo("Pictures", "Still looking for a picture — one moment.", parent=win)
                return
            finish([{k: v for k, v in it.items() if not k.startswith("_")} for it in items])

        free = [f for f in (free or []) if f["slide"] not in {it["slide"] for it in items}]

        def add_picture():
            left = [f for f in free if f["slide"] not in {it["slide"] for it in items}]
            if not left:
                messagebox.showinfo("Pictures", "Every slide that has room already has a picture.", parent=win)
                return
            dlg = tk.Toplevel(win)
            dlg.title("Add a picture to a slide")
            ttk.Label(dlg, text="Which slide?", padding=(12, 10, 12, 4)).pack(anchor="w")
            names = [f"Slide {f['slide'] + 1}: {f['headline'][:60]}" for f in left]
            v = tk.StringVar(value=names[0])
            ttk.Combobox(dlg, textvariable=v, values=names, state="readonly", width=70).pack(padx=12)

            def go():
                f = left[names.index(v.get())]
                dlg.destroy()

                def picked(c):
                    items.append(dict(f, **{k: c[k] for k in ("path", "credit", "page", "short", "source",
                                                               "caption", "query")}, action="keep",
                                      prop=-1))
                    refresh(len(items) - 1)
                self._picture_chooser(win, f, choices, picked)
            ttk.Button(dlg, text="🔎 Find pictures", style="Accent.TButton", command=go).pack(pady=10)

        def remove_all():
            for k in range(len(items)):
                items[k]["action"] = "remove"
                refresh(k)
        win.protocol("WM_DELETE_WINDOW", lambda: finish(None))
        ttk.Button(bar, text="🎬  Use these pictures", style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(bar, text="Remove all", command=remove_all).pack(side="right", padx=8)
        if choices and free:
            ttk.Button(bar, text="＋ Add a picture to a slide", command=add_picture).pack(side="left", padx=(12, 0))
        ttk.Button(bar, text="Cancel the render", command=lambda: finish(None)).pack(side="left")

    def _review_outline(self, outline):
        """Called from the writing thread: show the outline, wait for the user's edits."""
        ev, box = threading.Event(), {}
        self.q.put(("call", lambda: self._outline_dialog(outline, box, ev)))
        while not ev.wait(0.25):
            if self.cancel_flag.is_set():
                return None
        return box.get("result")

    def _outline_dialog(self, outline, box, ev):
        win = tk.Toplevel(self)
        win.title("Check the outline")
        win.geometry(self._scaled(860, 560))
        win.transient(self)
        ttk.Label(win, text="Title", style="H.TLabel").pack(anchor="w", padx=12, pady=(12, 2))
        tvar = tk.StringVar(value=outline.get("title", ""))
        ttk.Entry(win, textvariable=tvar, width=90).pack(anchor="w", padx=12)
        ttk.Label(win, text="Sections — one per line:  Title — what it covers.   Reorder, delete or add lines; "
                            "the length you chose is shared between them.", foreground=theme.MUTED).pack(
            anchor="w", padx=12, pady=(12, 4))
        txt = tk.Text(win, wrap="word", font=(theme.FAMILY, 11), undo=True)
        txt.pack(fill="both", expand=True, padx=12)
        txt.insert("1.0", script_gen.outline_to_text(outline))
        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=12, pady=10)

        def finish(ok):
            if ok:
                new = script_gen.outline_from_text(txt.get("1.0", "end"), outline)
                if not new["sections"]:
                    messagebox.showinfo("Outline", "Keep at least one section.", parent=win)
                    return
                new["title"] = tvar.get().strip() or outline.get("title", "")
                box["result"] = new
            win.destroy()
            ev.set()
        ttk.Button(bf, text="✎  Write the script", style="Big.TButton", command=lambda: finish(True)).pack(
            side="right")
        ttk.Button(bf, text="Cancel", command=lambda: finish(False)).pack(side="right", padx=8)
        win.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        win.lift()
        win.focus_force()

    def _youtube(self, settings):
        if self.yt is None:
            self.yt, _ = youtube.connect(settings.get("yt_client_secret", ""), log=self.log)
        return self.yt

    def easy_queue(self, text=None, quiet=False):
        """Add a video to the queue (with the Easy tab's choices right now). It starts by itself when nothing
        else is running."""
        text = (text if text is not None else self.easy_text.get("1.0", "end")).strip()
        if not text:
            if not quiet:
                messagebox.showinfo("Queue", "Type a topic, a link or an article first.")
            return False
        self._collect_settings()
        opts = {k: v for k, v in self.easy_options().items() if k not in ("review", "check_slides")}
        self.batch_items.append({"text": text, "status": "waiting", "opts": opts})
        self.batch_refresh()
        if text == self.easy_text.get("1.0", "end").strip():
            self.easy_text.delete("1.0", "end")
            self._easy_detect()
        self.log(f"Queued: {text[:70]}")
        self._queue_next()
        return True

    def _queue_next(self):
        """Start the queue if something is waiting and nothing is running."""
        if self.busy or self.batch_running or not self.s.get("queue_autostart", True):
            return
        if any(it.get("status") == "waiting" for it in self.batch_items):
            self.after(600, lambda: (not self.busy and not self.batch_running) and self.batch_start(quiet=True))

    def suggest_related(self):
        base = self.easy_text.get("1.0", "end").strip() or (self.project or {}).get("title", "")
        if not base:
            messagebox.showinfo("Suggest topics", "Type a topic first, or make a video, and I'll suggest more "
                                                  "videos like it.")
            return
        url = self.ollama_url.get().strip()
        avoid = [it["text"] for it in self.batch_items][-40:] + [base]

        def work():
            llm = script_gen.Ollama(url)
            llm.auto_model(self.model_var.get().strip(), log=self.log)
            return script_gen.ideas_from_topic(llm, base[:200], 6, "Mixed", avoid, log=self.log)
        if self.busy:  # the AI writer is busy with a video: ask quietly on the side
            self.run_side(work, self._show_related)
        else:
            self.run_bg("Thinking of related topics", work, self._show_related)

    def _show_related(self, ideas):
        for w in self.related_frame.winfo_children():
            w.destroy()
        if not ideas:
            return
        ttk.Label(self.related_frame, text="💡 More videos like this — click one to add it to the queue:",
                  style="H.TLabel").pack(anchor="w")
        row = ttk.Frame(self.related_frame)
        row.pack(fill="x", pady=(4, 0))
        for k, idea in enumerate(ideas[:6]):
            title = idea["title"] if isinstance(idea, dict) else str(idea)

            def add(t=title, btn_ref=[]):
                if self.easy_queue(t, quiet=True) and btn_ref:
                    btn_ref[0].configure(text="✓ " + t[:50], state="disabled")
            b = ttk.Button(row, text="＋ " + (title if len(title) <= 52 else title[:50] + "…"),
                           style="Small.TButton")
            b.configure(command=lambda t=title, bb=b: add(t, [bb]))
            b.grid(row=k // 2, column=k % 2, sticky="w", padx=(0, 10), pady=2)
            if idea.get("hook") if isinstance(idea, dict) else False:
                b.bind("<Enter>", lambda e, h=idea["hook"]: self.status.set(h))

    def easy_make(self):
        text = self.easy_text.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("Stick Explainer", "Type a topic first (or press 🎲 Give me an idea).")
            return
        if self.busy:  # something is already being made: queue this one instead of refusing
            self.easy_queue()
            messagebox.showinfo("Queued", "A video is already being made, so this one was added to the queue. "
                                          "It starts by itself when the current one is done.")
            return
        opts = self.easy_options()
        self.s.update(voice=opts["voice"], voice2=opts["voice2"])
        self.rebuild_voice_list()
        self._collect_settings()
        self.save_settings()
        settings = copy.deepcopy(self.s)
        cancel = self.cancel_flag.is_set
        self.easy_open.pack_forget()

        def step(msg):
            self.q.put(("call", lambda: self.easy_step.set(msg)))

        def prog(frac, msg=None):
            self.progress(frac, msg)
            self.q.put(("call", lambda: self.easy_bar.configure(value=int(frac * 1000))))

        def done(res):
            if not res:
                self.easy_step.set("Stopped or something went wrong — see the message, then try again.")
                return
            self.project_dir = res["folder"]
            self.last_result = res
            extra = f"  Uploaded: {res['links'][0]}" if res.get("links") else ""
            self.easy_step.set(f"✅ Done! Your {fmt_ts(res['duration'])} video is ready.{extra}  "
                               "The YouTube description (title, chapters, credits, hashtags) is under 📝.")
            self.easy_open.pack(side="left", padx=10, before=self.easy_desc)
            if res.get("related"):
                self._show_related(res["related"])
            if any(it.get("status") == "waiting" for it in self.batch_items):
                self._queue_next()  # carry on with the queue
            else:
                open_path(res["video"])
        self.easy_step.set("Starting…")
        self.easy_bar.configure(value=0)
        self.run_bg("Making your video",
                    lambda: self.make_video_job(text, opts, settings, step, prog, cancel), done)

    # ------------------------------------------------------------ tab 1: script
    def _build_script_tab(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="1  Script")
        self.tab_script = f
        self.mode = tk.StringVar(value="topic")
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="Make the video from:", style="H.TLabel").pack(side="left", padx=(0, 10))
        for val, txt in [("topic", "A topic"), ("link", "Wikipedia link / web page"),
                         ("paste", "A pasted article (e.g. a whole Wikipedia page)"),
                         ("own", "My own script, read as written")]:
            ttk.Radiobutton(top, text=txt, variable=self.mode, value=val, command=self._mode_changed).pack(
                side="left", padx=6)

        self.src_area = ttk.Frame(f)
        self.src_area.pack(fill="both", expand=True, pady=8)

        # -- topic + ideas
        self.topic_frame = ttk.Frame(self.src_area)
        tf = ttk.Frame(self.topic_frame)
        tf.pack(fill="x")
        ttk.Label(tf, text="Topic").pack(side="left")
        self.topic_var = tk.StringVar()
        ttk.Entry(tf, textvariable=self.topic_var, width=90).pack(side="left", padx=8, fill="x", expand=True)
        ideas = ttk.LabelFrame(self.topic_frame, text="Need an idea?", padding=8)
        ideas.pack(fill="both", expand=True, pady=(8, 0))
        ir = ttk.Frame(ideas)
        ir.pack(fill="x")
        ttk.Label(ir, text="Niche / subject (optional)").pack(side="left")
        self.niche_var = tk.StringVar(value=self.s.get("niche", ""))
        ttk.Entry(ir, textvariable=self.niche_var, width=34).pack(side="left", padx=6)
        ttk.Button(ir, text="💡 Suggest topics (Ollama)", command=self.suggest_topics).pack(side="left", padx=4)
        ttk.Button(ir, text="📈 Wikipedia most-read today", command=self.wiki_trending).pack(side="left", padx=4)
        ttk.Label(ir, text="Double-click an idea to use it", foreground=theme.MUTED).pack(side="right")
        lf = ttk.Frame(ideas)
        lf.pack(fill="both", expand=True, pady=(6, 0))
        self.idea_list = tk.Listbox(lf, height=9, activestyle="none", font=(theme.FAMILY, 9))
        isb = ttk.Scrollbar(lf, orient="vertical", command=self.idea_list.yview)
        self.idea_list.configure(yscrollcommand=isb.set)
        self.idea_list.pack(side="left", fill="both", expand=True)
        isb.pack(side="left", fill="y")
        self.idea_list.bind("<Double-Button-1>", lambda e: self.use_idea())
        self.ideas = []

        # -- link
        self.link_frame = ttk.Frame(self.src_area)
        lr = ttk.Frame(self.link_frame)
        lr.pack(fill="x")
        ttk.Label(lr, text="Link").pack(side="left")
        self.link_var = tk.StringVar()
        ttk.Entry(lr, textvariable=self.link_var, width=90).pack(side="left", padx=8, fill="x", expand=True)
        ttk.Button(lr, text="Load", command=self.load_link).pack(side="left")
        ttk.Label(self.link_frame, text="Wikipedia links (any language) load cleanly through Wikipedia's API. "
                                        "Other pages are read as plain text.", foreground=theme.MUTED).pack(anchor="w",
                                                                                                       pady=4)
        self.link_info = tk.StringVar(value="")
        ttk.Label(self.link_frame, textvariable=self.link_info, style="H.TLabel").pack(anchor="w", pady=4)
        ttk.Label(self.link_frame, text="Focus (optional) — e.g. 'only the history part', 'for kids'").pack(
            anchor="w", pady=(8, 0))
        self.focus_var = tk.StringVar()
        ttk.Entry(self.link_frame, textvariable=self.focus_var, width=90).pack(anchor="w")

        # -- pasted article / own script share a text box
        self.paste_frame = ttk.Frame(self.src_area)
        pr = ttk.Frame(self.paste_frame)
        pr.pack(fill="x")
        ttk.Label(pr, text="Title").pack(side="left")
        self.own_title = tk.StringVar()
        ttk.Entry(pr, textvariable=self.own_title, width=60).pack(side="left", padx=8)
        self.own_llm = tk.BooleanVar(value=True)
        self.own_llm_cb = ttk.Checkbutton(pr, text="Let Ollama design the stick figure scenes",
                                          variable=self.own_llm)
        self.paste_hint = tk.StringVar()
        ttk.Label(self.paste_frame, textvariable=self.paste_hint, foreground=theme.MUTED).pack(anchor="w", pady=4)
        self.own_text = tk.Text(self.paste_frame, height=12, wrap="word", font=(theme.FAMILY, 10), undo=True)
        self.own_text.pack(fill="both", expand=True)

        # -- shared options
        o = ttk.LabelFrame(f, text="Video", padding=8)
        o.pack(fill="x")
        self.min_var = tk.IntVar(value=int(self.s["minutes"]) or 10)
        self.auto_len_on = tk.BooleanVar(value=not int(self.s["minutes"] or 0))
        self.aud_var = tk.StringVar(value=self.s["audience"])
        self.tone_var = tk.StringVar(value=self.s["tone"])
        self.extra_var = tk.StringVar()
        self.fmt_var = tk.StringVar(value=script_gen.FORMATS.get(self.s.get("format", "narrator")))
        self.host_vars = [tk.StringVar(value=n) for n in self.s.get("hosts", ["Narrator", "Sam", "Riley"])]
        ttk.Label(o, text="Length (min)").grid(row=0, column=0, sticky="w")
        lf = ttk.Frame(o)
        lf.grid(row=0, column=1, sticky="w", padx=6)
        sp_box = ttk.Spinbox(lf, from_=1, to=120, textvariable=self.min_var, width=6)
        sp_box.pack(side="left")

        def auto_toggle():
            sp_box.configure(state="disabled" if self.auto_len_on.get() else "normal")
        ttk.Checkbutton(lf, text="Auto (natural length)", variable=self.auto_len_on, command=auto_toggle).pack(
            side="left", padx=(8, 0))
        auto_toggle()
        self._len_auto_toggle = auto_toggle
        ttk.Label(o, text="Format").grid(row=0, column=2, sticky="w", padx=(16, 0))
        ttk.Combobox(o, textvariable=self.fmt_var, values=list(script_gen.FORMATS.values()), state="readonly",
                     width=24).grid(row=0, column=3, sticky="w", padx=6)
        ttk.Label(o, text="Host names").grid(row=0, column=4, sticky="w", padx=(16, 0))
        hf = ttk.Frame(o)
        hf.grid(row=0, column=5, sticky="w")
        for v in self.host_vars:
            ttk.Entry(hf, textvariable=v, width=11).pack(side="left", padx=2)
        ttk.Label(o, text="Audience").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(o, textvariable=self.aud_var, width=30).grid(row=1, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Label(o, text="Tone").grid(row=1, column=2, sticky="e", padx=(16, 0))
        ttk.Combobox(o, textvariable=self.tone_var, values=TONES, width=30).grid(row=1, column=3, columnspan=2,
                                                                                 sticky="w", padx=6)
        ttk.Label(o, text="Extra instructions").grid(row=2, column=0, sticky="w")
        ttk.Entry(o, textvariable=self.extra_var, width=100).grid(row=2, column=1, columnspan=5, sticky="w",
                                                                  padx=6, pady=4)
        ttk.Label(o, text="Language").grid(row=3, column=0, sticky="w")
        self.lang_var = tk.StringVar(value=self.s.get("language", "English"))
        ttk.Combobox(o, textvariable=self.lang_var, state="readonly", width=14,
                     values=list(tts.LANGUAGE_VOICES)).grid(row=3, column=1, sticky="w", padx=6)
        self.fc_on = tk.BooleanVar(value=self.s.get("factcheck", True))
        fcf = ttk.Frame(o)
        fcf.grid(row=3, column=2, columnspan=3, sticky="w", padx=(16, 0))
        ttk.Checkbutton(fcf, text="Fact-check against the source:", variable=self.fc_on).pack(side="left")
        self.FACT_MODES = {"fix the lines it finds": "fix", "only flag them (wording kept)": "flag"}
        self.fact_mode_var = tk.StringVar(value=next((k for k, v in self.FACT_MODES.items()
                                                      if v == self.s.get("factcheck_mode", "fix")),
                                                     "fix the lines it finds"))
        ttk.Combobox(fcf, textvariable=self.fact_mode_var, values=list(self.FACT_MODES), state="readonly",
                     width=26).pack(side="left", padx=4)
        ttk.Button(o, text="Translate this project into the language…", command=self.translate).grid(
            row=3, column=5, sticky="w")
        self.review_on = tk.BooleanVar(value=self.s.get("review_outline", False))
        ttk.Checkbutton(o, text="Let me check the outline before the script is written",
                        variable=self.review_on).grid(row=4, column=1, columnspan=3, sticky="w", padx=6)
        ttk.Label(o, text="Each host gets their own voice in the Voice tab.", foreground=theme.MUTED).grid(
            row=4, column=4, columnspan=2, sticky="w", padx=6)
        wr = ttk.Frame(o)
        wr.grid(row=5, column=1, columnspan=5, sticky="w", padx=6, pady=(2, 0))
        self.analog_on = tk.BooleanVar(value=self.s.get("analogies", True))
        self.recap_on = tk.BooleanVar(value=self.s.get("recap", True))
        ttk.Checkbutton(wr, text="One everyday analogy per section (drawn on screen)", variable=self.analog_on).pack(
            side="left")
        ttk.Checkbutton(wr, text="Recap slide near the end (the 3-4 things to remember)", variable=self.recap_on).pack(
            side="left", padx=(16, 0))

        mf = ttk.Frame(f)
        mf.pack(fill="x", pady=(8, 0))
        ttk.Label(mf, text="Ollama model").pack(side="left")
        self.model_var = tk.StringVar(value=self.s.get("ollama_model", ""))
        self.model_box = ttk.Combobox(mf, textvariable=self.model_var, width=30)
        self.model_box.pack(side="left", padx=6)
        ttk.Button(mf, text="Refresh", command=self.refresh_models).pack(side="left")
        ttk.Label(mf, text="URL").pack(side="left", padx=(12, 4))
        self.ollama_url = tk.StringVar(value=self.s["ollama_url"])
        ttk.Entry(mf, textvariable=self.ollama_url, width=26).pack(side="left")
        ttk.Button(mf, text="Stop", command=self.stop).pack(side="right")
        ttk.Button(mf, text="✎  Write script", style="Big.TButton", command=self.generate).pack(side="right",
                                                                                               padx=8)
        self.source = None
        self._mode_changed()

    def _mode_changed(self):
        for w in (self.topic_frame, self.link_frame, self.paste_frame):
            w.pack_forget()
        m = self.mode.get()
        if m == "topic":
            self.topic_frame.pack(fill="both", expand=True)
        elif m == "link":
            self.link_frame.pack(fill="both", expand=True)
        else:
            self.paste_frame.pack(fill="both", expand=True)
            if m == "own":
                self.own_llm_cb.pack(side="left", padx=8)
                self.paste_hint.set("Your words are read exactly as written. Blank lines split paragraphs. "
                                    "For a conversation, write lines like  Sam: Wait, really?")
            else:
                self.own_llm_cb.pack_forget()
                self.paste_hint.set("Paste a whole article (copy a Wikipedia page with Ctrl+A, Ctrl+C). Ollama "
                                    "turns it into a script of the length you choose, using only its facts.")

    def _llm(self):
        llm = script_gen.Ollama(self.ollama_url.get().strip())
        model = llm.auto_model(self.model_var.get().strip(), log=self.log, cancel=self.cancel_flag.is_set)
        self.q.put(("call", lambda: self.model_var.set(model)))
        return llm

    def refresh_models(self):
        def safe():
            try:
                llm = script_gen.Ollama(self.ollama_url.get().strip())
                llm.ensure_running(self.log)
                return llm.list_models()
            except Exception as e:
                self.log(f"Ollama not reachable at {self.ollama_url.get()} ({e.__class__.__name__}). "
                         "Start Ollama, then press Refresh.")
                return None

        def done(models):
            if models is None:
                return
            self.model_box["values"] = models
            if models and self.model_var.get() not in models:
                pref = [m for m in models if any(k in m for k in ("qwen", "llama3", "gemma", "mistral"))]
                self.model_var.set((pref or models)[0])
            self.log(f"Ollama: {len(models)} models found")
        self.run_bg("Checking Ollama", safe, done, quiet=True)

    # ideas
    def _show_ideas(self, ideas, append=False):
        if not append:
            self.ideas = []
            self.idea_list.delete(0, "end")
        for it in ideas:
            self.ideas.append(it)
            tag = "📈 " if it.get("url") else "💡 "
            self.idea_list.insert("end", f"{tag}{it['title']}  —  {it.get('hook', '')}")

    def suggest_topics(self):
        niche = self.niche_var.get().strip()
        avoid = [i["title"] for i in self.ideas if not i.get("url")][-24:]

        def work():
            return script_gen.suggest_topics(self._llm(), niche, 12, avoid, log=self.log,
                                             cancel=self.cancel_flag.is_set)
        self.run_bg("Brainstorming topics", work, lambda r: r and self._show_ideas(r, append=bool(avoid)))

    def wiki_trending(self):
        self.run_bg("Loading Wikipedia most-read", lambda: sources.wikipedia_trending(),
                    lambda r: r and self._show_ideas(r))

    def use_idea(self):
        cur = self.idea_list.curselection()
        if not cur:
            return
        it = self.ideas[cur[0]]
        if it.get("url"):
            self.mode.set("link")
            self.link_var.set(it["url"])
            self._mode_changed()
            self.load_link()
        else:
            self.topic_var.set(it["title"])

    def load_link(self):
        url = self.link_var.get().strip()
        if not url:
            return

        def done(src):
            if src:
                self.source = src
                self.link_info.set(f"✓ {src['title']} — {len(src['sections'])} sections, "
                                   f"{sources.source_words(src):,} words")
        self.run_bg("Loading page", lambda: sources.load_source(url), done)

    def translate(self):
        if not self.project or not self.project.get("slides"):
            messagebox.showinfo("Translate", "Open or write a project first.")
            return
        lang = self.lang_var.get()
        if not messagebox.askyesno("Translate", f"Make a {lang} copy of “{self.project.get('title')}”?\n"
                                                f"The voices switch to {lang} ones."):
            return
        self.apply_slide(quiet=True)
        proj = copy.deepcopy(self.project)

        def work():
            return script_gen.translate_project(self._llm(), proj, lang, log=self.log,
                                                cancel=self.cancel_flag.is_set)

        def done(p):
            if not p:
                return
            v1, v2 = tts.LANGUAGE_VOICES.get(lang, tts.LANGUAGE_VOICES["English"])
            self.s.update(voice=v1, voice2=v2)
            self.rebuild_voice_list()
            self.set_project(p, os.path.join(PROJECTS_DIR, slugify(p["title"]) + "-" + lang.lower()))
            self.save_project(quiet=True)
            self.nb.select(self.tab_slides)
            self.log(f"Translated into {lang}. Check the slides, then render.")
        self.run_bg("Translating", work, done)

    def _hosts(self):
        fmt = {v: k for k, v in script_gen.FORMATS.items()}.get(self.fmt_var.get(), "narrator")
        names = [v.get().strip() for v in self.host_vars]
        defaults = ["Narrator", "Sam", "Riley"]
        names = [n or defaults[i] for i, n in enumerate(names)]
        return fmt, names

    def generate(self):
        cancel = self.cancel_flag.is_set
        mode = self.mode.get()
        minutes = 0 if self.auto_len_on.get() else max(1, int(self.min_var.get() or 10))
        fmt, hosts = self._hosts()
        aud, tone, extra = self.aud_var.get(), self.tone_var.get(), self.extra_var.get()
        lang, fc = self.lang_var.get(), self.fc_on.get()
        review = self.review_on.get()
        if mode == "own":
            text = self.own_text.get("1.0", "end").strip()
            if not text:
                messagebox.showinfo("Script", "Paste your script first.")
                return
            title = self.own_title.get().strip() or "My video"
            use = self.own_llm.get()

            def work():
                llm = self._llm() if use else None
                return script_gen.project_from_text(llm, text, title, log=self.log, cancel=cancel, use_llm=use)
        else:
            topic, url, text = self.topic_var.get().strip(), self.link_var.get().strip(), ""
            if mode == "topic" and not topic:
                messagebox.showinfo("Topic", "Type a topic, or pick one from the ideas list.")
                return
            if mode == "link" and not url:
                messagebox.showinfo("Link", "Paste a Wikipedia link or a web page address.")
                return
            if mode == "paste":
                text = self.own_text.get("1.0", "end").strip()
                if not text:
                    messagebox.showinfo("Article", "Paste the article text first.")
                    return
            focus = self.focus_var.get().strip()
            loaded = self.source if (mode == "link" and self.source and
                                     (self.source.get("url") or "").split("#")[0] in (url, url.split("#")[0])) \
                else None

            def work():
                src = None
                if mode == "link":
                    src = loaded or sources.load_source(url)
                elif mode == "paste":
                    src = sources.from_pasted(text, self.own_title.get().strip())
                ex = "; ".join(x for x in (extra, ("Focus: " + focus) if focus and mode == "link" else "") if x)
                t = topic if mode == "topic" else (self.own_title.get().strip() if mode == "paste" else "")
                return script_gen.generate_project(self._llm(), t or (src["title"] if src else topic), minutes,
                                                   aud, tone, ex, log=self.log,
                                                   progress=lambda p: self.progress(p, None), cancel=cancel,
                                                   source=src, fmt=fmt, speakers=hosts, language=lang,
                                                   factcheck=fc, photos=self.s.get("real_pictures", True),
                                                   fact_mode=self.FACT_MODES.get(self.fact_mode_var.get(), "fix"),
                                                   lessons=self.s.get("channel_lessons", "")
                                                   if self.s.get("use_lessons") else "",
                                                   review=self._review_outline if review else None,
                                                   verify_numbers=self.s.get("verify_numbers", True),
                                                   yt_meta=self.s.get("desc_ai", True),
                                                   open_question=self.s.get("open_question", False),
                                                   no_filler=self.s.get("no_filler", True),
                                                   analogies=self.s.get("analogies", True),
                                                   recap=self.s.get("recap", True))

        def done(proj):
            if not proj:
                return
            self.set_project(proj, os.path.join(PROJECTS_DIR, slugify(proj["title"])))
            self.save_project(quiet=True)
            self.nb.select(self.tab_slides)

        self.save_settings()
        self.run_bg("Writing script", work, done)

    # ------------------------------------------------------------ tab 2: slides
    def _build_slides_tab(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="2  Slides")
        self.tab_slides = f
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        self.slide_list = tk.Listbox(left, width=46, activestyle="none", font=(theme.FAMILY, 9),
                                     exportselection=False)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.slide_list.yview)
        self.slide_list.configure(yscrollcommand=sb.set)
        self.slide_list.pack(side="left", fill="y", expand=True)
        sb.pack(side="left", fill="y")
        self.slide_list.bind("<<ListboxSelect>>", lambda e: self.select_slide())
        btns = ttk.Frame(f)
        btns.pack(side="left", fill="y", padx=4)
        for txt, cmd in [("＋", self.add_slide), ("⧉", self.dup_slide), ("▲", lambda: self.move_slide(-1)),
                         ("▼", lambda: self.move_slide(1)), ("✕", self.del_slide)]:
            ttk.Button(btns, text=txt, width=3, command=cmd).pack(pady=2)

        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tr = ttk.Frame(right)
        tr.pack(fill="x", pady=(0, 6))
        ttk.Label(tr, text="Video title").pack(side="left")
        self.vtitle = tk.StringVar()
        self.vtitle_box = ttk.Combobox(tr, textvariable=self.vtitle, width=48)
        self.vtitle_box.pack(side="left", padx=4)
        ttk.Label(tr, text="Thumbnail text").pack(side="left", padx=(8, 0))
        self.vthumb = tk.StringVar()
        self.vthumb_box = ttk.Combobox(tr, textvariable=self.vthumb, width=20)
        self.vthumb_box.pack(side="left", padx=4)
        ttk.Button(tr, text="Preview thumbnail", command=self.preview_thumb).pack(side="left")
        self.canvas = tk.Label(right, background=theme.TROUGH, width=640, height=360)
        self.canvas.pack(anchor="w")
        info = ttk.Frame(right)
        info.pack(fill="x", pady=4)
        self.slide_info = tk.StringVar()
        ttk.Label(info, textvariable=self.slide_info, foreground=theme.MUTED, wraplength=760, justify="left").pack(side="left")
        ttk.Button(info, text="▶ Hear this slide", command=self.hear_slide).pack(side="right")
        ttk.Button(info, text="Preview", command=self.preview_slide).pack(side="right", padx=4)
        ttk.Button(info, text="Apply changes", command=self.apply_slide).pack(side="right")

        ed = ttk.Frame(right)
        ed.pack(fill="both", expand=True)
        r0 = ttk.Frame(ed)
        r0.pack(fill="x")
        ttk.Label(r0, text="Caption").pack(side="left")
        self.cap_var = tk.StringVar()
        ttk.Entry(r0, textvariable=self.cap_var, width=50).pack(side="left", padx=6)
        ttk.Label(r0, text="Section").pack(side="left", padx=(10, 0))
        self.sec_var = tk.StringVar()
        ttk.Entry(r0, textvariable=self.sec_var, width=28).pack(side="left", padx=6)
        ttk.Label(r0, text="Speaker").pack(side="left", padx=(10, 0))
        self.spk_var = tk.StringVar()
        self.spk_box = ttk.Combobox(r0, textvariable=self.spk_var, width=12)
        self.spk_box.pack(side="left", padx=6)
        self.comfy_slide = tk.BooleanVar()
        ttk.Checkbutton(r0, text="ComfyUI picture", variable=self.comfy_slide).pack(side="left")
        self.clip_slide = tk.BooleanVar()
        ttk.Checkbutton(r0, text="ComfyUI video clip", variable=self.clip_slide).pack(side="left", padx=6)
        ttk.Label(ed, text="Narration").pack(anchor="w", pady=(6, 0))
        self.narr = tk.Text(ed, height=4, wrap="word", font=(theme.FAMILY, 10))
        self.narr.pack(fill="x")
        sc = ttk.Frame(ed)
        sc.pack(fill="both", expand=True, pady=(6, 0))
        ttk.Label(sc, text="Scene (figures and props, JSON)").pack(anchor="w")
        self.scene = tk.Text(sc, height=8, wrap="none", font=(theme.MONO, 9))
        self.scene.pack(side="left", fill="both", expand=True)
        ttk.Label(sc, text=SCENE_HELP, foreground=theme.MUTED, wraplength=330, justify="left",
                  font=(theme.FAMILY, 8)).pack(side="left", padx=8, anchor="n")

    def refresh_list(self):
        self.slide_list.delete(0, "end")
        if not self.project:
            return
        t = 0.0
        for i, s in enumerate(self.project["slides"]):
            sec = (s.get("section") or "")[:16]
            spk = f"{s['speaker'][:8]}: " if len(self.project.get("speakers") or []) > 1 and s.get("speaker") else ""
            self.slide_list.insert("end", f"{i + 1:03d}  {fmt_ts(t)}  [{sec}] {spk}{s.get('caption', '')}")
            t += script_gen.word_count(s["narration"]) / script_gen.WORDS_PER_MIN * 60
        words = sum(script_gen.word_count(s["narration"]) for s in self.project["slides"])
        self.title_var.set(f"{self.project.get('title', '')}  —  {len(self.project['slides'])} slides, "
                           f"~{words / script_gen.WORDS_PER_MIN:.1f} min")

    def select_slide(self, idx=None):
        if idx is None:
            cur = self.slide_list.curselection()
            if not cur:
                return
            idx = cur[0]
        if self.sel is not None and self.sel != idx:
            self.apply_slide(quiet=True)
        self.sel = idx
        s = self.project["slides"][idx]
        self.cap_var.set(s.get("caption", ""))
        self.sec_var.set(s.get("section", ""))
        self.spk_box["values"] = self.project.get("speakers") or []
        self.spk_var.set(s.get("speaker", ""))
        self.comfy_slide.set(s.get("visual") == "comfy")
        self.clip_slide.set(bool(s.get("clip")))
        self.narr.delete("1.0", "end")
        self.narr.insert("1.0", s.get("narration", ""))
        self.scene.delete("1.0", "end")
        scene = {"figures": s.get("figures", []), "props": s.get("props", [])}
        if s.get("image_prompt"):
            scene["image_prompt"] = s["image_prompt"]
        self.scene.insert("1.0", json.dumps(scene, indent=1, ensure_ascii=False))
        info = f"Slide {idx + 1} · {script_gen.word_count(s['narration'])} words"
        fact = s.get("_fact")
        if isinstance(fact, dict):
            if fact.get("status") == "flagged":
                info += f"  ·  ⚠ fact check: {fact.get('problem', '')}  —  suggested: {fact.get('suggest', '')}"
            else:
                info += f"  ·  ✓ fact fixed: {fact.get('problem', '')}"
        self.slide_info.set(info)
        self.preview_slide()

    def apply_slide(self, quiet=False):
        if self.sel is None or not self.project:
            return
        s = self.project["slides"][self.sel]
        try:
            scene = json.loads(self.scene.get("1.0", "end") or "{}")
        except json.JSONDecodeError as e:
            if not quiet:
                messagebox.showerror("Scene", f"The scene isn't valid JSON:\n{e}")
            return
        s["caption"] = self.cap_var.get().strip()
        s["section"] = self.sec_var.get().strip()
        spk = self.spk_var.get().strip()
        if spk:
            s["speaker"] = spk
            if spk not in self.project.setdefault("speakers", []):
                self.project["speakers"].append(spk)
        else:
            s.pop("speaker", None)
        new_narr = " ".join(self.narr.get("1.0", "end").split())
        if new_narr != s.get("narration"):
            s.pop("_fact", None)  # you've rewritten it: the fact-check note no longer applies
        s["narration"] = new_narr
        s["figures"] = scene.get("figures", [])
        s["props"] = scene.get("props", [])
        s["image_prompt"] = scene.get("image_prompt", s.get("image_prompt", ""))
        if self.comfy_slide.get():
            s["visual"] = "comfy"
        else:
            s.pop("visual", None)
        if self.clip_slide.get():
            s["clip"] = True
        else:
            s.pop("clip", None)
        if not quiet:
            i = self.sel
            self.refresh_list()
            self.slide_list.selection_set(i)
            self.preview_slide()

    def preview_slide(self):
        if self.sel is None or not self.project:
            return
        s = dict(self.project["slides"][self.sel])
        try:
            sc = json.loads(self.scene.get("1.0", "end") or "{}")
            s.update(figures=sc.get("figures", []), props=sc.get("props", []))
        except json.JSONDecodeError:
            pass
        s["caption"] = self.cap_var.get()
        s["section"] = self.sec_var.get()
        s["speaker"] = self.spk_var.get().strip() or s.get("speaker")
        self._collect_settings()
        style = dict(style_from(dict(DEFAULTS, **self.s), self.project), preview=True)
        img = render_slide(s, style).resize((640, 360), Image.LANCZOS)
        self._preview_img = ImageTk.PhotoImage(img)
        self.canvas.configure(image=self._preview_img, width=640, height=360)

    def hear_slide(self):
        if self.sel is None:
            return
        text = " ".join(self.narr.get("1.0", "end").split())
        spk = self.spk_var.get().strip()
        speakers = (self.project or {}).get("speakers") or []
        i = speakers.index(spk) if spk in speakers else 0
        self._collect_settings()
        self._speak(text, [self.s["voice"], self.s.get("voice2"), self.s.get("voice3")][min(i, 2)])

    def _speak(self, text, voice=None):
        self._collect_settings()
        settings = copy.deepcopy(self.s)
        if voice:
            settings["voice"] = voice
        out = os.path.join(tempfile.gettempdir(), "stick_explainer_preview.wav")

        def work():
            tts.preview(settings, text, out, log=self.log)
            return out
        self.run_bg("Making voice preview", work, lambda p: p and play_wav(p))

    def _blank_slide(self):
        return {"section": self.sec_var.get() if self.sel is not None else "", "narration": "New slide.",
                "caption": "New slide", "figures": [{"pose": "explain", "expression": "happy"}], "props": []}

    def add_slide(self):
        if not self.project:
            self.new_project()
        i = (self.sel + 1) if self.sel is not None else len(self.project["slides"])
        self.project["slides"].insert(i, self._blank_slide())
        self.refresh_list()
        self.sel = None
        self.slide_list.selection_set(i)
        self.select_slide(i)

    def dup_slide(self):
        if self.sel is None:
            return
        self.apply_slide(quiet=True)
        self.project["slides"].insert(self.sel + 1, copy.deepcopy(self.project["slides"][self.sel]))
        self.refresh_list()

    def move_slide(self, d):
        if self.sel is None:
            return
        self.apply_slide(quiet=True)
        i, j = self.sel, self.sel + d
        sl = self.project["slides"]
        if 0 <= j < len(sl):
            sl[i], sl[j] = sl[j], sl[i]
            self.refresh_list()
            self.sel = j
            self.slide_list.selection_set(j)
            self.slide_list.see(j)

    def del_slide(self):
        if self.sel is None:
            return
        del self.project["slides"][self.sel]
        self.sel = None
        self.refresh_list()

    # ------------------------------------------------------------ tab 3: voice
    def _build_voice_tab(self):
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="3  Voice")
        self.tab_voice = f
        v = ttk.LabelFrame(f, text="Narrator", padding=10)
        v.pack(fill="x")
        fr = ttk.Frame(v)
        fr.grid(row=0, column=1, sticky="w", padx=6, pady=(0, 4))
        ttk.Label(v, text="Show voices").grid(row=0, column=0, sticky="w")
        self.voice_filter = tk.StringVar(value=self.s.get("voice_filter", "All"))
        vf = ttk.Combobox(fr, textvariable=self.voice_filter, state="readonly", width=22,
                          values=["All", "English (US)", "English (UK)", "Women", "Men", "Other languages",
                                  "Premium & cloned"])
        vf.pack(side="left")
        vf.bind("<<ComboboxSelected>>", lambda e: self.rebuild_voice_list())
        self.voice_count = tk.StringVar()
        ttk.Label(fr, textvariable=self.voice_count, foreground=theme.MUTED).pack(side="left", padx=10)
        self.voice_labels = [tk.StringVar(), tk.StringVar(), tk.StringVar()]
        self.voice_boxes = []
        for k, txt in enumerate(["Host 1 / narrator voice", "Host 2 voice", "Host 3 voice"]):
            ttk.Label(v, text=txt).grid(row=k + 1, column=0, sticky="w")
            box = ttk.Combobox(v, textvariable=self.voice_labels[k], width=60, state="readonly", height=20)
            box.grid(row=k + 1, column=1, sticky="w", padx=6, pady=3)
            ttk.Button(v, text="▶ Hear it", command=lambda k=k: self.hear_voice(k)).grid(row=k + 1, column=2,
                                                                                        padx=4)
            self.voice_boxes.append(box)
        self.voice_label = self.voice_labels[0]
        ttk.Label(v, text="Hosts 2 and 3 only speak in two- and three-host videos (or in your own "
                          "'Name: line' scripts, in order of who speaks first).", foreground=theme.MUTED).grid(
            row=4, column=1, sticky="w", padx=6)
        ttk.Label(v, text="Style").grid(row=5, column=0, sticky="w")
        if not hasattr(self, "style_var"):
            self.style_var = tk.StringVar()
        self.style_names = {k: d["name"] for k, d in tts.STYLES.items()}
        self.style_box = ttk.Combobox(v, textvariable=self.style_var, values=list(self.style_names.values()),
                                      state="readonly", width=30)
        self.style_box.grid(row=5, column=1, sticky="w", padx=6, pady=4)
        self.style_var.set(self.style_names.get(self.s.get("voice_style", "natural"), "Natural"))
        ttk.Label(v, text="Speed").grid(row=6, column=0, sticky="w")
        if not hasattr(self, "speed_var"):
            self.speed_var = tk.DoubleVar(value=float(self.s.get("tts_speed", 1.0)))
        sp = ttk.Frame(v)
        sp.grid(row=6, column=1, sticky="w", padx=6)
        ttk.Scale(sp, from_=0.75, to=1.5, variable=self.speed_var, length=240).pack(side="left")
        self.speed_lbl = ttk.Label(sp, text="")
        self.speed_lbl.pack(side="left", padx=6)
        self.speed_var.trace_add("write", lambda *a: self.speed_lbl.configure(text=f"{self.speed_var.get():.2f}×"))
        self.speed_lbl.configure(text=f"{self.speed_var.get():.2f}×")
        ttk.Label(v, text="Pause between slides (s)").grid(row=7, column=0, sticky="w")
        self.pause_var = tk.DoubleVar(value=float(self.s.get("pause_after", 0.45)))
        ttk.Spinbox(v, from_=0, to=3, increment=0.05, textvariable=self.pause_var, width=6).grid(
            row=7, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(v, text="Run voices on").grid(row=8, column=0, sticky="w")
        self.device_var = tk.StringVar(value=self.s.get("device", "auto"))
        ttk.Combobox(v, textvariable=self.device_var, values=["auto", "cuda", "cpu"], state="readonly",
                     width=8).grid(row=8, column=1, sticky="w", padx=6, pady=4)

        ttk.Label(v, text="Reading").grid(row=9, column=0, sticky="w")
        rd = ttk.Frame(v)
        rd.grid(row=9, column=1, columnspan=2, sticky="w", padx=6, pady=4)
        self.smart_var = tk.BooleanVar(value=self.s.get("smart_reading", True))
        ttk.Checkbutton(rd, text="Read like a narrator: says numbers, dates, money and abbreviations naturally, "
                                 "and pauses at ; : — … ( )", variable=self.smart_var).pack(side="left")
        self.emph_var = tk.BooleanVar(value=self.s.get("emphasis", True))
        ttk.Checkbutton(rd, text="Emphasis (a beat before “But…”, key numbers a little slower)",
                        variable=self.emph_var).pack(side="left", padx=(12, 0))
        ttk.Button(rd, text="Show what it'll say", style="Small.TButton", command=self.show_reading).pack(
            side="left", padx=8)
        self._voice_sound_vars()
        ttk.Label(v, text="Sound").grid(row=10, column=0, sticky="w")
        sd = ttk.Frame(v)
        sd.grid(row=10, column=1, columnspan=2, sticky="w", padx=6, pady=4)
        ttk.Label(sd, text="Voice polish").pack(side="left")
        ttk.Combobox(sd, textvariable=self.polish_var, values=list(self.POLISH), state="readonly", width=30).pack(
            side="left", padx=(4, 12))
        ttk.Checkbutton(sd, text="Smart pacing (key facts and answers slower, transitions quicker, a beat before "
                                 "reveals)", variable=self.pace_var).pack(side="left")
        ttk.Label(v, text="Listen back").grid(row=11, column=0, sticky="w")
        pc = ttk.Frame(v)
        pc.grid(row=11, column=1, columnspan=2, sticky="w", padx=6, pady=4)
        ttk.Checkbutton(pc, text="Check pronunciation after recording (speech-to-text listens and lists misread "
                                 "words)", variable=self.pronchk_var).pack(side="left")
        ttk.Label(pc, text="Accuracy").pack(side="left", padx=(12, 4))
        ttk.Combobox(pc, textvariable=self.pron_model_var, values=["base", "small", "medium"], state="readonly",
                     width=8).pack(side="left")
        self.pron_status = tk.StringVar()
        ttk.Label(pc, textvariable=self.pron_status, foreground=theme.MUTED).pack(side="left", padx=8)
        self.pron_install_btn = ttk.Button(pc, text="Install checker (~100 MB)", style="Small.TButton",
                                           command=self.install_pron_checker)
        self._pron_refresh()

        bl = ttk.LabelFrame(f, text="Signature voice — blend two Kokoro voices into one that's only yours", padding=10)
        bl.pack(fill="x", pady=(10, 0))
        kv = [(v, f"{n} · {tts.lang_label(l)} · {g}") for v, n, l, g in tts.KOKORO_VOICES]
        self._kokoro_names = {lab: v for v, lab in kv}
        a0, b0, w0 = tts.parse_blend((self.s.get("voice_blend") or "af_heart+af_bella@0.3"))
        self.blend_a = tk.StringVar(value=next((lab for v, lab in kv if v == a0), kv[0][1]))
        self.blend_b = tk.StringVar(value=next((lab for v, lab in kv if v == (b0 or "af_bella")), kv[1][1]))
        self.blend_w = tk.DoubleVar(value=w0 or 0.3)
        ttk.Combobox(bl, textvariable=self.blend_a, values=[l for _, l in kv], state="readonly", width=30,
                     height=20).pack(side="left")
        ttk.Label(bl, text="+").pack(side="left", padx=6)
        ttk.Combobox(bl, textvariable=self.blend_b, values=[l for _, l in kv], state="readonly", width=30,
                     height=20).pack(side="left")
        ttk.Scale(bl, from_=0.05, to=0.95, variable=self.blend_w, length=160).pack(side="left", padx=(12, 4))
        self.blend_lbl = ttk.Label(bl, width=12)
        self.blend_lbl.pack(side="left")
        upd = lambda *a: self.blend_lbl.configure(  # noqa: E731
            text=f"{round((1 - self.blend_w.get()) * 100)}% / {round(self.blend_w.get() * 100)}%")
        self.blend_w.trace_add("write", upd)
        upd()
        ttk.Button(bl, text="▶ Hear it", command=lambda: self._speak(
            "Hi! This is my signature voice for the channel.", self._blend_voice())).pack(side="left", padx=6)
        ttk.Button(bl, text="Use for host 1", style="Accent.TButton", command=self.use_blend).pack(side="left")

        c = ttk.LabelFrame(f, text="Clone a voice (free, on this PC — run install_voice_clone.bat once)",
                           padding=10)
        c.pack(fill="x", pady=10)
        self.clone_var = tk.StringVar(value=self.s.get("clone_sample", ""))
        ttk.Entry(c, textvariable=self.clone_var, width=70).pack(side="left")
        ttk.Button(c, text="Choose sample…", command=self.pick_clone).pack(side="left", padx=4)
        ttk.Label(c, text="10-20 s of clean speech, no music", foreground=theme.MUTED).pack(side="left", padx=8)

        p = ttk.LabelFrame(f, text="Premium cloud voices (your own API keys; keys stay in settings.json on "
                                   "this PC; you pay the provider)", padding=10)
        p.pack(fill="x")
        self.key_vars = {}
        cloud = self.s.setdefault("cloud", {})
        for i, (pid, info) in enumerate(tts.CLOUD.items()):
            cfg = cloud.setdefault(pid, {})
            ttk.Label(p, text=info["name"]).grid(row=i, column=0, sticky="w", pady=3)
            kv = tk.StringVar(value=cfg.get("key", ""))
            ttk.Entry(p, textvariable=kv, width=46, show="•").grid(row=i, column=1, padx=6)
            self.key_vars[pid] = {"key": kv}
            col = 2
            if "region" in info["needs"]:
                rv = tk.StringVar(value=cfg.get("region", "eastus"))
                ttk.Label(p, text="region").grid(row=i, column=col)
                ttk.Entry(p, textvariable=rv, width=10).grid(row=i, column=col + 1, padx=4)
                self.key_vars[pid]["region"] = rv
            ttk.Button(p, text="Get a key", command=lambda u=info["link"]: webbrowser.open(u)).grid(
                row=i, column=4, padx=4)
            ttk.Button(p, text="Load voices", command=lambda q=pid: self.load_cloud_voices(q)).grid(
                row=i, column=5)
        ttk.Label(p, text="OpenAI acting directions (optional, overrides the style)").grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.openai_style = tk.StringVar(value=self.s.get("openai_style", ""))
        ttk.Entry(p, textvariable=self.openai_style, width=90).grid(row=6, column=0, columnspan=6, sticky="w")
        pr = ttk.LabelFrame(f, text="Pronunciation fixes — one per line:  word = how to say it   "
                                    "(e.g.  GIF = jif,  Nguyen = win,  SQL = sequel)", padding=8)
        pr.pack(fill="x", pady=(10, 0))
        self.pron_box = tk.Text(pr, height=4, wrap="none", font=(theme.MONO, 10))
        self.pron_box.pack(side="left", fill="x", expand=True)
        self.pron_box.insert("1.0", "\n".join(f"{k} = {v}" for k, v in (self.s.get("pronunciations") or {}).items()))
        ttk.Button(pr, text="▶ Test", command=self.test_pron).pack(side="left", padx=6, anchor="n")
        self.cloud_voices = self.s.get("cloud_voice_cache", {})
        self.rebuild_voice_list()

    POLISH = {"Off (as recorded)": "off", "Clean — light touch (recommended)": "clean",
              "Warm — fuller, softer highs": "warm", "Crisp — clearer, brighter": "crisp",
              "Radio — punchy broadcast": "radio"}

    def _voice_sound_vars(self):
        """Shared by the Voice tab and Easy → More options."""
        if hasattr(self, "polish_var"):
            return
        cur = self.s.get("voice_polish", "clean")
        self.polish_var = tk.StringVar(value=next((k for k, v in self.POLISH.items() if v == cur),
                                                  "Clean — light touch (recommended)"))
        self.pace_var = tk.BooleanVar(value=self.s.get("smart_pacing", True))
        self.pronchk_var = tk.BooleanVar(value=self.s.get("pron_check", False))
        self.pron_model_var = tk.StringVar(value=self.s.get("pron_model", "small"))

    def _pron_refresh(self):
        from stickvid import pronounce
        if not hasattr(self, "pron_status"):
            return
        if pronounce.available():
            self.pron_status.set("✓ checker installed")
            self.pron_install_btn.pack_forget()
        else:
            self.pron_status.set("not installed yet —")
            self.pron_install_btn.pack(side="left")

    def install_pron_checker(self):
        from stickvid import pronounce
        if not messagebox.askyesno("Pronunciation checker",
                                   "Install the pronunciation checker (faster-whisper, about 100 MB)?\n\n"
                                   "It runs on your PC. The listening model (~250-500 MB) downloads the first "
                                   "time it's used."):
            return
        self.run_bg("Installing the pronunciation checker", lambda: pronounce.install(self.log),
                    lambda ok: (self._pron_refresh(), ok and self.pronchk_var.set(True)))

    def show_pron_issues(self, issues, project=None):
        """After a render: the words that came out wrong, each with a box to type how it should be said."""
        if not issues:
            return
        win = tk.Toplevel(self)
        win.title("Words to check")
        win.geometry(self._scaled(860, 560))
        ttk.Label(win, text=f"{len(issues)} word(s) didn't sound like the script", style="H.TLabel",
                  padding=(14, 12, 14, 2)).pack(anchor="w")
        ttk.Label(win, text="Type how each should be said (e.g. Nguyen → win), ▶ to hear it, then save. "
                            "The next render re-records only the slides that change. The listener can mishear "
                            "too, so leave a row empty to ignore it.", foreground=theme.MUTED, wraplength=820,
                  padding=(14, 0, 14, 8)).pack(anchor="w")
        outer = ttk.Frame(win, padding=(14, 0))
        outer.pack(fill="both", expand=True)
        cv = tk.Canvas(outer, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        g = ttk.Frame(cv)
        cv.create_window(0, 0, window=g, anchor="nw")
        g.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        for c, h in enumerate(["Slide", "Word", "Sounded like", "Say it like", ""]):
            ttk.Label(g, text=h, font=("", 10, "bold")).grid(row=0, column=c, sticky="w", padx=6, pady=4)
        known = self.s.get("pronunciations") or {}
        rows, seen = [], set()
        for x in issues:
            if x["word"].lower() in seen:
                continue
            seen.add(x["word"].lower())
            r = len(rows) + 1
            ttk.Label(g, text=str(x["slide"] + 1)).grid(row=r, column=0, sticky="w", padx=6)
            ttk.Label(g, text=x["word"]).grid(row=r, column=1, sticky="w", padx=6)
            ttk.Label(g, text=f"“{x['heard']}”", foreground=theme.MUTED).grid(row=r, column=2, sticky="w", padx=6)
            var = tk.StringVar(value=known.get(x["word"], ""))
            ttk.Entry(g, textvariable=var, width=24).grid(row=r, column=3, sticky="w", padx=6)
            ttk.Button(g, text="▶", width=3, command=lambda w=x["word"], v=var: self._speak(
                v.get().strip() or w)).grid(row=r, column=4, padx=4)
            rows.append((x["word"], var))
        bar = ttk.Frame(win, padding=14)
        bar.pack(fill="x")

        def save():
            table = dict(self.s.get("pronunciations") or {})
            n = 0
            for w, v in rows:
                if v.get().strip():
                    table[w] = v.get().strip()
                    n += 1
            self.s["pronunciations"] = table
            if hasattr(self, "pron_box"):
                self.pron_box.delete("1.0", "end")
                self.pron_box.insert("1.0", "\n".join(f"{k} = {v}" for k, v in table.items()))
            self.save_settings()
            self.log(f"Saved {n} pronunciation fix(es) — render again to re-record those slides")
            win.destroy()
        ttk.Button(bar, text="Save to my pronunciation list", style="Accent.TButton", command=save).pack(side="right")
        ttk.Button(bar, text="Close", command=win.destroy).pack(side="right", padx=8)

    SIGNATURE = "★ My signature voice"

    def _easy_voice_names(self):
        sig = [self.SIGNATURE] if self.s.get("voice_blend") else []
        flt = self.easy_vfilter.get() if hasattr(self, "easy_vfilter") else "Best picks"
        if flt == "Best picks" or not self.voice_map:
            return sig + list(self.EASY_VOICES)
        names = [label for label, vid in self.voice_map.items() if vid != "silent" and self._voice_keep(flt, vid, label)]
        return sig + names

    def _easy_voice_id(self):
        return self._easy_name_to_id(self.easy_voice.get()) or self.s.get("easy_voice_id") or "kokoro:af_heart"

    def _blend_voice(self):
        a = self._kokoro_names.get(self.blend_a.get(), "af_heart")
        b = self._kokoro_names.get(self.blend_b.get(), "af_bella")
        return tts.blend_id(a, b, self.blend_w.get())

    def use_blend(self):
        vid = self._blend_voice()
        self.s["voice_blend"] = vid.split(":", 1)[1]
        self.s["voice"] = vid
        self.voice_labels[0].set("")
        self.rebuild_voice_list()
        self.easy_voice_box["values"] = self._easy_voice_names()
        self.easy_voice.set(self.SIGNATURE)
        self.save_settings()
        self.log("Host 1 and the ★ Easy tab now use your signature voice.")

    def rebuild_voice_list(self):
        choices = [("silent", "Silent · preview timing only")]
        if self.s.get("voice_blend"):
            a, b, w = tts.parse_blend(self.s["voice_blend"])
            if b:
                choices.append((tts.blend_id(a, b, w), tts.blend_label(a, b, w)))
        choices += tts.mynah_voice_choices()
        choices += tts.local_voice_choices()
        if self.clone_var.get():
            choices.append((f"clone:{self.clone_var.get()}", f"Cloned · {os.path.basename(self.clone_var.get())}"
                                                             " · Chatterbox"))
        for pid in tts.CLOUD:
            choices += [tuple(x) for x in self.cloud_voices.get(pid, [])]
        self.voice_map = {label: vid for vid, label in choices}
        flt = self.voice_filter.get() if hasattr(self, "voice_filter") else "All"

        def keep(vid, label):
            return self._voice_keep(flt, vid, label)
        labels = [label for vid, label in choices if keep(vid, label)]
        self._finish_voice_list(choices, labels, flt)

    def _voice_keep(self, flt, vid, label):
        if flt == "All" or vid == "silent":
            return True
        if flt == "English (US)":
            return "English (US)" in label
        if flt == "English (UK)":
            return "English (UK)" in label
        low = label.lower()
        if flt == "Women":
            return "female" in low
        if flt == "Men":
            return "· male" in low or " male ·" in low
        if flt == "Other languages":
            return vid.split(":")[0] in ("kokoro", "piper") and "English" not in label
        if flt == "Premium & cloned":
            return vid.split(":")[0] in tuple(tts.CLOUD) + ("clone", "mynah")
        return True

    def _finish_voice_list(self, choices, labels, flt):
        if hasattr(self, "voice_count"):
            self.voice_count.set(f"{len(labels) - 1} voices" + ("" if flt == "All" else f" of {len(choices) - 1}"))
        for k, key, dflt in [(0, "voice", "kokoro:af_heart"), (1, "voice2", "kokoro:am_michael"),
                             (2, "voice3", "kokoro:bf_emma")]:
            cur_label = self.voice_labels[k].get()
            vals = labels + ([cur_label] if cur_label in self.voice_map and cur_label not in labels else [])
            self.voice_boxes[k]["values"] = vals
            if cur_label in self.voice_map:
                continue
            cur = self.s.get(key) or dflt
            label = next((l for l, v in self.voice_map.items() if v == cur), None)
            if label is None and cur.startswith("clone:"):
                label = next((l for l, v in self.voice_map.items() if v.startswith("clone:")), None)
            self.voice_labels[k].set(label or next(l for l, v in self.voice_map.items() if v == dflt))

    def show_reading(self):
        """Shows the current slide's narration (or a sample) the way the voice will actually say it."""
        from stickvid import speechtext
        self._collect_settings()
        text = ""
        if self.project and self.project.get("slides"):
            i = self.sel if self.sel is not None else 0
            text = self.project["slides"][min(i, len(self.project["slides"]) - 1)].get("narration", "")
        if not text.strip():
            text = ("In 1969, Apollo XI landed after a $25.4 billion program; Dr. Armstrong's first words came at "
                    "10:56 pm. By the 1970s, about 600 million people (20% of the world) had seen it… on TV!")
        lang = tts.voice_lang(self.s.get("voice", ""), self.s)
        text = tts.apply_pronunciations(text, self.s.get("pronunciations") or {})
        plan = tts.reading_plan(text, lang, self.s.get("smart_reading", True),
                                tts.style(self.s.get("voice_style"))["pause"], float(self.s.get("tts_speed", 1.0)),
                                emphasis=self.s.get("emphasis", True))
        win = tk.Toplevel(self)
        win.title("What the voice will say")
        win.geometry(self._scaled(760, 460))
        ttk.Label(win, text="Each line is spoken separately; the number is the pause after it. Key numbers and "
                            "exclamations are read a little slower.",
                  style="Sub.TLabel").pack(anchor="w", padx=12, pady=(12, 4))
        box = tk.Text(win, wrap="word", font=(theme.FAMILY, 11))
        box.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        for t, gap, *rest in plan:
            box.insert("end", f"{gap:4.2f}s   ", "gap")
            box.insert("end", t + ("   (a little slower)" if rest and rest[0] < 1 else "") + "\n")
        box.tag_configure("gap", foreground=theme.MUTED, font=(theme.MONO, 10))
        box.configure(state="disabled")
        if not self.s.get("smart_reading", True):
            ttk.Label(win, text="Narrator reading is off, so text is read as written.", foreground=theme.MUTED).pack(
                anchor="w", padx=12, pady=(0, 10))

    def pick_clone(self):
        p = filedialog.askopenfilename(filetypes=[("Audio", "*.wav *.mp3 *.flac"), ("All", "*.*")])
        if p:
            self.clone_var.set(p)
            self.s["voice"] = "clone:" + p
            self.voice_labels[0].set("")
            self.rebuild_voice_list()

    def load_cloud_voices(self, pid):
        self._collect_settings()
        settings = copy.deepcopy(self.s)

        def work():
            return tts.cloud_voice_choices(settings, pid)

        def done(v):
            if v is None:
                return
            self.cloud_voices[pid] = v
            self.s["cloud_voice_cache"] = self.cloud_voices
            self.rebuild_voice_list()
            self.log(f"{tts.CLOUD[pid]['name']}: {len(v)} voices added to the list")
        self.run_bg(f"Loading {tts.CLOUD[pid]['name']} voices", work, done)

    def test_pron(self):
        table = tts.parse_pronunciations(self.pron_box.get("1.0", "end"))
        if not table:
            return
        self._speak("Here's how I say them: " + ", ".join(tts.apply_pronunciations(w, table) for w in table) + ".")

    def hear_voice(self, k=0):
        label = self.voice_labels[k].get()
        name = label.split(" · ")[0]
        self._speak(f"Hi, I'm {name}. This is how I'll sound narrating your video, slide after slide.",
                    self.voice_map.get(label))

    # ------------------------------------------------------------ tab 4: look
    def _build_look_tab(self):
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="4  Look")
        self.tab_look = f
        a = ttk.LabelFrame(f, text="Slides", padding=10)
        a.pack(fill="x")
        if not hasattr(self, "theme_var"):
            self.theme_var = tk.StringVar(value=self.s["theme"])
        self.font_var = tk.StringVar(value=self.s["font"])
        self.accent_var = tk.StringVar(value=self.s.get("accent") or "")
        self.cap_on = tk.BooleanVar(value=self.s["show_captions"])
        self.sec_on = tk.BooleanVar(value=self.s["show_section"])
        self.ground_on = tk.BooleanVar(value=self.s["ground_line"])
        self.wobble_var = tk.DoubleVar(value=self.s["wobble"])
        ttk.Label(a, text="Theme").grid(row=0, column=0, sticky="w")
        ttk.Combobox(a, textvariable=self.theme_var, values=list(THEMES), state="readonly", width=16).grid(
            row=0, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(a, text="Font").grid(row=1, column=0, sticky="w")
        ttk.Combobox(a, textvariable=self.font_var, values=family_names(), state="readonly", width=22).grid(
            row=1, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(a, text="Accent color").grid(row=2, column=0, sticky="w")
        af = ttk.Frame(a)
        af.grid(row=2, column=1, sticky="w", padx=6)
        ttk.Entry(af, textvariable=self.accent_var, width=10).pack(side="left")
        ttk.Button(af, text="Pick…", command=self.pick_color).pack(side="left", padx=4)
        ttk.Label(af, text="(blank = theme default)", foreground=theme.MUTED).pack(side="left")
        ttk.Label(a, text="Hand-drawn wobble").grid(row=3, column=0, sticky="w")
        ttk.Scale(a, from_=0, to=2, variable=self.wobble_var, length=200).grid(row=3, column=1, sticky="w",
                                                                                 padx=6)
        ttk.Checkbutton(a, text="Show caption headline", variable=self.cap_on).grid(row=4, column=1, sticky="w")
        ttk.Checkbutton(a, text="Show section name", variable=self.sec_on).grid(row=5, column=1, sticky="w")
        ttk.Checkbutton(a, text="Floor under the figures", variable=self.ground_on).grid(row=6, column=1, sticky="w")
        self.seccol_on = tk.BooleanVar(value=self.s.get("section_colors", True))
        self.backdrop_on = tk.BooleanVar(value=self.s.get("backdrop", True))
        self.texture_on = tk.BooleanVar(value=self.s.get("texture", True))
        ttk.Checkbutton(a, text="New colour for each section (when accent is blank)", variable=self.seccol_on).grid(
            row=4, column=2, sticky="w", padx=(30, 0))
        ttk.Checkbutton(a, text="Soft lit background", variable=self.backdrop_on).grid(row=5, column=2, sticky="w",
                                                                                     padx=(30, 0))
        ttk.Checkbutton(a, text="Dotted paper texture", variable=self.texture_on).grid(row=6, column=2, sticky="w",
                                                                                     padx=(30, 0))
        ttk.Button(a, text="Preview current slide", command=lambda: (self.nb.select(self.tab_slides), self.preview_slide())
                   ).grid(row=7, column=1, sticky="w", pady=6)

        sm = ttk.LabelFrame(f, text="Smart layout", padding=10)
        sm.pack(fill="x", pady=(10, 0))
        self.bal_on = tk.BooleanVar(value=self.s.get("balanced", True))
        self.qa_on = tk.BooleanVar(value=self.s.get("combine_qa", True))
        self.autov_on = tk.BooleanVar(value=self.s.get("auto_visuals", True))
        ttk.Checkbutton(sm, text="Balanced layout — figure on the left, graphics toward the middle, big charts use "
                                 "the full width (no jumping from side to side)", variable=self.bal_on).pack(anchor="w")
        ttk.Checkbutton(sm, text="Join question-and-answer slides — the question shows first, then the answer "
                                 "builds in beside it (needs animation on)", variable=self.qa_on).pack(anchor="w")
        ttk.Checkbutton(sm, text="Add a graphic to plain slides that mention a number (68%, 1 in 4, $25 billion)",
                        variable=self.autov_on).pack(anchor="w")
        if not hasattr(self, "cam_on"):
            self.cam_on = tk.BooleanVar(value=self.s.get("camera_moves", False))
        self.icons_on = tk.BooleanVar(value=self.s.get("icons", True))
        self.kin_on = tk.BooleanVar(value=self.s.get("kinetic", True))
        rt = ttk.Frame(sm)
        rt.pack(anchor="w", pady=(0, 4))
        ttk.Label(rt, text="Graphics appear").pack(side="left")
        self.REVEAL = {"Early — up within a second and stay (recommended)": "early",
                       "When the narrator mentions them": "spoken", "All at once": "all"}
        self.reveal_var = tk.StringVar(value=next((k for k, v in self.REVEAL.items()
                                                   if v == self.s.get("reveal_timing", "early")),
                                                  next(iter(self.REVEAL))))
        ttk.Combobox(rt, textvariable=self.reveal_var, values=list(self.REVEAL), state="readonly", width=46).pack(
            side="left", padx=8)
        ttk.Checkbutton(sm, text="Moving text — big punchline words appear as they're spoken", variable=self.kin_on
                        ).pack(anchor="w")
        ttk.Checkbutton(sm, text="Camera moves — a gentle push toward the graphic when it appears", variable=self.cam_on
                        ).pack(anchor="w")
        ttk.Checkbutton(sm, text="Icon library — 2,000+ icons for things the built-in drawings don't cover, and a "
                                 "picture for slides that only have a stick figure (Lucide, free for monetized "
                                 "videos)", variable=self.icons_on).pack(anchor="w")

        b = ttk.LabelFrame(f, text="Pictures", padding=10)
        b.pack(fill="x", pady=10)
        self.img_mode = tk.StringVar(value=self.s["image_mode"])
        for val, txt in [("code", "Drawn stick figures (fast, consistent, no GPU)"),
                         ("mixed", "Drawn, plus ComfyUI for slides ticked 'Use ComfyUI'"),
                         ("comfy", "ComfyUI for every slide (slow; caption drawn on top)")]:
            ttk.Radiobutton(b, text=txt, variable=self.img_mode, value=val).pack(anchor="w")
        if not hasattr(self, "pics_on"):
            self.pics_on = tk.BooleanVar(value=self.s.get("real_pictures", True))
        ttk.Checkbutton(b, text="Mix in real pictures (Wikimedia Commons first, then NASA, Openverse, Smithsonian, The Met; free licenses, "
                                "credits added to the description)", variable=self.pics_on).pack(anchor="w", pady=(6, 0))
        if not hasattr(self, "wiki_on"):
            self.wiki_on = tk.BooleanVar(value=self.s.get("wiki_images", True))
        wr = ttk.Frame(b)
        wr.pack(anchor="w", pady=(2, 0))
        ttk.Checkbutton(wr, text="Also use pictures from the topic's Wikipedia article, on the slides they match — at "
                                 "most one slide in", variable=self.wiki_on).pack(side="left")
        self.wiki_every = tk.IntVar(value=int(self.s.get("wiki_images_every", 2)))
        ttk.Spinbox(wr, from_=1, to=10, textvariable=self.wiki_every, width=3).pack(side="left", padx=4)
        pr = ttk.Frame(b)
        pr.pack(anchor="w", pady=(6, 0))
        if not hasattr(self, "lots_on"):
            self.lots_on = tk.BooleanVar(value=self.s.get("picture_amount", "some") == "lots")
        ttk.Checkbutton(pr, text="Lots of pictures — plain slides also get a real photo that matches them",
                        variable=self.lots_on).pack(side="left")
        ttk.Label(pr, text="Photo style").pack(side="left", padx=(24, 6))
        self.PHOTO_STYLES = {"Mixed (recommended)": "mixed", "Taped frame": "framed", "Polaroid": "polaroid",
                             "Full screen": "full"}
        self.photo_style_var = tk.StringVar(value=next((k for k, v in self.PHOTO_STYLES.items()
                                                        if v == self.s.get("photo_style", "mixed")),
                                                       "Mixed (recommended)"))
        ttk.Combobox(pr, textvariable=self.photo_style_var, values=list(self.PHOTO_STYLES), state="readonly",
                     width=20).pack(side="left")
        self.people_on = tk.BooleanVar(value=self.s.get("photo_people", True))
        ttk.Checkbutton(b, text="Allow pictures of people (to show who they are; never children, never in the "
                                "thumbnail or as an endorsement)", variable=self.people_on).pack(anchor="w", pady=(2, 0))
        if not hasattr(self, "revpic_on"):
            self.revpic_on = tk.BooleanVar(value=self.s.get("review_pictures", True))
        ttk.Checkbutton(b, text="Let me check the pictures before the video is made (keep, swap or remove each "
                                "one; the render waits for you, also in batch and queue)",
                        variable=self.revpic_on).pack(anchor="w", pady=(2, 0))
        self.cap_photo_on = tk.BooleanVar(value=self.s.get("photo_captions", True))
        ttk.Checkbutton(b, text="Caption under each photo saying what it shows (from its description at the source)",
                        variable=self.cap_photo_on).pack(anchor="w", pady=(2, 0))
        self.cred_on = tk.BooleanVar(value=self.s.get("credits_on_screen", True))
        ttk.Checkbutton(b, text="Short credit in the corner of each photo (“Photo: Jane Doe · CC BY 4.0”; the full credit is in the description)",
                        variable=self.cred_on).pack(anchor="w", pady=(2, 0))
        self.sa_on = tk.BooleanVar(value=self.s.get("photo_allow_sa", False))
        ttk.Checkbutton(b, text="Also allow CC BY-SA (share-alike) pictures — more choice, but whether share-alike "
                                "applies to a whole video is legally unclear. Off = only public domain, CC0 and CC BY.",
                        variable=self.sa_on).pack(anchor="w", pady=(2, 0))
        ttk.Label(b, text="Every picture is checked: free for monetized videos, no personality-rights or trademark "
                          "warnings; each render saves picture_licenses.txt with the license of every picture.",
                  foreground=theme.MUTED).pack(anchor="w")
        sr = ttk.Frame(b)
        sr.pack(anchor="w", pady=(6, 0))
        ttk.Label(sr, text="When Wikimedia has nothing, also look in:").pack(side="left")
        self.src_vars = {}
        for k, txt in [("nasa", "NASA"), ("openverse", "Openverse"), ("smithsonian", "Smithsonian"),
                       ("met", "The Met")]:
            self.src_vars[k] = tk.BooleanVar(value=self.s.get("src_" + k, True))
            ttk.Checkbutton(sr, text=txt, variable=self.src_vars[k]).pack(side="left", padx=(10, 0))
        kr = ttk.Frame(b)
        kr.pack(anchor="w", pady=(2, 0))
        ttk.Label(kr, text="Smithsonian API key (free from api.data.gov/signup)").pack(side="left")
        self.si_key = tk.StringVar(value=self.s.get("si_api_key", ""))
        ttk.Entry(kr, textvariable=self.si_key, width=44, show="•").pack(side="left", padx=6)
        ttk.Label(b, text="NASA: public domain, no logos · Openverse: CC0 / public domain / CC BY for "
                          "commercial use, no logos · Smithsonian: CC0 only · The Met: public-domain "
                          "artworks. Each credit says which source it came from.",
                  foreground=theme.MUTED, wraplength=1100, justify="left").pack(anchor="w")
        cf = ttk.Frame(b)
        cf.pack(fill="x", pady=(8, 0))
        ttk.Label(cf, text="ComfyUI URL").pack(side="left")
        self.comfy_url = tk.StringVar(value=self.s["comfy_url"])
        ttk.Entry(cf, textvariable=self.comfy_url, width=26).pack(side="left", padx=6)
        ttk.Label(cf, text="Workflow (API format, with {{PROMPT}})").pack(side="left", padx=(12, 4))
        self.comfy_wf = tk.StringVar(value=self.s["comfy_workflow"])
        ttk.Entry(cf, textvariable=self.comfy_wf, width=40).pack(side="left")
        ttk.Button(cf, text="…", width=3, command=lambda: self.comfy_wf.set(
            filedialog.askopenfilename(filetypes=[("Workflow JSON", "*.json")]) or self.comfy_wf.get())
                   ).pack(side="left", padx=4)

        c = ttk.LabelFrame(f, text="Motion", padding=10)
        c.pack(fill="x")
        self.fade_var = tk.DoubleVar(value=self.s["fade"])
        self.zoom_on = tk.BooleanVar(value=self.s["slow_zoom"])
        ttk.Label(c, text="Fade-in per slide (s)").pack(side="left")
        ttk.Spinbox(c, from_=0, to=1, increment=0.05, textvariable=self.fade_var, width=6).pack(side="left",
                                                                                                padx=6)
        ttk.Checkbutton(c, text="Slow zoom (Ken Burns; renders slower)", variable=self.zoom_on).pack(
            side="left", padx=16)
        if not hasattr(self, "anim_on"):
            self.anim_on = tk.BooleanVar(value=self.s.get("animate", True))
        ttk.Checkbutton(c, text="Animate figures (blink, talk, gesture)", variable=self.anim_on).pack(
            side="left", padx=16)

        w = ttk.LabelFrame(f, text="ComfyUI video clips (e.g. Wan 2.2 image-to-video) — optional, slow", padding=10)
        w.pack(fill="x", pady=10)
        r1 = ttk.Frame(w)
        r1.pack(fill="x")
        ttk.Label(r1, text="ComfyUI folder (for Start/Stop)").pack(side="left")
        self.comfy_dir = tk.StringVar(value=self.s.get("comfy_dir", ""))
        ttk.Entry(r1, textvariable=self.comfy_dir, width=50).pack(side="left", padx=6)
        ttk.Button(r1, text="…", width=3, command=lambda: self.comfy_dir.set(
            filedialog.askdirectory() or self.comfy_dir.get())).pack(side="left")
        r2 = ttk.Frame(w)
        r2.pack(fill="x", pady=6)
        self.wan_mode = tk.StringVar(value=self.s.get("wan_mode", "off"))
        for val, txt in [("off", "Off"), ("sections", "Animate the first slide of each section"),
                         ("ticked", "Only slides I tick in the Slides tab")]:
            ttk.Radiobutton(r2, text=txt, variable=self.wan_mode, value=val).pack(side="left", padx=(0, 12))
        ttk.Label(r2, text="max clips").pack(side="left")
        self.wan_max = tk.IntVar(value=int(self.s.get("wan_max", 6)))
        ttk.Spinbox(r2, from_=1, to=50, textvariable=self.wan_max, width=5).pack(side="left", padx=4)
        r3 = ttk.Frame(w)
        r3.pack(fill="x")
        ttk.Label(r3, text="Video workflow (API format, with {{IMAGE}} in Load Image and {{PROMPT}})").pack(
            side="left")
        self.wan_wf = tk.StringVar(value=self.s.get("wan_workflow", ""))
        ttk.Entry(r3, textvariable=self.wan_wf, width=40).pack(side="left", padx=6)
        ttk.Button(r3, text="…", width=3, command=lambda: self.wan_wf.set(
            filedialog.askopenfilename(filetypes=[("Workflow JSON", "*.json")]) or self.wan_wf.get())).pack(
            side="left")

    def pick_color(self):
        c = colorchooser.askcolor(self.accent_var.get() or "#e4572e")[1]
        if c:
            self.accent_var.set(c)

    # ------------------------------------------------------------ tab 5: render
    def _build_render_tab(self):
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="5  Render")
        self.tab_render = f
        a = ttk.LabelFrame(f, text="Sound and output", padding=10)
        a.pack(fill="x")
        self.music_var = tk.StringVar(value=self.s.get("music_path", ""))
        self.music_vol = tk.DoubleVar(value=self.s.get("music_volume", 0.1))
        if not hasattr(self, "burn_on"):
            self.burn_on = tk.BooleanVar(value=self.s.get("burn_subtitles", False))
        self.norm_on = tk.BooleanVar(value=self.s.get("normalize_audio", True))
        self.enc_var = tk.StringVar(value=self.s.get("encoder", "auto"))
        ttk.Label(a, text="Background music").grid(row=0, column=0, sticky="w")
        self.music_choices = self._music_choices()
        if not hasattr(self, "music_label"):
            cur = next((l for l, v in self.music_choices.items() if v == self.music_var.get()),
                       self.music_var.get() or "No music")
            self.music_label = tk.StringVar(value=cur)
        mf = ttk.Frame(a)
        mf.grid(row=0, column=1, sticky="w", padx=6, pady=4)
        ttk.Combobox(mf, textvariable=self.music_label, values=list(self.music_choices), width=50).pack(side="left")
        ttk.Button(mf, text="Your file…", command=lambda: self.music_label.set(
            filedialog.askopenfilename(filetypes=[("Audio", "*.mp3 *.wav *.m4a *.ogg *.flac")]) or
            self.music_label.get())).pack(side="left", padx=4)
        ttk.Button(mf, text="▶", width=3, command=self.preview_music).pack(side="left")
        ttk.Label(a, text="Music volume").grid(row=1, column=0, sticky="w")
        ttk.Scale(a, from_=0, to=0.4, variable=self.music_vol, length=200).grid(row=1, column=1, sticky="w",
                                                                                padx=6)
        ttk.Checkbutton(a, text="Burn subtitles into the video (an .srt file is always made too)",
                        variable=self.burn_on).grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(a, text="Even out loudness (YouTube level, -16 LUFS)", variable=self.norm_on).grid(
            row=3, column=1, sticky="w")
        ttk.Label(a, text="Encoder").grid(row=4, column=0, sticky="w")
        ttk.Combobox(a, textvariable=self.enc_var, values=["auto", "nvenc", "x264"], state="readonly",
                     width=8).grid(row=4, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(a, text="Sound effects").grid(row=5, column=0, sticky="w")
        self.sfx_label = tk.StringVar(value=sfx.SFX_LEVELS.get(self.s.get("sfx", "subtle")))
        ttk.Combobox(a, textvariable=self.sfx_label, values=list(sfx.SFX_LEVELS.values()), state="readonly",
                     width=44).grid(row=5, column=1, sticky="w", padx=6, pady=4)
        xf = ttk.Frame(a)
        xf.grid(row=6, column=1, sticky="w", padx=6)
        self.thumb_on = tk.BooleanVar(value=self.s.get("make_thumbnail", True))
        self.shorts_on = tk.BooleanVar(value=self.s.get("make_shorts", True))
        self.thumb_on.trace_add("write", lambda *a: self.easy_thumb.get() != self.thumb_on.get() and
                                self.easy_thumb.set(self.thumb_on.get()))
        self.shorts_on.trace_add("write", lambda *a: self.extras_on.get() != self.shorts_on.get() and
                                 self.extras_on.set(self.shorts_on.get()))
        self.shorts_n = tk.IntVar(value=int(self.s.get("shorts_count", 3)))
        ttk.Checkbutton(xf, text="Make a thumbnail", variable=self.thumb_on).pack(side="left")
        ttk.Checkbutton(xf, text="Make Shorts:", variable=self.shorts_on).pack(side="left", padx=(16, 4))
        ttk.Spinbox(xf, from_=1, to=10, textvariable=self.shorts_n, width=4).pack(side="left")

        self._build_studiolab_box(f)

        y = ttk.LabelFrame(f, text="YouTube", padding=10)
        y.pack(fill="x", pady=(10, 0))
        ttk.Label(y, text="Google OAuth client file").pack(side="left")
        self.yt_secret = tk.StringVar(value=self.s.get("yt_client_secret", ""))
        ttk.Entry(y, textvariable=self.yt_secret, width=34).pack(side="left", padx=4)
        ttk.Button(y, text="…", width=3, command=lambda: self.yt_secret.set(
            filedialog.askopenfilename(filetypes=[("Client secret", "*.json")]) or self.yt_secret.get())).pack(
            side="left")
        ttk.Button(y, text="How to get it", command=lambda: messagebox.showinfo(
            "YouTube setup", youtube.__doc__.strip())).pack(side="left", padx=4)
        self.yt_status = tk.StringVar(value="Connected" if youtube.connected() else "Not connected")
        ttk.Button(y, text="Connect", command=self.yt_connect).pack(side="left", padx=(10, 2))
        ttk.Button(y, text="Disconnect", command=self.yt_disconnect).pack(side="left")
        ttk.Label(y, textvariable=self.yt_status, foreground=theme.OK).pack(side="left", padx=8)
        self.yt_privacy = tk.StringVar(value=self.s.get("yt_privacy", "private"))
        ttk.Combobox(y, textvariable=self.yt_privacy, values=youtube.PRIVACY + ["scheduled"], state="readonly",
                     width=10).pack(
            side="right")
        ttk.Button(y, text="⬆ Upload last render", command=self.yt_upload_last).pack(side="right", padx=6)

        b = ttk.Frame(f)
        b.pack(fill="x", pady=10)
        ttk.Button(b, text="🎬  Render video", style="Big.TButton", command=self.render).pack(side="left")
        ttk.Button(b, text="Slides only (PNG)", command=lambda: self.render(images_only=True)).pack(side="left",
                                                                                                   padx=8)
        ttk.Button(b, text="Stop", command=self.stop).pack(side="left")
        ttk.Button(b, text="Open output folder", command=self.open_output).pack(side="right")
        self.logbox = tk.Text(f, height=20, state="disabled", wrap="word", font=(theme.MONO, 9),
                              background=theme.LOG_BG, foreground="#d6d9e6", insertbackground="#d6d9e6", highlightthickness=0)
        self.logbox.pack(fill="both", expand=True)

    def _build_studiolab_box(self, f):
        """Where Studio Lab is, for the 🎹 Studio Lab music choices."""
        from stickvid import studiolab
        sl = ttk.LabelFrame(f, text="🎹 Studio Lab music — new, original music for every video (pick a 🎹 Studio "
                                    "Lab track above)", padding=10)
        sl.pack(fill="x", pady=(10, 0))
        self.sl_path = tk.StringVar(value=self.s.get("studiolab_path", ""))
        self.sl_credit = tk.BooleanVar(value=self.s.get("studiolab_credit", True))
        self.sl_status = tk.StringVar()
        r = ttk.Frame(sl)
        r.pack(fill="x")
        ttk.Label(r, text="Studio Lab folder").pack(side="left")
        ttk.Entry(r, textvariable=self.sl_path, width=60).pack(side="left", padx=6)

        def browse():
            d = filedialog.askdirectory(title="The Studio Lab folder (the one with studiolab.py)")
            if d:
                self.sl_path.set(d)
                refresh()
        ttk.Button(r, text="Browse…", command=browse).pack(side="left")
        ttk.Button(r, text="Find it", command=lambda: (self.sl_path.set(studiolab.find("")), refresh())).pack(
            side="left", padx=4)
        ttk.Label(sl, textvariable=self.sl_status, foreground=theme.MUTED, wraplength=1100, justify="left").pack(
            anchor="w", pady=(4, 0))
        ttk.Checkbutton(sl, text="Add “Music: original … made with Studio Lab” to the YouTube description",
                        variable=self.sl_credit).pack(anchor="w")

        def refresh(*a):
            d = studiolab.find(self.sl_path.get().strip())
            if d:
                py = studiolab.python_for(d)[0]
                own = "its own Python" if "runtime" in py else "Python at " + py
                self.sl_status.set(f"✓ Found Studio Lab in {d} (runs with {own}). The lead melody is left out "
                                   "under narration, and long videos get a few tracks joined with crossfades. "
                                   "About 1-2 minutes to make the music for a 10-minute video.")
            else:
                self.sl_status.set("Studio Lab not found. Install it (github.com/kefirman9000/studio-lab) or point "
                                   "to its folder. Until then the 🎹 choices fall back to the built-in music.")
        refresh()

    def preview_music(self):
        v = self.music_choices.get(self.music_label.get(), self.music_label.get())
        if not v:
            return
        if v.startswith("studiolab:"):
            from stickvid import studiolab
            d = studiolab.find(self.sl_path.get().strip() if hasattr(self, "sl_path") else "")
            if not d:
                messagebox.showinfo("Studio Lab", "Studio Lab wasn't found — set its folder in the Render tab.")
                return
            key = studiolab.choose(v.split(":", 1)[1], (self.project or {}).get("title", ""))
            tmp = os.path.join(tempfile.gettempdir(), "stick_studiolab_preview")
            os.makedirs(tmp, exist_ok=True)
            self.log("Making a short Studio Lab sample (about 20 seconds)…")
            self.run_side(lambda: studiolab.generate(d, key, 45, tmp, 7, self.log), lambda p: play_wav(p))
        elif v.startswith("builtin:"):
            out = os.path.join(tempfile.gettempdir(), f"stick_music_{v[8:]}.wav")
            self.run_side(lambda: sfx.make_music(v[8:], 12, out), lambda p: play_wav(p))
        elif v.lower().endswith(".wav"):
            play_wav(v)
        else:
            open_path(v)

    def yt_connect(self):
        self._collect_settings()
        secret = self.s.get("yt_client_secret", "")

        def work():
            self.yt, name = youtube.connect(secret, log=self.log)
            return name
        self.run_side(work, lambda name: self.yt_status.set(f"Connected: {name}"))

    def yt_disconnect(self):
        youtube.disconnect()
        self.yt = None
        self.yt_status.set("Not connected")

    def yt_upload_last(self):
        res = self.last_result
        if not res or not res.get("video") or not self.project:
            messagebox.showinfo("YouTube", "Render a video first.")
            return
        self._collect_settings()
        settings, proj, priv = copy.deepcopy(self.s), copy.deepcopy(self.project), self.yt_privacy.get()

        def work():
            return self._upload(self._youtube(settings), proj, res, priv, bool(res.get("shorts")),
                                lambda f: self.progress(f, "Uploading"), self.cancel_flag.is_set)
        self.run_bg("Uploading to YouTube", work,
                    lambda links: links and messagebox.showinfo("YouTube", "Uploaded:\n" + "\n".join(links)))

    def render(self, images_only=False):
        if not self.project or not self.project.get("slides"):
            messagebox.showinfo("Render", "Write or open a script first.")
            return
        self._apply_titles()
        self.apply_slide(quiet=True)
        self.save_project(quiet=True)
        self._collect_settings()
        self.save_settings()
        proj = copy.deepcopy(self.project)
        settings = copy.deepcopy(self.s)
        out = self.project_dir

        def work():
            return render_project(proj, settings, out, log=self.log, progress=self.progress,
                                  cancel=self.cancel_flag.is_set, only_images=images_only,
                                  review_pictures=self._review_pictures if settings.get("review_pictures") else None)

        def done(res):
            if res and res.get("video"):
                self.last_result = res
                if res.get("pron_issues"):
                    self.show_pron_issues(res["pron_issues"], proj)
                if messagebox.askyesno("Done", f"Video finished ({fmt_ts(res['duration'])}).\n\nOpen the folder?"):
                    open_path(os.path.dirname(res["video"]))
            elif res and res.get("images"):
                open_path(os.path.dirname(res["images"][0]))
        self.nb.select(self.tab_render)
        self.run_bg("Rendering", work, done)

    def open_output(self):
        if self.project_dir and os.path.isdir(self.project_dir):
            open_path(self.project_dir)

    # ------------------------------------------------------------ tab 6: batch
    BATCH_FILE = os.path.join(APP_DIR, "batch.json")

    def _build_batch_tab(self):
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="6  Batch")
        self.tab_batch = f
        ttk.Label(f, text="Make many videos in a row (e.g. overnight)", style="H.TLabel").pack(anchor="w")
        ttk.Label(f, text="One topic or link per line. Each video uses the choices on the ★ Easy tab "
                          "(length, who talks, voice, language, Shorts, YouTube upload).",
                  foreground=theme.MUTED).pack(anchor="w", pady=(2, 6))
        idf = ttk.LabelFrame(f, text="💡 Ideas from a topic — type a topic, get a whole batch of different videos",
                             padding=10)
        idf.pack(fill="x", pady=(0, 10))
        ttk.Label(idf, text="Topic").pack(side="left")
        self.idea_topic = tk.StringVar(value=self.s.get("idea_topic", ""))
        ent = ttk.Entry(idf, textvariable=self.idea_topic, width=38)
        ent.pack(side="left", padx=(6, 14))
        ent.bind("<Return>", lambda e: self.batch_topic_ideas())
        ttk.Label(idf, text="How many").pack(side="left")
        self.idea_n = tk.IntVar(value=int(self.s.get("idea_count", 10)))
        ttk.Spinbox(idf, from_=2, to=30, textvariable=self.idea_n, width=4).pack(side="left", padx=(6, 14))
        ttk.Label(idf, text="Angle").pack(side="left")
        self.idea_angle = tk.StringVar(value=self.s.get("idea_angle", "Mixed"))
        ttk.Combobox(idf, textvariable=self.idea_angle, values=list(script_gen.IDEA_ANGLES), state="readonly",
                     width=22).pack(side="left", padx=(6, 14))
        ttk.Button(idf, text="Suggest ideas", style="Accent.TButton", command=self.batch_topic_ideas).pack(
            side="left")

        ttk.Label(f, text="Or type your own: one topic or link per line", foreground=theme.MUTED).pack(anchor="w")
        self.batch_in = tk.Text(f, height=5, wrap="word", font=(theme.FAMILY, 10))
        self.batch_in.pack(fill="x")
        r = ttk.Frame(f)
        r.pack(fill="x", pady=6)
        ttk.Button(r, text="＋ Add to queue", command=self.batch_add).pack(side="left")
        ttk.Button(r, text="💡 Add 5 ideas", command=self.batch_ideas).pack(side="left", padx=6)
        ttk.Button(r, text="▶ Start batch", style="Big.TButton", command=self.batch_start).pack(side="left",
                                                                                               padx=(20, 4))
        ttk.Button(r, text="■ Stop after this video", command=self.batch_stop).pack(side="left")
        ttk.Button(r, text="Remove selected", command=self.batch_remove).pack(side="right")
        ttk.Button(r, text="Clear finished", command=self.batch_clear).pack(side="right", padx=6)
        ttk.Button(r, text="Retry failed", command=self.batch_retry).pack(side="right")
        self.batch_list = tk.Listbox(f, font=(theme.FAMILY, 10), activestyle="none")
        self.batch_list.pack(fill="both", expand=True)
        self.batch_list.bind("<Double-Button-1>", lambda e: self.batch_open())
        self.batch_items = []
        try:
            with open(self.BATCH_FILE, encoding="utf-8") as fh:
                self.batch_items = json.load(fh)
            for it in self.batch_items:
                if it.get("status") == "working":
                    it["status"] = "waiting"
        except Exception:
            pass
        self.batch_refresh()

    def batch_save(self):
        try:
            with open(self.BATCH_FILE, "w", encoding="utf-8") as fh:
                json.dump(self.batch_items, fh, indent=1)
        except OSError:
            pass

    def batch_refresh(self):
        icons = {"waiting": "⏳", "working": "⚙️", "done": "✅", "failed": "❌"}
        self.batch_list.delete(0, "end")
        for it in self.batch_items:
            extra = ""
            if it.get("status") == "done":
                extra = f"  →  {os.path.basename(it.get('video', ''))}" + (f"  {it['link']}" if it.get("link") else "")
            elif it.get("status") == "failed":
                extra = f"  ({it.get('error', '')[:80]})"
            self.batch_list.insert("end", f"{icons.get(it.get('status'), '?')}  {it['text'][:90]}{extra}")
        self.batch_save()
        waiting = sum(1 for it in self.batch_items if it.get("status") == "waiting")
        working = any(it.get("status") == "working" for it in self.batch_items)
        if hasattr(self, "queue_var"):
            self.queue_var.set((f"Queue: {waiting} waiting" if waiting else "") +
                               (" · making one now" if working else "") + (" — open ›" if waiting or working else ""))

    def batch_add(self):
        lines = [l.strip() for l in self.batch_in.get("1.0", "end").splitlines() if l.strip()]
        self.batch_items += [{"text": l, "status": "waiting"} for l in lines]
        self.batch_in.delete("1.0", "end")
        self.batch_refresh()

    def batch_ideas(self):
        url, niche = self.ollama_url.get().strip(), self.niche_var.get().strip()
        avoid = [it["text"] for it in self.batch_items][-30:]

        def work():
            llm = script_gen.Ollama(url)
            llm.auto_model(self.model_var.get().strip(), log=self.log)
            return script_gen.suggest_topics(llm, niche, 5, avoid, log=self.log)

        def done(ideas):
            for i in ideas or []:
                self.batch_items.append({"text": i["title"], "status": "waiting"})
            self.batch_refresh()
        self.run_bg("Thinking of ideas", work, done)

    def batch_topic_ideas(self):
        topic = self.idea_topic.get().strip()
        if not topic:
            messagebox.showinfo("Ideas", "Type a topic first, e.g. “Ancient Rome”, “personal finance” or “black holes”.")
            return
        try:
            n = max(2, min(30, int(self.idea_n.get())))
        except (tk.TclError, ValueError):
            n = 10
        angle = self.idea_angle.get()
        self.s.update(idea_topic=topic, idea_count=n, idea_angle=angle)
        url = self.ollama_url.get().strip()
        avoid = ([it["text"] for it in self.batch_items] + getattr(self, "_shown_ideas", []))[-60:]

        def work():
            llm = script_gen.Ollama(url)
            llm.auto_model(self.model_var.get().strip(), log=self.log)
            ideas = script_gen.ideas_from_topic(llm, topic, n, angle, avoid, log=self.log)
            if len(ideas) < n:  # small models sometimes stop short: ask once more for the rest
                more = script_gen.ideas_from_topic(llm, topic, n - len(ideas), angle,
                                                   avoid + [i["title"] for i in ideas], log=self.log)
                ideas += more
            return ideas[:n]
        self.run_bg(f"Thinking of {n} video ideas about {topic}", work, self._pick_ideas)

    def _pick_ideas(self, ideas):
        if not ideas:
            messagebox.showinfo("Ideas", "The AI writer didn't come up with ideas. Is Ollama running? Try again.")
            return
        self._shown_ideas = (getattr(self, "_shown_ideas", []) + [i["title"] for i in ideas])[-60:]
        win = tk.Toplevel(self)
        win.title(f"{len(ideas)} video ideas")
        win.geometry(self._scaled(900, 560))
        win.transient(self)
        ttk.Label(win, text="Untick any you don't want, then add them to the batch.", style="H.TLabel").pack(
            anchor="w", padx=14, pady=(14, 6))
        outer = ttk.Frame(win)
        outer.pack(fill="both", expand=True, padx=14)
        cv = tk.Canvas(outer, highlightthickness=0, background=theme.BG)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        wid = cv.create_window((0, 0), window=inner, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfigure(wid, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        cv.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units"))
        win.bind("<Destroy>", lambda e: cv.unbind_all("<MouseWheel>") if e.widget is win else None)
        picks = []
        for k, idea in enumerate(ideas):
            var = tk.BooleanVar(value=True)
            row = ttk.Frame(inner, padding=(0, 4))
            row.pack(fill="x")
            ttk.Checkbutton(row, text=f"{k + 1}.  {idea['title']}", variable=var).pack(anchor="w")
            if idea.get("hook"):
                ttk.Label(row, text=idea["hook"], foreground=theme.MUTED, wraplength=self._px(800)).pack(
                    anchor="w", padx=(30, 0))
            picks.append((var, idea))
        bar = ttk.Frame(win, padding=14)
        bar.pack(fill="x")

        def set_all(v):
            for var, _ in picks:
                var.set(v)

        def add(start=False):
            chosen = [i for var, i in picks if var.get()]
            self.batch_items += [{"text": i["title"], "status": "waiting"} for i in chosen]
            self.batch_refresh()
            win.destroy()
            self.log(f"Added {len(chosen)} ideas to the batch.")
            if start and chosen:
                self.batch_start()
        ttk.Button(bar, text="All", style="Small.TButton", command=lambda: set_all(True)).pack(side="left")
        ttk.Button(bar, text="None", style="Small.TButton", command=lambda: set_all(False)).pack(side="left", padx=6)
        ttk.Button(bar, text="Add and start the batch", style="Accent.TButton",
                   command=lambda: add(True)).pack(side="right")
        ttk.Button(bar, text="Add to batch", command=add).pack(side="right", padx=8)
        ttk.Button(bar, text="More ideas…", command=lambda: (win.destroy(), self.batch_topic_ideas())).pack(
            side="right")

    def batch_remove(self):
        for i in sorted(self.batch_list.curselection(), reverse=True):
            if self.batch_items[i].get("status") != "working":
                del self.batch_items[i]
        self.batch_refresh()

    def batch_clear(self):
        self.batch_items = [it for it in self.batch_items if it.get("status") != "done"]
        self.batch_refresh()

    def batch_retry(self):
        for it in self.batch_items:
            if it.get("status") == "failed":
                it["status"] = "waiting"
        self.batch_refresh()

    def batch_open(self):
        cur = self.batch_list.curselection()
        if cur and self.batch_items[cur[0]].get("video"):
            open_path(os.path.dirname(self.batch_items[cur[0]]["video"]))

    def batch_stop(self):
        self.batch_running = False
        self.log("Batch will stop after the current video (⏹ Stop current job stops right away).")

    def batch_start(self, quiet=False):
        if self.busy or self.batch_running:
            return
        if not any(it.get("status") == "waiting" for it in self.batch_items):
            if not quiet:
                messagebox.showinfo("Batch", "Add some topics or links to the queue first.")
            return
        opts = dict(self.easy_options(), review=False, check_slides=False)  # batch runs unattended
        self._collect_settings()
        self.save_settings()
        settings = copy.deepcopy(self.s)
        cancel = self.cancel_flag.is_set
        self.batch_running = True

        def refresh():
            self.q.put(("call", self.batch_refresh))

        def work():
            done_n = 0
            while self.batch_running and not cancel():
                it = next((x for x in self.batch_items if x.get("status") == "waiting"), None)
                if it is None:
                    break
                it["status"] = "working"
                refresh()
                n_left = sum(1 for x in self.batch_items if x.get("status") in ("waiting", "working"))
                try:
                    item_opts = dict(opts, **(it.get("opts") or {}), review=False, check_slides=False)
                    res = self.make_video_job(it["text"], item_opts, settings,
                                              lambda m: self.log(f"[batch, {n_left} left] {m}"),
                                              lambda f, m=None: self.progress(f, m), cancel)
                    it.update(status="done", video=res["video"], link=(res.get("links") or [""])[0])
                    if res.get("related"):
                        self.q.put(("call", lambda r=res["related"]: self._show_related(r)))
                    self.last_result = res
                    done_n += 1
                except Exception as e:
                    if cancel() or "Cancelled" in str(e) or isinstance(e, Cancelled):
                        it["status"] = "waiting"
                        refresh()
                        break
                    it.update(status="failed", error=str(e)[:200])
                    self.log(f"Batch item failed: {e}")
                refresh()
            return done_n

        def done(n):
            self.batch_running = False
            self.batch_refresh()
            if n:
                self.log(f"Batch finished {n} video(s).")
            if not self.cancel_flag.is_set():
                self._queue_next()  # anything added in the last moments
        self.run_bg("Running batch", work, done)

    # ------------------------------------------------------------ tab 7: channel
    def _build_channel_tab(self):
        outer = ttk.Frame(self.nb, padding=10)
        self.nb.add(outer, text="7  Channel")
        self.tab_channel = outer
        left = ttk.Frame(outer)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(outer)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))

        # hosts
        h = ttk.LabelFrame(left, text="Recurring hosts — the same look in every video", padding=8)
        h.pack(fill="x")
        looks = self.s.get("host_looks") or [dict(x) for x in DEFAULT_LOOKS]
        while len(looks) < 3:
            looks.append(dict(DEFAULT_LOOKS[len(looks)]))
        self.look_vars = []
        for k in range(3):
            lk = looks[k]
            row = ttk.Frame(h)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=f"Host {k + 1}", width=7).pack(side="left")
            name_lbl = ttk.Label(row, textvariable=self.host_vars[k], width=12, foreground=theme.MUTED)
            name_lbl.pack(side="left")
            col = tk.StringVar(value=lk.get("color", "#1f6feb"))
            sw = tk.Label(row, text="   ", background=col.get(), relief="groove", width=3)
            sw.pack(side="left", padx=4)

            def pick(c=col, w=sw):
                v = colorchooser.askcolor(c.get())[1]
                if v:
                    c.set(v)
                    w.configure(background=v)
            ttk.Button(row, text="Color…", command=pick).pack(side="left")
            acc = tk.StringVar(value=lk.get("accessory", "none"))
            ttk.Combobox(row, textvariable=acc, values=ACCESSORIES, state="readonly", width=11).pack(side="left",
                                                                                                    padx=6)
            body = tk.BooleanVar(value=bool(lk.get("body_color")))
            ttk.Checkbutton(row, text="colored body", variable=body).pack(side="left")
            self.look_vars.append({"color": col, "accessory": acc, "body_color": body})
        hr = ttk.Frame(h)
        hr.pack(fill="x", pady=(4, 0))
        self.looks_on = tk.BooleanVar(value=self.s.get("use_host_looks", True))
        self.names_on = tk.BooleanVar(value=self.s.get("show_host_names", False))
        ttk.Checkbutton(hr, text="Use host looks", variable=self.looks_on).pack(side="left")
        ttk.Checkbutton(hr, text="Show names under hosts", variable=self.names_on).pack(side="left", padx=10)
        ttk.Button(hr, text="Preview on current slide", command=lambda: (self.nb.select(self.tab_slides),
                                                                         self.preview_slide())).pack(side="right")

        # branding
        b = ttk.LabelFrame(left, text="Branding", padding=8)
        b.pack(fill="x", pady=8)
        self.chan_name = tk.StringVar(value=self.s.get("channel_name", ""))
        self.logo_path = tk.StringVar(value=self.s.get("logo_path", ""))
        self.intro_on = tk.BooleanVar(value=self.s.get("intro", False))
        self.tagline = tk.StringVar(value=self.s.get("intro_tagline", ""))
        self.outro_on = tk.BooleanVar(value=self.s.get("outro", False))
        self.outro_title = tk.StringVar(value=self.s.get("outro_title", "Thanks for watching!"))
        self.outro_bubble = tk.StringVar(value=self.s.get("outro_bubble", "Subscribe for more!"))
        self.outro_line = tk.StringVar(value=self.s.get("outro_line", DEFAULTS["outro_line"]))
        self.outro_secs = tk.IntVar(value=int(self.s.get("outro_seconds", 12)))
        self.wm_on = tk.BooleanVar(value=self.s.get("watermark", False))
        grid = [("Channel name", ttk.Entry(b, textvariable=self.chan_name, width=36)),
                ("Logo (PNG)", None), ("", None), ("Intro tagline", ttk.Entry(b, textvariable=self.tagline, width=36)),
                ("", None), ("Outro title", ttk.Entry(b, textvariable=self.outro_title, width=36)),
                ("Outro bubble", ttk.Entry(b, textvariable=self.outro_bubble, width=36)),
                ("Outro spoken line", ttk.Entry(b, textvariable=self.outro_line, width=60))]
        for r, (lab, w) in enumerate(grid):
            if lab:
                ttk.Label(b, text=lab).grid(row=r, column=0, sticky="w", pady=2)
            if w is not None:
                w.grid(row=r, column=1, sticky="w", padx=6, pady=2)
        lf = ttk.Frame(b)
        lf.grid(row=1, column=1, sticky="w", padx=6)
        ttk.Entry(lf, textvariable=self.logo_path, width=30).pack(side="left")
        ttk.Button(lf, text="…", width=3, command=lambda: self.logo_path.set(filedialog.askopenfilename(
            filetypes=[("Image", "*.png *.jpg *.jpeg")]) or self.logo_path.get())).pack(side="left", padx=4)
        ck = ttk.Frame(b)
        ck.grid(row=2, column=1, sticky="w", padx=6)
        ttk.Checkbutton(ck, text="3-second intro", variable=self.intro_on).pack(side="left")
        ttk.Checkbutton(ck, text="Watermark in the corner", variable=self.wm_on).pack(side="left", padx=10)
        ok = ttk.Frame(b)
        ok.grid(row=4, column=1, sticky="w", padx=6)
        ttk.Checkbutton(ok, text="End screen (outro) for", variable=self.outro_on).pack(side="left")
        ttk.Spinbox(ok, from_=5, to=20, textvariable=self.outro_secs, width=4).pack(side="left", padx=4)
        ttk.Label(ok, text="seconds — add the video/subscribe elements over the dashed boxes in YouTube Studio",
                  foreground=theme.MUTED).pack(side="left")

        # schedule
        sc = ttk.LabelFrame(left, text="Upload schedule (choose “scheduled” when uploading)", padding=8)
        sc.pack(fill="x")
        ttk.Label(sc, text="Publish at").pack(side="left")
        self.sched_time = tk.StringVar(value=self.s.get("yt_schedule_time", "17:00"))
        ttk.Combobox(sc, textvariable=self.sched_time, width=6,
                     values=[f"{h:02d}:00" for h in range(24)] + [f"{h:02d}:30" for h in range(24)]).pack(side="left",
                                                                                                        padx=4)
        ttk.Label(sc, text="every").pack(side="left")
        self.sched_every = tk.IntVar(value=int(self.s.get("yt_every_days", 1)))
        ttk.Spinbox(sc, from_=1, to=14, textvariable=self.sched_every, width=4).pack(side="left", padx=4)
        ttk.Label(sc, text="day(s)").pack(side="left")
        self.slot_lbl = tk.StringVar()
        ttk.Label(sc, textvariable=self.slot_lbl, foreground=theme.OK).pack(side="left", padx=12)
        ttk.Button(sc, text="Reset", command=self.reset_slots).pack(side="right")
        self.refresh_slot_label()

        # analytics + lessons
        a = ttk.LabelFrame(right, text="Learn from my videos (YouTube Analytics)", padding=8)
        a.pack(fill="both", expand=True)
        ar = ttk.Frame(a)
        ar.pack(fill="x")
        ttk.Button(ar, text="📊 Check my uploaded videos", command=self.check_analytics).pack(side="left")
        ttk.Button(ar, text="✎ Write lessons with Ollama", command=self.write_lessons).pack(side="left", padx=6)
        ttk.Label(a, text="Retention data appears a day or two after a video gets views.", foreground=theme.MUTED).pack(
            anchor="w", pady=(4, 2))
        self.an_list = tk.Listbox(a, height=10, font=(theme.MONO, 9), activestyle="none")
        self.an_list.pack(fill="both", expand=True)
        self.an_rows = []
        ttk.Label(a, text="Lessons (edit freely) — added to every new script when ticked:").pack(anchor="w",
                                                                                                pady=(8, 2))
        self.lessons_box = tk.Text(a, height=7, wrap="word", font=(theme.FAMILY, 10))
        self.lessons_box.pack(fill="x")
        self.lessons_box.insert("1.0", self.s.get("channel_lessons", ""))
        self.lessons_on = tk.BooleanVar(value=self.s.get("use_lessons", True))
        ttk.Checkbutton(a, text="Use these lessons when writing scripts", variable=self.lessons_on).pack(anchor="w")

    def refresh_slot_label(self):
        if not hasattr(self, "slot_lbl"):
            return
        try:
            nxt = youtube.next_slots(dict(self.s, yt_schedule_time=self.sched_time.get(),
                                          yt_every_days=self.sched_every.get()), 1)[0]
            self.slot_lbl.set(f"Next free slot: {nxt:%a %b %d, %H:%M}")
        except Exception:
            self.slot_lbl.set("Time must look like 17:00")

    def reset_slots(self):
        self.s.pop("yt_last_slot", None)
        self.refresh_slot_label()

    def check_analytics(self):
        self._collect_settings()
        settings = copy.deepcopy(self.s)

        def work():
            return analytics.build_report(self._youtube(settings), log=self.log)

        def done(rows):
            if rows is None:
                return
            self.an_rows = rows
            self.an_list.delete(0, "end")
            if not rows:
                self.an_list.insert("end", "No uploads from this app yet.")
            for r in rows:
                a = r.get("analysis")
                head = f"{r['title'][:38]:38}  {r['views']:>7} views  {r['avg_pct']:>5}% avg"
                self.an_list.insert("end", head + (f"  {a['retention_30s']}% at 30s" if a and a["retention_30s"]
                                                   is not None else "  (no retention data yet)"))
                for w in (a or {}).get("worst_drops", []):
                    self.an_list.insert("end", f"    -{w['drop']}% at {w['at_seconds']}s, slide {w['slide']}: "
                                               f"{w['narration'][:70]}")
        self.run_bg("Reading YouTube Analytics", work, done)

    def write_lessons(self):
        if not any(r.get("analysis") for r in self.an_rows):
            messagebox.showinfo("Lessons", "Press “Check my uploaded videos” first (and wait until videos have "
                                           "retention data).")
            return
        rows = copy.deepcopy(self.an_rows)

        def done(text):
            if text:
                self.lessons_box.delete("1.0", "end")
                self.lessons_box.insert("1.0", text)
                self.save_settings()
        self.run_bg("Writing lessons", lambda: analytics.lessons_from(self._llm(), rows, log=self.log), done)

    # ------------------------------------------------------------ self-test
    def _offer_selftest(self):
        self.s["selftest_offered"] = True
        self.save_settings()
        if messagebox.askyesno("Welcome to Stick Explainer",
                               "Run a quick check of your setup?\n\nIt tests the AI writer, the voice and video "
                               "making, and makes a 10-second test video. The first time it also downloads the "
                               "voice (about 330 MB). Takes a minute or two."):
            self.open_selftest(start=True)

    def open_selftest(self, start=True):
        win = tk.Toplevel(self)
        win.title("Check my setup")
        win.geometry(self._scaled(980, 620))
        top = ttk.Frame(win, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="Checking everything Stick Explainer needs…", style="H.TLabel").pack(side="left")
        summary = tk.StringVar(value="")
        ttk.Label(top, textvariable=summary).pack(side="right")
        cols = ("result", "details")
        tree = ttk.Treeview(win, columns=cols, show="tree headings", height=18)
        tree.heading("#0", text="Check")
        tree.heading("result", text="Result")
        tree.heading("details", text="Details / how to fix")
        tree.column("#0", width=230)
        tree.column("result", width=90, anchor="center")
        tree.column("details", width=620)
        tree.pack(fill="both", expand=True, padx=10)
        try:
            tree.tag_configure("fail", background="#4a2326" if theme.DARK else "#ffd9d6")
            tree.tag_configure("warn", background="#4a3f16" if theme.DARK else "#fff3c4")
            tree.tag_configure("ok", background="#1d3b26" if theme.DARK else "#e3f6e6")
        except tk.TclError:
            pass
        bf = ttk.Frame(win, padding=10)
        bf.pack(fill="x")
        state = {"results": [], "video": None}
        label = {"ok": "✅ OK", "warn": "⚠️ Note", "fail": "❌ Problem", "skip": "— Skipped"}

        def add_row(r):
            detail = r["detail"]
            if r.get("fix") and r["status"] in ("warn", "fail"):
                detail += "   →  " + r["fix"]
            tree.insert("", "end", text=r["name"], values=(label.get(r["status"], r["status"]), detail),
                        tags=(r["status"],))
            state["results"].append(r)

        def done(res):
            if res is None:
                summary.set("Stopped")
                return
            _, video = res
            state["video"] = video
            n_fail = sum(1 for r in state["results"] if r["status"] == "fail")
            n_warn = sum(1 for r in state["results"] if r["status"] == "warn")
            summary.set("All good — you're ready to make videos!" if not n_fail else
                        f"{n_fail} problem(s), {n_warn} note(s) — see the red rows")
            if video:
                open_btn.configure(state="normal")

        def run():
            for item in tree.get_children():
                tree.delete(item)
            state["results"].clear()
            summary.set("Running…")
            self._collect_settings()
            settings = copy.deepcopy(dict(DEFAULTS, **self.s))
            self.run_bg("Checking your setup",
                        lambda: selftest.run_all(settings, log=self.log,
                                                 on_result=lambda r: self.q.put(("call", lambda r=r: add_row(r))),
                                                 cancel=self.cancel_flag.is_set), done)

        def copy_diag():
            self.logbox.configure(state="normal")
            tail = self.logbox.get("1.0", "end")[-4000:]
            self.logbox.configure(state="disabled")
            text = selftest.diagnostics(dict(DEFAULTS, **self.s), state["results"], tail)
            win.clipboard_clear()
            win.clipboard_append(text)
            messagebox.showinfo("Copied", "Diagnostics copied. Paste them (Ctrl+V) into a message to get help.",
                                parent=win)

        ttk.Button(bf, text="▶ Run again", command=run).pack(side="left")
        ttk.Button(bf, text="📋 Copy diagnostics", command=copy_diag).pack(side="left", padx=6)
        open_btn = ttk.Button(bf, text="🎬 Open test video", state="disabled",
                              command=lambda: state["video"] and open_path(state["video"]))
        open_btn.pack(side="left")
        ttk.Button(bf, text="Close", command=win.destroy).pack(side="right")
        if start:
            run()

    # ------------------------------------------------------------ settings / projects
    def _collect_settings(self):
        s = self.s
        if hasattr(self, "voice_label"):
            for k, key in enumerate(("voice", "voice2", "voice3")):
                s[key] = self.voice_map.get(self.voice_labels[k].get(), s.get(key) or "kokoro:af_heart")
            inv = {v: k for k, v in self.style_names.items()}
            s["voice_style"] = inv.get(self.style_var.get(), "natural")
            s["tts_speed"] = round(float(self.speed_var.get()), 2)
            s["pause_after"] = float(self.pause_var.get())
            s["smart_reading"] = bool(self.smart_var.get())
            s["emphasis"] = bool(self.emph_var.get())
            s["voice_filter"] = self.voice_filter.get()
            s["device"] = self.device_var.get()
            s["clone_sample"] = self.clone_var.get()
            s["openai_style"] = self.openai_style.get().strip()
            for pid, vars_ in self.key_vars.items():
                for k, var in vars_.items():
                    s["cloud"].setdefault(pid, {})[k] = var.get().strip()
        if hasattr(self, "easy_voice"):
            s["easy_voice"] = self.easy_voice.get()
            s["easy_voice_id"] = self._easy_voice_id()
            s["easy_voice_filter"] = self.easy_vfilter.get()
            for v, key in zip(getattr(self, "easy_host_vars", []), ("easy_voice2", "easy_voice3")):
                s[key] = v.get()
        if hasattr(self, "vn_on"):
            s.update(verify_numbers=self.vn_on.get(), animate_charts=self.ac_on.get(), check_slides=self.cs_on.get(),
                     open_question=self.oq_on.get(), no_filler=self.nf_on.get())
        if hasattr(self, "analog_on"):
            s.update(analogies=self.analog_on.get(), recap=self.recap_on.get())
        if hasattr(self, "theme_var"):
            s.update(theme=self.theme_var.get(), font=self.font_var.get(), accent=self.accent_var.get().strip(),
                     show_captions=self.cap_on.get(), show_section=self.sec_on.get(),
                     ground_line=self.ground_on.get(), wobble=round(float(self.wobble_var.get()), 2),
                     section_colors=self.seccol_on.get(), backdrop=self.backdrop_on.get(),
                     balanced=self.bal_on.get(), combine_qa=self.qa_on.get(), auto_visuals=self.autov_on.get(),
                     camera_moves=self.cam_on.get(), icons=self.icons_on.get(), kinetic=self.kin_on.get(),
                     reveal_timing=self.REVEAL.get(self.reveal_var.get(), "early"),
                     texture=self.texture_on.get(),
                     image_mode=self.img_mode.get(), comfy_url=self.comfy_url.get().strip(),
                     comfy_workflow=self.comfy_wf.get().strip(), fade=float(self.fade_var.get()),
                     slow_zoom=self.zoom_on.get(), animate=self.anim_on.get(), comfy_dir=self.comfy_dir.get().strip(),
                     wan_mode=self.wan_mode.get(), wan_max=int(self.wan_max.get() or 6),
                     wan_workflow=self.wan_wf.get().strip())
            self.comfy_svc.folder = s["comfy_dir"]
            self.comfy_svc.url = s["comfy_url"].rstrip("/")
        if hasattr(self, "look_vars"):
            names = [v.get().strip() for v in self.host_vars]
            s["host_looks"] = [{"color": lv["color"].get(), "accessory": lv["accessory"].get(),
                                "body_color": lv["body_color"].get(), "name": names[k] if k < len(names) else ""}
                               for k, lv in enumerate(self.look_vars)]
            s.update(use_host_looks=self.looks_on.get(), show_host_names=self.names_on.get(),
                     channel_name=self.chan_name.get().strip(), logo_path=self.logo_path.get().strip(),
                     intro=self.intro_on.get(), intro_tagline=self.tagline.get().strip(), outro=self.outro_on.get(),
                     outro_title=self.outro_title.get().strip(), outro_bubble=self.outro_bubble.get().strip(),
                     outro_line=self.outro_line.get().strip(), outro_seconds=int(self.outro_secs.get() or 12),
                     watermark=self.wm_on.get(), yt_schedule_time=self.sched_time.get().strip(),
                     yt_every_days=int(self.sched_every.get() or 1),
                     channel_lessons=self.lessons_box.get("1.0", "end").strip(), use_lessons=self.lessons_on.get())
        if hasattr(self, "pron_box"):
            s["pronunciations"] = tts.parse_pronunciations(self.pron_box.get("1.0", "end"))
        if hasattr(self, "polish_var"):
            s["voice_polish"] = self.POLISH.get(self.polish_var.get(), "clean")
            s["smart_pacing"] = bool(self.pace_var.get())
            s["pron_check"] = bool(self.pronchk_var.get())
            s["pron_model"] = self.pron_model_var.get()
        if hasattr(self, "pics_on"):
            s["real_pictures"] = self.pics_on.get()
            s["wiki_images"] = self.wiki_on.get()
            s["photo_allow_sa"] = self.sa_on.get()
            if hasattr(self, "revpic_on"):
                s["review_pictures"] = self.revpic_on.get()
            if hasattr(self, "people_on"):
                s["photo_people"] = self.people_on.get()
            for k, v in getattr(self, "src_vars", {}).items():
                s["src_" + k] = v.get()
            if hasattr(self, "si_key"):
                s["si_api_key"] = self.si_key.get().strip()
            s["credits_on_screen"] = self.cred_on.get()
            s["photo_captions"] = self.cap_photo_on.get()
            s["picture_amount"] = "lots" if self.lots_on.get() else "some"
            s["photo_style"] = self.PHOTO_STYLES.get(self.photo_style_var.get(), "mixed")
            try:
                s["wiki_images_every"] = max(1, int(self.wiki_every.get()))
            except (tk.TclError, ValueError):
                pass
        if hasattr(self, "easy_len"):
            s.update(auto_upload=self.auto_up.get(), minutes=self._len_minutes())
        if hasattr(self, "music_label"):
            ml = self.music_label.get().strip()
            inv_sfx = {v: k for k, v in sfx.SFX_LEVELS.items()}
            s.update(sfx=inv_sfx.get(self.sfx_label.get(), "subtle"), make_thumbnail=self.thumb_on.get(),
                     make_shorts=self.shorts_on.get(), shorts_count=int(self.shorts_n.get() or 3),
                     yt_client_secret=self.yt_secret.get().strip(), yt_privacy=self.yt_privacy.get())
            if hasattr(self, "sl_path"):
                s["studiolab_path"] = self.sl_path.get().strip()
                s["studiolab_credit"] = bool(self.sl_credit.get())
            s.update(music_path=self.music_choices.get(ml, ml), music_volume=round(float(self.music_vol.get()), 3),
                     burn_subtitles=self.burn_on.get(), normalize_audio=self.norm_on.get(),
                     encoder=self.enc_var.get())
        if hasattr(self, "model_var"):
            fmt, hosts = self._hosts()
            s.update(format=fmt, hosts=hosts, niche=self.niche_var.get().strip(), language=self.lang_var.get(),
                     factcheck=self.fc_on.get(), review_outline=self.review_on.get(),
                     factcheck_mode=self.FACT_MODES.get(self.fact_mode_var.get(), "fix")
                     if hasattr(self, "fact_mode_var") else self.s.get("factcheck_mode", "fix"))
            self.ollama_svc.url = self.ollama_url.get().strip().rstrip("/")
            s.update(ollama_model=self.model_var.get().strip(), ollama_url=self.ollama_url.get().strip(),
                     minutes=0 if self.auto_len_on.get() else int(self.min_var.get() or 10),
                     audience=self.aud_var.get(), tone=self.tone_var.get())

    def preview_thumb(self):
        if not self.project:
            return
        self._apply_titles()
        from stickvid.thumbnail import make_thumbnail
        self._collect_settings()
        out = os.path.join(tempfile.gettempdir(), "stick_thumb_preview.png")
        make_thumbnail(self.project, style_from(dict(DEFAULTS, **self.s), self.project), out)
        img = Image.open(out).resize((640, 360), Image.LANCZOS)
        self._preview_img = ImageTk.PhotoImage(img)
        self.canvas.configure(image=self._preview_img, width=640, height=360)

    def _apply_titles(self):
        if self.project and hasattr(self, "vtitle"):
            t, th = self.vtitle.get().strip(), self.vthumb.get().strip()
            if t:
                self.project["title"] = t
            self.project["thumbnail_text"] = th

    def set_project(self, proj, folder):
        self.project = proj
        self.project_dir = folder
        if hasattr(self, "vtitle"):
            self.vtitle_box["values"] = proj.get("title_options") or [proj.get("title", "")]
            self.vtitle.set(proj.get("title", ""))
            self.vthumb_box["values"] = proj.get("thumbnail_options") or []
            self.vthumb.set(proj.get("thumbnail_text", ""))
        os.makedirs(folder, exist_ok=True)
        self.sel = None
        self.refresh_list()
        if proj["slides"]:
            self.slide_list.selection_set(0)
            self.select_slide(0)

    def new_project(self):
        self.set_project({"title": "Untitled", "topic": "", "description": "", "speakers": ["Narrator"],
                          "slides": []},
                         os.path.join(PROJECTS_DIR, "untitled"))
        self.nb.select(self.tab_script)

    def save_project(self, quiet=False):
        if not self.project:
            return
        self.apply_slide(quiet=True)
        self._apply_titles()
        os.makedirs(self.project_dir, exist_ok=True)
        path = os.path.join(self.project_dir, "project.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.project, fh, indent=2, ensure_ascii=False)
        self.s["last_project"] = path
        if not quiet:
            self.log(f"Saved {path}")

    def load_project(self, path):
        with open(path, encoding="utf-8") as fh:
            proj = json.load(fh)
        proj["slides"] = [x for x in proj.get("slides", []) if isinstance(x, dict) and x.get("narration")]
        folder = os.path.dirname(path)
        if os.path.abspath(folder).startswith(os.path.abspath(os.path.join(APP_DIR, "examples"))):
            folder = os.path.join(PROJECTS_DIR, slugify(proj.get("title")))
        self.set_project(proj, folder)
        self.s["last_project"] = path

    def open_project(self):
        p = filedialog.askopenfilename(initialdir=PROJECTS_DIR if os.path.isdir(PROJECTS_DIR) else APP_DIR,
                                       filetypes=[("Project", "project.json *.json")])
        if p:
            self.load_project(p)

    def load_sample(self):
        self.load_project(os.path.join(APP_DIR, "examples", "sample_project.json"))
        self.nb.select(self.tab_slides)

    # ------------------------------------------------------------ updates
    def check_updates(self, quiet=False):
        repo, branch = self.s.get("github_repo"), self.s.get("github_branch", "main")

        def work():
            try:
                return updater.check(repo, branch)
            except Exception as e:
                if not quiet:
                    raise
                self.log(f"Update check skipped: {e}")
                return None

        def done(res):
            if not res:
                return
            new, newer = res
            if not newer:
                if not quiet:
                    messagebox.showinfo("Update", "You're on the latest version.")
                return
            if messagebox.askyesno("Update available",
                                   f"A new version is on GitHub:\n\n{new['message']}\n({new['date'][:10]})\n\n"
                                   "Download and restart now? Your settings, projects and voices are kept."):
                self.run_bg("Updating", lambda: updater.apply_update(repo, branch, log=self.log),
                            lambda r: r and self._restart())
        self.run_bg("Checking for updates", work, done, quiet=quiet)

    def _restart(self):
        self.save_settings()
        if self.project:
            self.save_project(quiet=True)
        self.destroy()
        updater.restart()


if __name__ == "__main__":
    try:
        App().mainloop()
    except Exception:
        err = traceback.format_exc()
        with open(os.path.join(APP_DIR, "crash.log"), "w", encoding="utf-8") as fh:
            fh.write(err)
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("Stick Explainer", "The app hit a problem and has to close.\n\n"
                                 + err[-900:] + "\n\nThis was saved to crash.log in the app folder.")
        except Exception:
            pass
