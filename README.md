# Stick Explainer

A Windows app that makes long informational videos with hand-drawn stick figure slides and natural narration.

**Topic, Wikipedia link, or pasted article → Ollama writes the script → stick figure slides → one or more voices → MP4 + subtitles + YouTube chapters.**

## What it does

- **Four ways to start:**
  - **A topic:** type one, or get ideas from **💡 Suggest topics** (Ollama brainstorms, optionally in your niche) or **📈 Wikipedia most-read today**. Double-click an idea to use it.
  - **A Wikipedia link** (any language) **or any web page:** the page is loaded and the script sticks to its facts. You can add a focus, e.g. "only the history part".
  - **A pasted article:** copy a whole Wikipedia page (Ctrl+A, Ctrl+C) and paste it. Reference lists, `[12]` and `[edit]` marks are cleaned out.
  - **Your own script, read as written.** Write `Sam: line` to make it a conversation.
- **Any length:** long videos are planned as an outline first, then written one section at a time, so 30-60+ minute videos stay on track. If a small model writes too little, it is asked to expand.
- **Formats:** a single narrator, two hosts talking, or three hosts. Each host gets their own voice.
- **Stick figure slides drawn by code:** 22 poses, 9 expressions, 60+ props (charts, money, globe, lightbulb and more), whiteboards with bullet points, big numbers, signs, and speech and thought bubbles. They're fast, consistent and don't need a GPU. There are four themes: Paper, Whiteboard, Chalkboard and Night.
- **Optional ComfyUI pictures** for every slide, or only the slides you tick.
- **Voices (the same choices as Shelf Reader):**
  - **Kokoro:** 23 natural English voices, free, on your PC (★ = best).
  - **Piper:** voices in 15+ languages, free, each one downloads once.
  - **Premium voices with your own key:** OpenAI, ElevenLabs, Microsoft Azure, Google Cloud.
  - **Voice cloning (Chatterbox):** clone any voice from a 10-20 second sample. This is optional and experimental.
  - **Narrator styles:** Natural, Documentary, Lecture, Energetic YouTuber, Calm and Dramatic. Each sets the pace and pauses, and premium voices also change how they perform.
  - **▶ Preview** any voice or any slide.
- **Output:** a 1080p MP4 (NVIDIA NVENC when available), an `.srt` subtitle file (or subtitles burned into the video), even loudness at -16 LUFS, optional background music, and `youtube_description.txt` with chapters and the source credit.
- **Editing:** edit any slide's narration, caption, speaker or scene before rendering. Re-renders only redo the slides you changed.
- **⟳ Update button:** pulls the newest version from GitHub. Your settings, projects and voices are kept.

## Install (Windows)

1. Install **Python 3.10-3.13** from python.org and tick *Add python.exe to PATH*.
2. Install **Ollama** from ollama.com and pull a model, e.g. `ollama pull qwen2.5:14b` (or `gemma3:12b`, `llama3.1:8b`). Bigger models write better long scripts.
3. Double-click **install.bat**, then **run.bat**. Use **run_debug.bat** if you want to see errors in a console.
4. Optional: **install_voice_clone.bat** for voice cloning (about 4 GB, uses PyTorch for CUDA 12.8 so RTX 50-series cards work).

Kokoro downloads its model (~330 MB) the first time you use it. Piper voices download one at a time (~64 MB each).

## Quick start

1. **Script tab:** choose a topic, link or article, set the length, format and host names, pick your Ollama model, then press **Write script**.
2. **Slides tab:** check and edit the slides. **Preview** redraws a slide and **▶ Hear this slide** plays it.
3. **Voice tab:** pick a voice for each host, a style and a speed.
4. **Look tab:** pick a theme, font, accent color and wobble, and choose whether ComfyUI draws the pictures.
5. **Render tab:** optionally add music, then press **Render video**. Output goes to `projects/<title>/`.

Press **Load sample** in the toolbar to try a ready-made 2-minute script without Ollama.

## ComfyUI pictures (optional)

1. Build a text-to-image workflow in ComfyUI.
2. Type `{{PROMPT}}` in the positive prompt box. You can also put `{{NEGATIVE}}` in the negative prompt and `{{SEED}}` in the seed field.
3. Use **Workflow → Export (API)** and choose that file in the **Look** tab.

`workflows/sdxl_stickfigure_api.json` is an example for SDXL checkpoints; change `ckpt_name` to your model. The slide's caption is drawn on top of the picture.

## Scene format (Slides tab)

```json
{"figures": [{"pose": "point", "expression": "happy", "position": "left",
              "holding": "book", "above": "lightbulb", "say": "Look at this!"}],
 "props":   [{"name": "chart_up", "position": "right", "label": "Growth"},
             {"name": "board", "label": "Point one\nPoint two"}]}
```

## Updates

The ⟳ Update button downloads the newest version from `kefirman9000/stick-explainer` (change `github_repo` in `settings.json` to use a different repo).

## Credits

- Voices: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) via kokoro-onnx, Piper via [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), and Chatterbox by Resemble AI.
- Wikipedia text is CC BY-SA 4.0. The video description credits the source automatically.
