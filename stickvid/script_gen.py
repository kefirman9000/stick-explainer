"""Turn a topic into a long, slide-by-slide video script using a local Ollama model.

Long videos are written in stages so small local models stay on track:
  1. outline  -> title, description, sections with key points
  2. sections -> slides (narration + stick figure scene) one section at a time
Your own pasted script can also be split into slides and given scenes.
"""
import json
import re
import random

import requests

from .stickfig import POSES, PROPS, resolve_pose, resolve_prop, EXPRESSIONS
from . import sources as src_mod

WORDS_PER_MIN = 150
POSE_LIST = ", ".join(POSES.keys())
PROP_LIST = ", ".join(sorted(PROPS.keys()))
EXPR_LIST = ", ".join(EXPRESSIONS)

SCENE_RULES = f"""Each slide has:
- "narration": what the narrator says (1-3 sentences, {{min_w}}-{{max_w}} words). Spoken, natural, no stage directions, no emojis, write numbers as they are spoken.
- "caption": short on-screen headline for the slide (max 8 words).
- "figures": 1 or 2 stick figures (sometimes 0 when a prop says it better). Each figure:
    "pose": one of [{POSE_LIST}]
    "expression": one of [{EXPR_LIST}]
    "position": left | center_left | center | center_right | right
    optional "holding": a prop name, optional "above": a prop name shown above the head,
    optional "say": a very short speech bubble (max 8 words), or "think": a short thought bubble.
- "props": 0-2 props. Each: {{"name": ..., "position": ..., "label": optional short label}}.
    Prop names: [{PROP_LIST}] — or any simple everyday object or symbol in one or two words ("microscope", "castle", "virus", "satellite", "crown"); it's drawn as an icon.
    Special props: "board" (label = up to 4 short bullet lines separated by \\n),
                   "text" (label = a big number or short phrase, e.g. "72%"),
                   "sign" (label = short text on a sign),
                   "chart" — ONLY for real numbers the narration actually says: {{"name": "chart", "type": "bar|line|pie|timeline|stat", "title": "what is measured", "unit": "$|%|km|people|...", "data": [{{"label": "2010", "value": 12.5}}, ...]}} (max 8 items, values are plain numbers in ONE unit).
                     Pick the type that fits:  "line" = one thing changing over time (labels are years/months);  "bar" = comparing different things;  "pie" = parts of one whole that add up (shares, %);  "timeline" = WHEN things happened (value = the year, negative for BC; label = the event);  "stat" = one striking number.
                     Never chart numbers in different units together, never invent numbers, never use pie for things that don't add up to a whole.
                   Diagrams (use one when it explains the idea better than a figure with a prop; vary them through the video):
                     "steps" = a process in order: {{"name": "steps", "items": ["short step", ...]}} (2-5)
                     "cycle" = something that loops: {{"name": "cycle", "items": [...]}} (3-6)
                     "venn" = two overlapping groups: {{"name": "venn", "left": "...", "right": "...", "middle": "what both share"}}
                     "pictogram" = a share of people/things: {{"name": "pictogram", "value": "1 in 4" or "30%", "label": "of adults ..."}}
                     "gauge" = a level or score: {{"name": "gauge", "value": "72%", "label": "..."}}
                     "quote" = a real, famous quote: {{"name": "quote", "label": "the exact quote", "by": "who said it"}}
                     "compare" = two options side by side: {{"name": "compare", "left": "A", "right": "B", "left_items": [...], "right_items": [...]}} (use left "Pros", right "Cons" for pros and cons)
                     "pyramid" = levels from top (smallest) to bottom: {{"name": "pyramid", "items": [...]}}
                     "definition" = explain a key term: {{"name": "definition", "term": "...", "label": "plain-English meaning"}}
                     "map" = WHERE something is or happened: {{"name": "map", "places": ["France", "Paris", "Texas"], "title": "optional"}} (countries, US states, major cities; add "points": [{{"label": "...", "lat": 0.0, "lon": 0.0}}] for other spots)
                     "scale" = how big things are compared: {{"name": "scale", "unit": "m", "items": [{{"label": "Person", "value": 1.8}}, {{"label": "Blue whale", "value": 30}}]}} (real sizes, same unit)
                     "kinetic" = big words for the most memorable line (see below)
                     Keep diagram text very short (2-5 words per item). A diagram usually goes with 0-1 figure and no other prop.
                   "chart_up", "chart_down", "bar_chart", "pie_chart" are just doodle icons (no numbers) — use them only as a symbol of growth / decline / data, never instead of a real chart when the narration gives numbers.{{photo_rule}}
- "image_prompt": one short sentence describing the picture (used if the user renders with an image model).
Make the visuals match what is being said. Vary poses and props between slides. Never put a figure and a prop in the same position."""


FORMATS = {
    "narrator": "Single narrator",
    "duo": "Two hosts (conversation)",
    "trio": "Three hosts (panel)",
}


def format_rules(fmt, speakers):
    if fmt == "narrator" or len(speakers) < 2:
        return (f'Every slide has "speaker": "{speakers[0]}". One narrator talks straight to the viewer.')
    names = ", ".join(speakers)
    return (f'This is a conversation between {names}. Every slide has "speaker": one of [{names}] and the '
            f'narration is that person’s line. Alternate speakers naturally (1-3 sentences each): questions, '
            f'reactions, explanations, light banter, never two long monologues in a row. They may address each '
            f'other by name. {speakers[0]} leads and explains most facts. Show the speaking host as a stick figure '
            f'and include "say" with a few of their words only when it adds punch.')


PHOTO_RULE = (',\n                   "photo" — a REAL picture from Wikimedia Commons when it clearly helps (a place, map, '
              'landmark, artifact, animal, machine, historical scene or diagram; a person only when the slide is about that '
              'specific, well-known person): '
              '{"name": "photo", "query": "short search words", "label": "optional caption"}. Use on about one '
              'slide in four, never two in a row.')


def scene_rules(min_w, max_w, photos=True):
    return (SCENE_RULES.replace("{min_w}", str(min_w)).replace("{max_w}", str(max_w))
            .replace("{photo_rule}", PHOTO_RULE if photos else ".") + "\n" + KINETIC_RULE)


class OllamaError(RuntimeError):
    pass


class Ollama:
    def __init__(self, url="http://localhost:11434", model="llama3.1:8b", temperature=0.7, num_ctx=8192,
                 timeout=600):
        self.url = url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.num_ctx = num_ctx
        self.timeout = timeout

    def list_models(self):
        r = requests.get(self.url + "/api/tags", timeout=10)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]

    def is_up(self):
        try:
            requests.get(self.url + "/api/tags", timeout=3).raise_for_status()
            return True
        except Exception:
            return False

    def ensure_running(self, log=print, wait=25):
        """Start Ollama in the background if it's installed but not running."""
        import os
        import shutil
        import subprocess
        import sys
        import time
        if self.is_up():
            return True
        exe = shutil.which("ollama") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama",
                                                     "ollama.exe")
        if not exe or not os.path.isfile(exe):
            raise OllamaError("Ollama isn't installed. Run 'Start Stick Explainer.bat' again and say Y when it "
                              "offers to install Ollama, or get it from ollama.com.")
        log("Starting Ollama…")
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x08000000 if sys.platform == "win32" else 0)
        for _ in range(wait * 2):
            time.sleep(0.5)
            if self.is_up():
                return True
        raise OllamaError("Ollama didn't start. Open the Ollama app from the Start menu, then try again.")

    def pull(self, model, log=print, cancel=None):
        """Download a model through Ollama, logging progress."""
        log(f"Downloading the AI writer model {model} (one time, a few GB)…")
        with requests.post(self.url + "/api/pull", json={"model": model, "stream": True}, stream=True,
                           timeout=None) as r:
            r.raise_for_status()
            last = -10
            for line in r.iter_lines():
                if cancel and cancel():
                    raise OllamaError("Cancelled")
                if not line:
                    continue
                j = json.loads(line)
                if j.get("error"):
                    raise OllamaError("Model download failed: " + j["error"])
                if j.get("total") and j.get("completed") is not None:
                    pct = int(j["completed"] * 100 / j["total"])
                    if pct >= last + 10:
                        last = pct
                        log(f"  {model}: {pct}%")
        log(f"{model} is ready")

    def auto_model(self, preferred="", log=print, cancel=None, default="qwen2.5:7b"):
        """Pick a good installed model, or download the default one if there are none."""
        self.ensure_running(log)
        models = self.list_models()
        if preferred and preferred in models:
            self.model = preferred
            return self.model
        for key in ("qwen2.5", "qwen3", "gemma3", "llama3", "mistral"):
            hit = [m for m in models if key in m and "embed" not in m]
            if hit:
                self.model = hit[0]
                return self.model
        usable = [m for m in models if "embed" not in m]
        if usable:
            self.model = usable[0]
            return self.model
        self.pull(default, log, cancel)
        self.model = default
        return self.model

    def chat_json(self, system, user, retries=3, log=print, cancel=None, num_ctx=None):
        last = None
        for attempt in range(retries):
            if cancel and cancel():
                raise OllamaError("Cancelled")
            msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            if attempt and last:
                msgs.append({"role": "user", "content": "Your last reply was not valid JSON of the required shape "
                                                        f"({last}). Reply again with ONLY the JSON."})
            try:
                r = requests.post(self.url + "/api/chat", json={
                    "model": self.model, "messages": msgs, "stream": False, "format": "json",
                    "options": {"temperature": self.temperature, "num_ctx": max(self.num_ctx, num_ctx or 0)},
                }, timeout=self.timeout)
                r.raise_for_status()
                text = r.json()["message"]["content"]
                return parse_json(text)
            except requests.ConnectionError as e:
                raise OllamaError(f"Can't reach Ollama at {self.url}. Is it running? ({e})")
            except (ValueError, KeyError) as e:
                last = str(e)[:120]
                log(f"  model reply wasn't usable JSON, retrying ({attempt + 1}/{retries})")
        raise OllamaError(f"Model kept returning invalid JSON: {last}")


NARRATION_KEYS = ("narration", "text", "voiceover", "voice_over", "script", "line", "dialogue", "spoken", "speech",
                  "content", "words", "say", "narrator")


def find_slides(data):
    """The list of slides in whatever shape the model replied with: {"slides": [...]}, a bare list,
    {"section": {"slides": [...]}}, {"scenes": [...]}, or just a list of narration strings."""
    def looks_like_slides(v):
        return isinstance(v, list) and v and all(isinstance(x, (dict, str)) for x in v) and any(
            isinstance(x, str) or any(k in x for k in NARRATION_KEYS) for x in v)
    if looks_like_slides(data):
        return [x if isinstance(x, dict) else {"narration": x} for x in data]
    if isinstance(data, dict):
        for k in ("slides", "scenes", "items", "lines", "narration", "section", "script", "content"):
            v = data.get(k)
            if looks_like_slides(v):
                return [x if isinstance(x, dict) else {"narration": x} for x in v]
        for v in data.values():  # one level deeper, e.g. {"section": {"slides": [...]}}
            found = find_slides(v) if isinstance(v, (dict, list)) else None
            if found:
                return found
    return []


def ctx_for(prompt, out_words):
    """A context window big enough for this prompt and its reply (JSON scenes add ~3 tokens per word)."""
    need = len(prompt) / 3.2 + out_words * 3.2 + 600
    for size in (8192, 12288, 16384, 24576, 32768):
        if need <= size:
            return size
    return 32768


def parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", text, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise ValueError("no JSON found")


# ------------------------------------------------------------------ helpers
def word_count(t):
    return len(re.findall(r"\b[\w'’-]+\b", t or ""))


def clean_slide(s, section=""):
    if not isinstance(s, dict):
        return None
    narration = next((s[k] for k in NARRATION_KEYS if isinstance(s.get(k), str) and s[k].strip()), "")
    narration = re.sub(r"\s+", " ", str(narration)).strip()
    narration = re.sub(r"\[[^\]]*\]|\*+", "", narration).strip()
    if not narration:
        return None
    out = {"section": s.get("section") or section, "narration": narration,
           "speaker": str(s.get("speaker") or "").strip()[:40],
           "caption": str(s.get("caption") or "").strip()[:80],
           "image_prompt": str(s.get("image_prompt") or "").strip()[:300], "figures": [], "props": []}
    for f in (s.get("figures") or [])[:3]:
        if not isinstance(f, dict):
            continue
        g = {"pose": resolve_pose(f.get("pose")), "expression": str(f.get("expression") or "happy").lower(),
             "position": str(f.get("position") or "").lower() or None}
        for k in ("holding", "above"):
            v = resolve_prop(f.get(k))
            if not v and f.get(k):
                from .icons import find as find_icon
                ic = find_icon(str(f.get(k)))
                v = "icon:" + ic if ic else None
            if v:
                g[k] = v
        for k in ("say", "think"):
            v = str(f.get(k) or "").strip()
            if v:
                g[k] = " ".join(v.split()[:12])
        if f.get("facing") in ("left", "right"):
            g["facing"] = f["facing"]
        out["figures"].append({k: v for k, v in g.items() if v is not None})
    for p in (s.get("props") or [])[:3]:
        if isinstance(p, str):
            p = {"name": p}
        if not isinstance(p, dict) or not p.get("name"):
            continue
        name = str(p["name"]).lower().strip()
        from . import diagrams
        if diagrams.resolve(name):
            q = diagrams.sanitize(p)
            if q:
                if p.get("position"):
                    q["position"] = str(p["position"]).lower()
                out["props"].append(q)
                continue
            if not p.get("label"):
                continue  # a diagram with nothing in it
            p = dict(p, name="board" if "\n" in str(p.get("label")) else "sign")
            name = p["name"]
        if name not in ("board", "whiteboard", "list", "text", "number", "big_text", "stat", "sign", "label",
                        "chart", "graph", "data_chart", "diagram", "photo", "picture", "image"):
            from .icons import find as find_icon
            ic = None if resolve_prop(name) else find_icon(name)
            if ic and not p.get("label") and ic.replace("-", " ") != name.replace("_", " "):
                p = dict(p, label=name.replace("_", " ").title())  # "Bacteria", not the icon's own name "Bug"
            name = resolve_prop(name) or ("icon:" + ic if ic else "sign")
        if name in ("graph", "data_chart", "diagram") and p.get("data"):
            name = "chart"
        if name == "picture" or name == "image":
            name = "photo"
        q = {"name": name}
        if name == "chart":
            from .charts import clean_data
            data = clean_data(p.get("data"))
            if not data:
                continue
            t = str(p.get("type") or "bar").lower()
            q.update(type=t if t in ("bar", "line", "pie", "donut", "timeline", "stat") else "bar",
                     title=str(p.get("title") or "")[:50], unit=str(p.get("unit") or "")[:10], data=data)
        if name == "photo":
            qry = str(p.get("query") or p.get("label") or "").strip()
            if not qry:
                continue
            q["query"] = qry[:80]
        if p.get("position"):
            q["position"] = str(p["position"]).lower()
        lab = p.get("label")
        if isinstance(lab, list):
            lab = "\n".join(str(x) for x in lab)
        if lab:
            q["label"] = str(lab)[:200]
        elif name == "sign":
            q["label"] = str(p["name"]).replace("_", " ").title()
        out["props"].append(q)
    if not out["figures"] and not out["props"]:
        out.update(heuristic_scene(narration))
    if not out["caption"]:
        out["caption"] = " ".join(narration.split()[:6]).rstrip(",.;:") + "…"
    if not out["speaker"]:
        out.pop("speaker")
    return out


_rng = random.Random(7)
_POSE_CYCLE = ["explain", "point", "present", "think", "stand", "wave", "shrug", "walk", "hold", "cheer"]


def heuristic_scene(narration, i=None):
    """No-LLM fallback: pick a pose and a prop from keywords in the narration."""
    words = re.findall(r"[a-z]+", narration.lower())
    prop = None
    for w in words:
        prop = resolve_prop(w) or resolve_prop(w.rstrip("s"))
        if prop:
            break
    low = narration.lower()
    if any(k in low for k in ("but ", "problem", "danger", "risk", "mistake", "worse", "bad")):
        pose, expr = "shrug", "worried"
    elif any(k in low for k in ("great", "win", "success", "best", "amazing", "good news")):
        pose, expr = "cheer", "laugh"
    elif "?" in narration:
        pose, expr = "think", "thinking"
    else:
        pose, expr = _POSE_CYCLE[(i if i is not None else _rng.randint(0, 99)) % len(_POSE_CYCLE)], "happy"
    scene = {"figures": [{"pose": pose, "expression": expr, "position": "center_left" if prop else "center"}],
             "props": [{"name": prop, "position": "right"}] if prop else []}
    if "?" in narration and not prop:
        scene["figures"][0]["above"] = "question"
    return scene


def split_text_into_chunks(text, target_words=40, max_words=65):
    """Split a pasted script into slide-sized narration chunks on sentence boundaries."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks = []
    for para in paras:
        start = len(chunks)
        sents = re.split(r"(?<=[.!?…])\s+(?=[\"'“A-Z0-9])", para)
        cur = []
        for s in sents:
            if cur and word_count(" ".join(cur + [s])) > max_words:
                chunks.append(" ".join(cur))
                cur = []
            cur.append(s)
            if word_count(" ".join(cur)) >= target_words:
                chunks.append(" ".join(cur))
                cur = []
        if cur:
            if chunks and word_count(" ".join(cur)) < 10 and word_count(chunks[-1]) < max_words and len(chunks) > start:
                chunks[-1] += " " + " ".join(cur)
            else:
                chunks.append(" ".join(cur))
    return [c.strip() for c in chunks if c.strip()]


# ------------------------------------------------------------------ generation
def lang_rule(language):
    if not language or language.lower().startswith("english"):
        return ""
    return (f"\nWrite ALL viewer-facing text (title, description, narration, captions, speech bubbles, labels) "
            f"in {language}. Keep JSON keys and pose/prop names in English.\n")


AUTO_MIN, AUTO_MAX = 3, 25  # range for "Auto" length (minutes)


def auto_ceiling(source):
    """With a source, Auto can't run longer than its material supports (~1 minute per 300 source words)."""
    if not source:
        return AUTO_MAX
    return max(AUTO_MIN + 1, min(AUTO_MAX, round(src_mod.source_words(source) / 300)))


def make_outline(llm, topic, minutes, audience, tone, extra, log=print, cancel=None, source=None, language=""):
    """minutes=0: Auto — the writer decides how many sections and how long each needs."""
    auto = not minutes
    n_sections = max(2, min(18, round(minutes / 2.5))) if not auto else 0
    src_block = ""
    if source:
        src_block = (f"\nResearch source: \"{source['title']}\" ({src_mod.source_words(source)} words). Numbered "
                     f"sections with their openings:\n{src_mod.source_digest(source)}\n\nBase the video on this "
                     "source. For every section add \"source_sections\": the numbers of the source sections it "
                     "draws from. Pick the most interesting material for the length; skip trivia.\n")
    system = "You are an expert YouTube scriptwriter for long-form educational explainer videos. Reply with JSON only."
    if auto:
        hi = auto_ceiling(source)
        length_line = (f"Length: natural — as long as this topic genuinely needs, between {AUTO_MIN} and {hi} "
                       "minutes. Don't pad a small topic and don't rush a big one: a simple question can be 3-5 "
                       "minutes, a rich history 15 or more. Only include sections with real, interesting material.")
    else:
        length_line = f"Length: about {minutes} minutes of narration (~{int(minutes * WORDS_PER_MIN)} words)."
    user = f"""Plan an informational video.
Topic: {topic}
{length_line}
Audience: {audience}
Tone: {tone}
{('Extra instructions: ' + extra) if extra else ''}
{src_block}{lang_rule(language)}
Return JSON: {{"title": "catchy YouTube title", "description": "2-3 sentence YouTube description",
"title_options": ["3 different strong titles"], "thumbnail_text": "2-4 punchy words for the thumbnail",
"thumbnail_options": ["3 different 2-4 word thumbnail texts"], "tags": ["8-15 YouTube tags"],
"sections": [{{"title": "...", "summary": "what this section covers", "key_points": ["...", "..."]{', "minutes": 1.5' if auto else ''}{', "source_sections": [0, 2]' if source else ''}}}]}}
{('Choose the number of sections yourself (3 to 14). Give each section "minutes": how long it needs to explain '
  'its key points well (0.5 to 4; the intro and the recap are short).') if auto else f'Use exactly {n_sections} sections.'} The first section is a hook/intro that sparks real curiosity about the subject.
The last section is a short recap with a closing thought. Points must be factual and specific; no filler."""
    data = llm.chat_json(system, user, log=log, cancel=cancel)
    secs = [s for s in data.get("sections", []) if isinstance(s, dict) and s.get("title")]
    if not secs:
        raise OllamaError("Outline had no sections")
    if auto and len(secs) > 14:
        secs = secs[:13] + secs[-1:]
    tags = data.get("tags") if isinstance(data.get("tags"), list) else []
    def strs(v, n=40):
        return [str(x).strip()[:n] for x in v if str(x).strip()] if isinstance(v, list) else []
    title = data.get("title") or topic
    titles = list(dict.fromkeys([title] + strs(data.get("title_options"), 100)))[:4]
    thumb = str(data.get("thumbnail_text") or "")[:40]
    thumbs = list(dict.fromkeys(([thumb] if thumb else []) + strs(data.get("thumbnail_options"))))[:4]
    return {"title": title, "description": data.get("description", ""), "sections": secs,
            "thumbnail_text": thumb, "tags": strs(tags)[:15], "title_options": titles, "thumbnail_options": thumbs}


def write_section(llm, outline, idx, words, tone, prev_tail, log=print, cancel=None, source=None,
                  fmt="narrator", speakers=("Narrator",), language="", photos=True, lessons="", open_question=False,
                  analogies=True):
    sec = outline["sections"][idx]
    src_block = ""
    if source:
        txt = src_mod.source_text_for(source, sec.get("source_sections"),
                                      sec["title"] + " " + " ".join(map(str, sec.get("key_points", []))))
        if txt:
            src_block = ("\nSource material for this section (stick to these facts; explain them in your own words, "
                         f"do not read it out or mention 'the article'):\n<<<\n{txt}\n>>>\n")
    n_slides = max(2, round(words / 42))
    rules = scene_rules(25, 60, photos)
    system = ("You write narration and stick-figure storyboards for educational explainer videos. "
              "Reply with JSON only.")
    others = "; ".join(f"{i + 1}. {s['title']}" for i, s in enumerate(outline["sections"]))
    user = f"""Video title: {outline['title']}
All sections: {others}
Write section {idx + 1}: "{sec['title']}" — {sec.get('summary', '')}
Key points to cover: {json.dumps(sec.get('key_points', []))}
Tone: {tone}
Target: about {words} words of narration split into about {n_slides} slides.
{('The previous slide ended with: "' + prev_tail + '". Continue smoothly, do not repeat it or re-introduce the video.') if prev_tail else (OPEN_QUESTION_RULE if open_question else 'This is the very start of the video: open with a strong hook — a surprising fact or a vivid moment, not an announcement of what the video is about.')}
{'This is the last section: wrap up with a short closing thought. No "thanks for watching", no asking to like or subscribe.' if idx == len(outline['sections']) - 1 else 'Do not wrap up the whole video yet.'}
{FILLER_RULE}
{ANALOGY_RULE if analogies and idx not in (0, len(outline['sections']) - 1) else ''}
{src_block}{lang_rule(language)}{('Lessons from this channel (follow them): ' + lessons) if lessons else ''}
{format_rules(fmt, list(speakers))}

{rules}

Return JSON: {{"slides": [ ... ]}}"""
    best = []
    for attempt in range(2):
        try:
            data = llm.chat_json(system, user, log=log, cancel=cancel, num_ctx=ctx_for(system + user, words))
        except OllamaError as e:
            if "Cancelled" in str(e) or "Can't reach" in str(e):
                raise
            log(f"  section {idx + 1}: {e}")
            data = None
        out = [clean_slide(s, sec["title"]) for s in find_slides(data)]
        out = [s for s in out if s]
        got = sum(word_count(s["narration"]) for s in out)
        if got > sum(word_count(s["narration"]) for s in best):
            best = out
        if got >= words * 0.6 or attempt == 1:
            break
        log(f"  only {got} of ~{words} words, asking for more detail")
        user += (f"\n\nYour previous attempt had only {got} words. Write the FULL section: about {words} words "
                 f"across about {n_slides} slides, with concrete facts, examples and explanations.")
    if not best:
        best = narration_only_section(llm, outline, idx, words, prev_tail, log, cancel, language)
    return best


def narration_only_section(llm, outline, idx, words, prev_tail, log=print, cancel=None, language=""):
    """Last try for a section the model keeps getting wrong: ask only for the spoken lines (a much simpler
    reply), then pick the pictures afterwards. Returns [] if even that fails."""
    sec = outline["sections"][idx]
    log(f"  section {idx + 1} came back empty — trying a simpler way (narration first, pictures after)")
    user = (f"Video title: {outline['title']}\nWrite the narration for the section \"{sec['title']}\" — "
            f"{sec.get('summary', '')}\nKey points: {json.dumps(sec.get('key_points', []))}\n"
            f"About {words} words in total, as short paragraphs of 25-60 words each."
            + (f'\nThe previous part ended with: "{prev_tail}". Continue from there.' if prev_tail else "")
            + f"\n{lang_rule(language)}\nReturn JSON: {{\"lines\": [\"first paragraph\", \"second paragraph\", ...]}}")
    try:
        data = llm.chat_json("You write narration for educational explainer videos. Reply with JSON only.", user,
                             log=log, cancel=cancel, num_ctx=ctx_for(user, words // 2))
    except OllamaError as e:
        if "Cancelled" in str(e) or "Can't reach" in str(e):
            raise
        return []
    lines = [s.get("narration") or next((s[k] for k in NARRATION_KEYS if isinstance(s.get(k), str)), "")
             for s in find_slides(data)]
    lines = [l.strip() for l in lines if isinstance(l, str) and l.strip()]
    if not lines:
        return []
    try:
        slides = scenes_for_narrations(llm, lines, outline["title"], log=log, cancel=cancel)
    except OllamaError as e:
        if "Cancelled" in str(e):
            raise
        slides = []
    if len(slides) != len(lines):
        slides = [clean_slide({"narration": c, **heuristic_scene(c, i)}) for i, c in enumerate(lines)]
    for sl in slides:
        if sl:
            sl["section"] = sec["title"]
    return [sl for sl in slides if sl]


from .filler import PROMPT_RULE as FILLER_RULE, strip_filler  # noqa: E402

ANALOGY_RULE = ("Explain the hardest idea in this section with one everyday analogy that you invent for THIS "
                "topic (compare the idea to something from daily life: a kitchen, a road, a sports team, a "
                "shop…); it must be about this video's subject, never a stock comparison from another subject. "
                "Make that slide's picture show the analogy itself.")
KINETIC_RULE = ("For the single most memorable line of a section, you may use a slide whose only visual is "
                "{\"name\": \"kinetic\", \"label\": \"the line, max 12 words\"} (no figures): the words appear big "
                "as they're spoken. At most one per section.")

OPEN_QUESTION_RULE = ("This is the very start of the video. The FIRST slide is just one intriguing question about "
                      "THIS video's subject that the video will answer: one sentence ending with '?', about something "
                      "surprising or counter-intuitive in this topic. Its caption is that same question, and the "
                      "figure uses the 'think' pose. The next slides start answering it.")


def recap_slide(llm, outline, slides, log=print, cancel=None):
    """A whiteboard with the 3-4 main points, near the end. Uses the section titles if the model can't help."""
    body = " ".join(s["narration"] for s in slides)[-6000:]
    pts, line = [], ""
    try:
        data = llm.chat_json("You summarize explainer videos. Reply with JSON only.",
                             f"Video: {outline['title']}\nScript (end part): {body}\n\nGive the 3 or 4 things a viewer "
                             "should remember, each 3-7 words, and one or two natural spoken sentences that sum them "
                             "up (no 'thanks for watching').\nReturn JSON: {\"points\": [\"...\"], \"line\": \"...\"}",
                             log=log, cancel=cancel)
        if isinstance(data, dict):
            pts = [str(p).strip(" .") for p in (data.get("points") or []) if str(p).strip()][:4]
            line = strip_filler(str(data.get("line") or "").strip())
    except OllamaError as e:
        if "Cancelled" in str(e):
            raise
    if len(pts) < 2:
        pts = [re.sub(r"^(part|section)\s*\d+[:.]\s*", "", s["title"], flags=re.I)
               for s in outline["sections"][1:-1]][:4]
        line = ""
    if len(pts) < 2:
        return None
    if not line or len(line.split()) < 5:
        line = "So, the short version: " + "; ".join(p[0].lower() + p[1:] for p in pts) + "."
    return clean_slide({"narration": line, "caption": "The short version",
                        "figures": [{"pose": "present", "expression": "happy"}],
                        "props": [{"name": "board", "label": "\n".join(pts)}]}, slides[-1].get("section", ""))


def opening_question(llm, title, first_lines, log=print, cancel=None):
    """One curious question to open a video, or '' if the model can't give one."""
    try:
        data = llm.chat_json("You write openings for educational explainer videos. Reply with JSON only.",
                             f"Video: {title}\nIt starts: {first_lines[:400]}\nWrite ONE intriguing question about the "
                             "subject that this video answers, to be the very first line. Under 20 words, ending with "
                             "'?'. Not 'Have you ever wondered…'.\nReturn JSON: {\"question\": \"...\"}",
                             log=log, cancel=cancel)
    except OllamaError as e:
        if "Cancelled" in str(e):
            raise
        return ""
    q = str((data or {}).get("question", "") if isinstance(data, dict) else "").strip().strip('"“”')
    return q if q.endswith("?") and 3 <= len(q.split()) <= 30 else ""


def scenes_for_narrations(llm, narrations, title, log=print, cancel=None, batch=8):
    """Give stick-figure scenes to narration chunks the user wrote."""
    rules = scene_rules("same", "same", True)
    out = []
    for b in range(0, len(narrations), batch):
        part = narrations[b:b + batch]
        log(f"  designing scenes {b + 1}-{b + len(part)} of {len(narrations)}")
        user = f"""Video: {title}
Design one slide for each narration below. Keep each narration EXACTLY as given (copy it into "narration").
{rules}
Narrations:
{json.dumps(part, ensure_ascii=False, indent=1)}
Return JSON: {{"slides": [ ... exactly {len(part)} slides in the same order ... ]}}"""
        try:
            data = llm.chat_json("You storyboard stick-figure explainer videos. Reply with JSON only.", user,
                                 log=log, cancel=cancel)
            slides = find_slides(data)
        except OllamaError as e:
            if "Cancelled" in str(e) or "reach" in str(e):
                raise
            slides = []
        for i, n in enumerate(part):
            s = slides[i] if i < len(slides) and isinstance(slides[i], dict) else {}
            s = dict(s)
            s["narration"] = n
            c = clean_slide(s)
            if not c or (not s.get("figures") and not s.get("props")):
                c = {"narration": n, "caption": c["caption"] if c else "", "image_prompt": "",
                     **heuristic_scene(n, b + i)}
                c = clean_slide(c)
            out.append(c)
    return out


def section_words(outline, minutes, source=None):
    """Words for each section. Fixed length: shared out (intro and recap a bit shorter). Auto: what the writer
    said each section needs, kept within the Auto range."""
    secs = outline["sections"]
    n = len(secs)
    weights = [0.7 if i in (0, n - 1) else 1.0 for i in range(n)]
    if minutes:
        total = minutes * WORDS_PER_MIN
        return [int(total * w / sum(weights)) for w in weights]
    est = []
    for i, s in enumerate(secs):
        try:
            m = float(s.get("minutes"))
        except (TypeError, ValueError):
            m = 0
        if not (0.2 <= m <= 6):
            m = 0.8 if i in (0, n - 1) else 1.8  # no estimate: a typical section
        est.append(m)
    total = sum(est)
    lo, hi = AUTO_MIN, auto_ceiling(source)
    k = min(1.0, hi / total) if total > hi else (lo / total if total < lo else 1.0)
    return [max(60, int(m * k * WORDS_PER_MIN)) for m in est]


def generate_project(llm, topic, minutes=10, audience="curious adults", tone="friendly, clear, a little funny",
                     extra="", log=print, progress=None, cancel=None, source=None, fmt="narrator",
                     speakers=("Narrator",), language="English", factcheck=True, photos=True, lessons="", fact_mode="fix",
                     review=None, verify_numbers=True, open_question=False, no_filler=True, analogies=True,
                     recap=True, yt_meta=True):
    speakers = [x for x in speakers if x] or ["Narrator"]
    speakers = speakers[:{"narrator": 1, "duo": 2, "trio": 3}.get(fmt, 1)]
    if source:
        log(f"Source: {source['title']} — {len(source['sections'])} sections, "
            f"{src_mod.source_words(source)} words")
        topic = topic or source["title"]
    log(f"Planning outline with {llm.model}…")
    outline = make_outline(llm, topic, minutes, audience, tone, extra, log=log, cancel=cancel, source=source,
                           language=language)
    if review:
        log("Waiting for you to check the outline…")
        outline = review(outline)
        if not outline or not outline.get("sections"):
            raise OllamaError("Cancelled")
    n = len(outline["sections"])
    log(f"Title: {outline['title']}  ({n} sections)")
    plan = section_words(outline, minutes, source)
    if not minutes:
        log(f"Auto length: about {sum(plan) / WORDS_PER_MIN:.0f} minutes — "
            + ", ".join(f"{s['title'][:24]} {w / WORDS_PER_MIN:.1f}" for s, w in zip(outline["sections"], plan)))
    slides = []
    for i, sec in enumerate(outline["sections"]):
        if cancel and cancel():
            raise OllamaError("Cancelled")
        share = plan[i]
        log(f"Writing section {i + 1}/{n}: {sec['title']} (~{share} words)")
        prev_tail = slides[-1]["narration"][-200:] if slides else ""
        sec_slides = write_section(llm, outline, i, share, tone, prev_tail, log=log, cancel=cancel,
                                   source=source, fmt=fmt, speakers=speakers, language=language, photos=photos,
                                   lessons=lessons, open_question=open_question and i == 0, analogies=analogies)
        if not sec_slides:
            log(f"⚠ Skipped section {i + 1} ({sec['title']}): the AI writer didn't return anything usable. "
                "The rest of the video is fine; try a bigger model in the Script tab if this keeps happening.")
        for sl in sec_slides:
            if sl.get("speaker") not in speakers:
                sl["speaker"] = speakers[0]
        slides.extend(sec_slides)
        if progress:
            progress((i + 1) / n * (0.85 if factcheck else 1.0))
    if no_filler:
        before = len(slides)
        for sl in slides:
            sl["narration"] = strip_filler(sl["narration"])
        slides = [sl for sl in slides if sl["narration"].strip()]
        if before != len(slides):
            log(f"Removed {before - len(slides)} filler-only slide(s) (\"stay tuned\" and the like)")
    if open_question and slides and not slides[0]["narration"].rstrip().rstrip('"”’').endswith("?"):
        q = opening_question(llm, outline["title"], slides[0]["narration"], log=log, cancel=cancel)
        if q:
            slides.insert(0, clean_slide({"narration": q, "caption": q if len(q) <= 70 else outline["title"],
                                          "figures": [{"pose": "think", "expression": "thinking",
                                                       "think": "?"}], "props": [{"name": "question"}]},
                                         slides[0].get("section", "")))
            slides[0]["speaker"] = speakers[0]
            log(f"Opening question: {q}")
    if recap and len(slides) >= 6:
        rs = recap_slide(llm, outline, slides, log=log, cancel=cancel)
        if rs:
            rs["speaker"] = speakers[0]
            slides.insert(len(slides) - 1, rs)  # just before the closing line
            log("Added a recap slide")
    if not slides:
        raise OllamaError("The AI writer didn't return any usable slides. Check that Ollama is running and the "
                          "model in the Script tab works (try 'Check my setup'), or pick a bigger model.")
    if factcheck:
        fact_check(llm, slides, outline, source, log=log, cancel=cancel, language=language, mode=fact_mode)
        if progress:
            progress(1.0)
    if verify_numbers:
        from .numcheck import check_slides
        n = check_slides(slides, log=log)
        if n:
            log(f"Number check: fixed {n} chart(s) whose numbers weren't in the narration")
    words = sum(word_count(s["narration"]) for s in slides)
    log(f"Script done: {len(slides)} slides, {words} words (~{words / WORDS_PER_MIN:.1f} min)")
    desc = outline["description"]
    if source and source.get("url"):
        desc += f"\n\nSource: {source['title']} — {source['url']}"
        if "wikipedia.org" in source["url"]:
            desc += " (text available under CC BY-SA 4.0)"
    proj = {"title": outline["title"], "topic": topic, "description": desc, "format": fmt,
            "speakers": speakers, "outline": outline["sections"], "slides": slides, "language": language,
            "thumbnail_text": outline.get("thumbnail_text", ""), "tags": outline.get("tags", []),
            "title_options": outline.get("title_options", []), "thumbnail_options": outline.get("thumbnail_options", [])}
    if source and source.get("url"):
        proj["source"] = {"title": source.get("title", ""), "url": source["url"]}
    if yt_meta:
        from .describe import meta
        log("Writing the YouTube description (hook, what you'll learn, hashtags, tags)…")
        proj["yt"] = meta(llm, proj, log=log, cancel=cancel)
    return proj


def outline_to_text(outline):
    return "\n".join(f"{sec['title']} — {sec.get('summary', '')}".rstrip(" —") for sec in outline["sections"])


def outline_from_text(text, old):
    """Edited 'Title — what it covers' lines back into sections, keeping the details of unchanged ones."""
    by_title = {sec["title"].strip().lower(): sec for sec in old.get("sections", [])}
    secs = []
    for line in text.splitlines():
        line = line.strip(" -•*\t")
        if not line:
            continue
        parts = re.split(r"\s+[—–-]\s+|\s*:\s+", line, maxsplit=1)
        title = parts[0].strip()
        summary = parts[1].strip() if len(parts) > 1 else ""
        prev = by_title.get(title.lower())
        sec = dict(prev) if prev else {"title": title, "summary": summary, "key_points": []}
        if summary:
            if prev and summary != prev.get("summary", ""):
                sec["key_points"] = [summary] + list(prev.get("key_points", []))
            sec["summary"] = summary
        sec["title"] = title
        secs.append(sec)
    return dict(old, sections=secs)


def fact_check(llm, slides, outline, source=None, log=print, cancel=None, language="", mode="fix"):
    """Second pass: lines that contradict the source (or, without a source, clear factual errors).
    mode "fix": rewrite them; "flag": keep the wording and only mark them. Either way the slide gets
    slide["_fact"] = {"status": "fixed"/"flagged", "problem", "was"/"suggest", "source"} so the storyboard and
    fact_check.txt can show what was found."""
    log("Fact-checking the script" + (" (flag only, wording kept)…" if mode == "flag" else "…"))
    fixed = flagged = 0
    for sl in slides:
        sl.pop("_fact", None)
    by_sec = {}
    for i, sl in enumerate(slides):
        by_sec.setdefault(sl.get("section", ""), []).append(i)
    secs = {s["title"]: s for s in outline.get("sections", [])}
    for title, idxs in by_sec.items():
        if cancel and cancel():
            raise OllamaError("Cancelled")
        lines = "\n".join(f"{k}: {slides[i]['narration']}" for k, i in enumerate(idxs))
        if source:
            sec = secs.get(title, {})
            ref = src_mod.source_text_for(source, sec.get("source_sections"), title + " " + lines[:400])
            how = (f"Check every line against this source. Flag lines that contradict it or state specific facts "
                   f"(numbers, dates, names) it does not support.\nSource:\n<<<\n{ref}\n>>>")
        else:
            how = ("Using well-established knowledge, flag only lines with clear factual errors (wrong numbers, "
                   "dates, names, cause and effect). Do not flag opinions, simplifications or style.")
        user = f"""{how}
Script lines (index: text):
{lines}
For each flagged line give a corrected version that keeps the same tone, length and speaker voice{(' and stays in ' + language) if language and not language.lower().startswith('english') else ''}.
Return JSON: {{"fixes": [{{"index": 0, "problem": "short reason", "fixed": "corrected line"}}]}}  (empty list if all correct)"""
        try:
            data = llm.chat_json("You are a meticulous fact-checker for educational videos. Reply with JSON only.",
                                 user, log=log, cancel=cancel)
        except OllamaError as e:
            if "Cancelled" in str(e) or "reach" in str(e):
                raise
            continue
        for fx in (data.get("fixes", []) if isinstance(data, dict) else []) or []:
            try:
                k = int(fx.get("index"))
                new = re.sub(r"\s+", " ", str(fx.get("fixed") or "")).strip()
            except (TypeError, ValueError):
                continue
            if not (0 <= k < len(idxs)) or not new:
                continue
            sl = slides[idxs[k]]
            old = sl["narration"]
            if new == old:
                continue
            problem = re.sub(r"\s+", " ", str(fx.get("problem") or "not supported by the source")).strip()[:160]
            ok_len = 0.5 <= word_count(new) / max(1, word_count(old)) <= 1.7
            against = "source" if source else "general knowledge"
            if mode == "fix" and ok_len:
                sl["narration"] = new
                sl["_fact"] = {"status": "fixed", "problem": problem, "was": old, "source": against}
                fixed += 1
                log(f"  fixed slide {idxs[k] + 1}: {problem[:90]}")
            else:
                sl["_fact"] = {"status": "flagged", "problem": problem, "suggest": new, "source": against}
                flagged += 1
                log(f"  flagged slide {idxs[k] + 1}: {problem[:90]}")
    log(f"Fact-check done: {fixed} line(s) corrected, {flagged} flagged for you to check")
    return fixed + flagged


def fact_report(project):
    """Text of fact_check.txt: every slide the fact check changed or flagged."""
    rows = []
    for i, sl in enumerate(project.get("slides") or []):
        f = sl.get("_fact")
        if not isinstance(f, dict):
            continue
        if f.get("status") == "fixed":
            rows.append(f"Slide {i + 1} — FIXED ({f.get('problem', '')})\n  was: {f.get('was', '')}\n"
                        f"  now: {sl.get('narration', '')}")
        else:
            rows.append(f"Slide {i + 1} — CHECK THIS ({f.get('problem', '')})\n  says: {sl.get('narration', '')}\n"
                        f"  suggested: {f.get('suggest', '')}")
    src = (project.get("source") or {}).get("url") or (project.get("source") or {}).get("title") or ""
    head = ("Fact check of the script — checked against " + (src if src else "general knowledge (no source given)")
            + ".\nThe AI checker can be wrong too: for anything important, look it up yourself.\n\n")
    return head + ("\n\n".join(rows) if rows else "Nothing was changed or flagged.") + "\n"


def translate_project(llm, project, language, log=print, cancel=None, batch=8):
    """Translate every viewer-facing text of a project. Returns a new project dict."""
    import copy as _copy
    proj = _copy.deepcopy(project)
    slides = proj["slides"]
    log(f"Translating {len(slides)} slides into {language}…")
    head = llm.chat_json("You translate video scripts. Reply with JSON only.",
                         f"Translate into {language}. Return JSON {{\"title\": ..., \"description\": ..., "
                         f"\"thumbnail_text\": ...}}\n" + json.dumps({k: proj.get(k, "") for k in
                                                                     ("title", "description", "thumbnail_text")},
                                                                    ensure_ascii=False), log=log, cancel=cancel)
    for k in ("title", "description", "thumbnail_text"):
        if isinstance(head, dict) and head.get(k):
            proj[k] = str(head[k])
    for b in range(0, len(slides), batch):
        part = slides[b:b + batch]
        items = []
        for sl in part:
            items.append({"narration": sl.get("narration", ""), "caption": sl.get("caption", ""),
                          "section": sl.get("section", ""),
                          "bubbles": [f.get("say") or f.get("think") or "" for f in sl.get("figures", [])],
                          "labels": [p.get("label", "") for p in sl.get("props", [])]})
        log(f"  slides {b + 1}-{b + len(part)}")
        data = llm.chat_json("You translate video scripts naturally for narration. Reply with JSON only.",
                             f"Translate every string value into {language}, keeping the same structure and "
                             f"list lengths. Empty strings stay empty.\nReturn JSON {{\"items\": [...]}}\n"
                             + json.dumps(items, ensure_ascii=False), log=log, cancel=cancel)
        got = data.get("items", []) if isinstance(data, dict) else []
        for sl, src, tr in zip(part, items, got):
            if not isinstance(tr, dict):
                continue
            for k in ("narration", "caption", "section"):
                if tr.get(k) and src[k]:
                    sl[k] = str(tr[k])
            for f, t in zip(sl.get("figures", []), tr.get("bubbles") or []):
                if t and (f.get("say") or f.get("think")):
                    f["say" if f.get("say") else "think"] = str(t)
            for p, t in zip(sl.get("props", []), tr.get("labels") or []):
                if t and p.get("label"):
                    p["label"] = str(t)
    proj["language"] = language
    return proj


def suggest_topics(llm, niche="", n=12, avoid=(), log=print, cancel=None):
    """Brainstorm video topics. Returns [{"title", "hook"}]."""
    user = f"""Suggest {n} topics for long-form educational explainer videos on YouTube{(' about: ' + niche) if niche else ' across science, history, money, psychology, technology and nature'}.
Pick topics with real depth (enough material for 10-30 minutes), a curiosity hook, and lasting interest.
{('Avoid these, already suggested: ' + '; '.join(avoid)) if avoid else ''}
Return JSON: {{"topics": [{{"title": "the video title", "hook": "one sentence on why people will click"}}]}}"""
    data = llm.chat_json("You are a YouTube content strategist. Reply with JSON only.", user, log=log, cancel=cancel)
    out = []
    for t in (data.get("topics", []) if isinstance(data, dict) else data) or []:
        if isinstance(t, dict) and t.get("title"):
            out.append({"title": str(t["title"]).strip(), "hook": str(t.get("hook", "")).strip()})
        elif isinstance(t, str):
            out.append({"title": t.strip(), "hook": ""})
    return out


IDEA_ANGLES = {
    "Mixed": "a good mix of angles: basics, surprising facts, history, how it works, myths, comparisons",
    "Beginner basics": "beginner-friendly explainers that each answer one clear question",
    "Deep dives": "in-depth deep dives into one specific part, mechanism or case",
    "History & stories": "true stories, key events and the people behind them",
    "Myths & mistakes": "common myths, misconceptions and mistakes, and the truth behind them",
    "Comparisons & top lists": "comparisons (X vs Y) and ranked lists",
    "A series in order": "a series that builds step by step, from the basics to advanced, in watching order",
}


def ideas_from_topic(llm, topic, n=10, angle="Mixed", avoid=(), log=print, cancel=None):
    """Many distinct video ideas inside one topic, for a batch. Returns [{"title", "hook"}] without repeats."""
    how = IDEA_ANGLES.get(angle, IDEA_ANGLES["Mixed"])
    user = f"""Topic: {topic}

Suggest {n} different long-form explainer video ideas within this topic, as {how}.
Rules:
- Every idea must be its own video: no two ideas may cover the same question or overlap heavily.
- Each title is specific and clickable (not just the topic name), under 70 characters, no clickbait lies.
- Each must have enough real, factual material for a 10-20 minute video.
{('- Do not repeat or rephrase any of these existing videos: ' + '; '.join(avoid)) if avoid else ''}
Return JSON: {{"ideas": [{{"title": "the video title", "hook": "one sentence on what the viewer will learn"}}]}}"""
    data = llm.chat_json("You are a YouTube content strategist who plans video series. Reply with JSON only.",
                         user, log=log, cancel=cancel)
    if isinstance(data, dict):
        raw = data.get("ideas") or data.get("topics") or next((v for v in data.values() if isinstance(v, list)), [])
    else:
        raw = data if isinstance(data, list) else []
    out, seen = [], {re.sub(r"\W+", " ", a.lower()).strip() for a in avoid}
    for t in raw:
        title = str(t.get("title", "") if isinstance(t, dict) else t).strip().strip('"')
        if not title:
            continue
        key = re.sub(r"\W+", " ", title.lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": title, "hook": str(t.get("hook", "")).strip() if isinstance(t, dict) else ""})
    return out[:n]


SPEAKER_LINE = re.compile(r"^\s*([A-Z][\w .'-]{0,24}):\s+(.+)$")


def split_dialogue(text):
    """'Name: line' scripts -> [(speaker, text)], or None if the text isn't written that way."""
    lines = [l for l in text.splitlines() if l.strip()]
    hits = [SPEAKER_LINE.match(l) for l in lines]
    if not lines or sum(1 for h in hits if h) < max(2, len(lines) * 0.6):
        return None
    out = []
    for l, h in zip(lines, hits):
        if h:
            out.append([h.group(1).strip(), h.group(2).strip()])
        elif out:
            out[-1][1] += " " + l.strip()
    merged = []
    for spk, t in out:  # split long lines, keep speaker
        for c in split_text_into_chunks(t):
            merged.append((spk, c))
    return merged


def project_from_text(llm, text, title="My video", log=print, cancel=None, use_llm=True):
    dialogue = split_dialogue(text)
    if dialogue:
        speakers = list(dict.fromkeys(s for s, _ in dialogue))
        log(f"Found a conversation script: {', '.join(speakers)}")
        chunks = [c for _, c in dialogue]
    else:
        speakers = ["Narrator"]
        chunks = split_text_into_chunks(text)
    log(f"Split your script into {len(chunks)} slides")
    if use_llm and llm is not None:
        slides = scenes_for_narrations(llm, chunks, title, log=log, cancel=cancel)
    else:
        slides = [clean_slide({"narration": c, **heuristic_scene(c, i)}) for i, c in enumerate(chunks)]
    for i, sl in enumerate(slides):
        sl["speaker"] = dialogue[i][0] if dialogue else speakers[0]
    return {"title": title, "topic": title, "description": "", "format": "narrator" if not dialogue else "cast",
            "speakers": speakers, "slides": slides, "own_script": True}
