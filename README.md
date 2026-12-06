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
- **Stick figure slides drawn by code:** 22 poses, 9 expressions, 60+ props (charts, money, globe, lightbulb and more), whiteboards with bullet points, big numbers, signs, and speech and thought bubbles. They're fast, consistent and don't need a GPU. Slides have a soft lit background, a floor with shadows, a highlighter-style headline and a new colour for each section. There are eight themes: Paper, Whiteboard, Sunny, Pastel, Mint, Chalkboard, Night and Blueprint.
- **Optional ComfyUI pictures** for every slide, or only the slides you tick.
- **Voices (the same choices as Shelf Reader):**
  - **Kokoro:** 23 natural English voices, free, on your PC (★ = best).
  - **Piper:** voices in 15+ languages, free, each one downloads once.
  - **Premium voices with your own key:** OpenAI, ElevenLabs, Microsoft Azure, Google Cloud.
  - **Voice cloning (Chatterbox):** clone any voice from a 10-20 second sample. This is optional and experimental.
  - **Your own voices (Mynah):** if you use [Mynah](https://github.com/kefirman9000/mynah) 1.3 or newer, your saved cloned voices show up at the top of the voice list (🐦). Mynah does the speaking on this PC; if it isn't open, it starts in the background and closes itself after 30 idle minutes.
  - **Narrator styles:** Natural, Documentary, Lecture, Energetic YouTuber, Calm and Dramatic. Each sets the pace and pauses, and premium voices also change how they perform.
  - **▶ Preview** any voice or any slide.
- **🎹 Studio Lab music:** if you have [Studio Lab](https://github.com/kefirman9000/studio-lab), pick a *🎹 Studio Lab* track in the music list (Lo-fi chill, Calm ambient, Cinematic documentary, Soft piano, Uplifting, Downtempo, Jazz hop, Synthwave, Neoclassical strings, Bossa nova, or Auto to fit the topic). Every video gets new, original music made for its length: no licence to check and nothing for Content ID to match. The lead melody is left out so it doesn't fight the voice, and long videos get a few tracks joined with crossfades. Stick Explainer finds Studio Lab in its usual install folder, or set the folder in the Render tab. If it isn't found, the built-in music is used.
- **Output:** a 1080p MP4 (NVIDIA NVENC when available), an `.srt` subtitle file (or subtitles burned into the video), even loudness at -16 LUFS, optional background music, and `youtube_description.txt` with chapters and the source credit. On the ★ Easy tab, **📝 YouTube description** (next to *Open my video*) opens it to edit, set hashtags and copy.
- **Editing:** edit any slide's narration, caption, speaker or scene before rendering. Re-renders only redo the slides you changed.
- **Animated stick figures:** they blink, their mouths move with the voice, and they gesture while talking.
- **Extras for every video:** a 1280×720 thumbnail, plus up to 10 vertical **Shorts** (under 60 seconds, with big captions) cut from the strongest moments.
- **Sound:** whooshes on new sections and pops or dings on big moments, plus three built-in music tracks (Calm pad, Curious plucks, Soft keys) made by the app, so there's nothing to license.
- **Fact-check pass:** a second Ollama pass checks the script against the Wikipedia or article source (or against general knowledge) and fixes wrong lines.
- **14 languages:** the script is written in the language you choose and the voices switch automatically (Kokoro for Spanish, French, Italian, Portuguese and Hindi; Piper for the rest). **Translate this project** makes a copy of any project in another language.
- **ComfyUI video clips (optional):** animates key slides with your own image-to-video workflow, such as Wan 2.2.
- **YouTube upload:** sends the video with its title, description, chapters, tags, thumbnail and subtitles, plus the Shorts.
- **Batch mode:** queue many topics or links and let it make (and upload) them one after another, for example overnight.
- **Ideas from a topic:** type a topic ("Ancient Rome"), choose how many and an angle (basics, deep dives, myths, history, comparisons or a step-by-step series), tick the ideas you like and add them all to the batch.
- **Start/Stop buttons** for Ollama and ComfyUI, with live status. **Free GPU** unloads their models from graphics memory, and Ollama's model is unloaded automatically before the voice and video steps.
- **Recurring hosts:** each host keeps the same signature color and item in every video (glasses, cap, top hat, beanie, bow, long hair, ponytail, beard, scarf, headphones, tie or crown), with optional name tags.
- **Things appear as they're mentioned:** props, chart panels and whiteboard bullets pop in when the narrator says them, with an optional pop sound.
- **Charts that fit the numbers:** real numbers from the script become the right kind of picture: a big stat for one number, side-by-side cards with "about 3× as much" for two, a timeline for dates, a line for trends, a donut for parts of a whole and sorted bars for rankings. Values like "20 million" or "70–85 million" are understood.
- **Honest charts:** every number on a chart, pictogram or gauge is checked against what the narrator actually says (digits or words). Made-up values are removed (switch: *Charts only use numbers the script says*).
- **Charts that build themselves:** bars grow with counting numbers, lines draw left to right, donuts sweep round, the gauge needle swings, and steps, cycles and pyramids appear piece by piece when they're mentioned (switch: *Animate charts*).
- **Smart layout** (Look tab, each can be switched off): a balanced layout keeps the figure on the left and the graphic toward the middle, with big charts using the full width, so nothing jumps from side to side. Question-and-answer slides are joined: the question shows first, then the headline changes and the answer builds in beside it. Plain slides that mention "68%", "1 in 4" or "$25 billion" get a matching graphic.
- **Maps:** "where" moments get a map that zooms to the countries, US states or cities being talked about, highlighted in the section colour, with city dots. Map data is Natural Earth (public domain).
- **Size comparisons:** things drawn to true scale on one floor (a person, a bus, a pyramid, Everest); anything too small to see gets a magnifier bubble with "1,375× smaller".
- **Icon library:** 2,000+ Lucide icons (microscope, castle, virus, crown …) drawn in the same hand-drawn style, for anything the built-in drawings don't cover.
- **Camera moves (off by default):** a gentle push toward the graphic when it appears; turn it on in the Look tab or Easy → More options.
- **Signature voice:** blend two Kokoro voices (e.g. Heart 70% + Bella 30%) into a voice that's only yours, on the Voice tab; it also shows up as ★ My signature voice on the Easy tab.
- **Safe for monetized videos:** Lucide icons are ISC/MIT licensed (license file included in `stickvid/icons`), Natural Earth maps are public domain, and Kokoro voices are Apache-2.0. None of them need a credit in your videos.
- **Start with a question** (Easy tab): the video opens with one intriguing question about the subject, which the next slides answer.
- **No filler:** "stay tuned", "stick around", "let's dive in", "in this video we'll…", "more on that later" and asking for likes or subscribes are kept out of the script, and removed from older scripts when they're rendered (your own pasted scripts are never changed). Switch: *No "stay tuned" filler*.
- **Analogies** (Script tab): each middle section explains its hardest idea with one everyday comparison, and that slide's picture shows it.
- **Emphasis** (Voice tab): a short beat before turns like "But…", "Here's the thing…" or "It turns out…", and key numbers and exclamations read a little slower so they land.
- **Moving text** (Look tab): the most memorable line of a section can appear as big words, one by one, as they're spoken.
- **Recap slide** (Script tab): near the end, a whiteboard with the 3–4 things to remember and a short spoken summary.
- **Dark mode:** 🌙 Dark / ☀ Light in the title bar (the app restarts to switch; your project is saved first).
- **Voice polish:** every line goes through a light studio chain: matched loudness (so hosts and voice engines sound the same), rumble removed, harsh "s" sounds softened, gentle compression and a limiter. Presets: Clean (default), Warm, Crisp, Radio, or Off (Voice tab, or Easy → More options).
- **Names with initials:** "John F. Kennedy", "J. R. R. Tolkien" and "Samuel L. Jackson" are read smoothly (the voice no longer stops at the dot as if the sentence ended), and a middle "I." or "V." is no longer read as a Roman numeral.
- **Smart pacing:** key facts and the answer after a question are read a little slower, quick transitions ("So,", "Next,") a little faster, and there's a beat before a reveal. On by default.
- **Pronunciation check (optional):** after recording, a speech-to-text model (Whisper, running on your PC) listens to every slide and lists words that came out wrong — names read the way they're spelled, like "Her my one" for Hermione. A window lets you type how each should be said and saves it to your pronunciation list; the next render only re-records those slides. Install it once from the Voice tab (about 100 MB, plus a 250-500 MB model on first use). Results are also saved as `pronunciation_check.txt`.
- **Auto length:** pick *Auto (natural length)* on the ★ Easy tab (or tick *Auto* next to Length in the Script tab) and the writer decides how long the video should be: it plans only the sections with real material and how long each one needs, between 3 and 25 minutes. A simple question stays short, a rich history runs longer, and nothing is padded. With a source article, the length also stays within what the article can support.
- **Voices on the ★ Easy tab:** the Voice list can show the 12 best picks or every voice (women, men, American, British, other languages, premium and cloned), each with a ▶ to hear it. The same row has the reading style and speaking speed, and with two or three hosts you can pick each host's voice (or leave it on Auto for a voice that suits the first). Switching to another language swaps English voices for ones that speak it.
- **More options on the ★ Easy tab:** open *More options ▾* for audience, tone, reading style, speaking speed, look, background music, real photos, animated figures and camera moves (the same switches as on the other tabs), and *Who talks* now has *Three hosts (panel)*.
- **Graphics stay on screen:** by default every graphic comes in within the first second or so of its slide and stays (whiteboard lines fill in over the first half of the line), and a slide with only a stick figure gets a picture of what it's about. Look → Smart layout → *Graphics appear* can switch back to "when the narrator mentions them" or "all at once".
- **Smooth camera:** zooms are done by ffmpeg on every frame (30 fps, quarter-pixel steps) instead of in steps.
- **YouTube description generator:** 📝 Description in the title bar: a hook, "In this video" points, chapters with timestamps, your own links (saved once), image credits and hashtags (YouTube shows the first 3 above the title), plus 15 search tags for the upload. Edit, copy, regenerate with AI, or save it for the upload.
- **Queue:** ＋ Add to queue on the ★ Easy tab (or press Make my video while one is running) — each queued video keeps the options it was added with and starts by itself when the current one is done.
- **Topic suggestions:** after each video, "More videos like this" ideas appear on the Easy tab; one click adds one to the queue. 💡 Suggest topics asks for more any time.
- **Pictures from the Wikipedia article:** for a Wikipedia link (or the article found for your topic), the article's own pictures are placed on the slides that talk about them — main picture near the start, at most one slide in two, never back to back. Only pictures that fit the screen well (big enough, not too tall or too wide; no flags, logos, maps or icons).
- **Only pictures you can use in monetized videos:** every real picture must have a free license — public domain, CC0 or CC BY (credit added to the description). Share-alike (CC BY-SA) is off by default because it's unclear whether it reaches a whole video; you can allow it in the Look tab. Non-commercial, no-derivatives, fair-use and local Wikipedia files are never used, nor files Commons flags for trademarks or insignia. Each photo gets a short caption underneath saying what it shows and a short credit in its corner that names the source ("Photo: Jane Doe · CC BY 4.0 · Wikimedia"); the full credit line is in the description (switches in the Look tab). Each render saves `picture_licenses.txt` listing every picture, its license, author, source and page.
- **Approve the pictures (on by default):** before the video is made, a window shows every real picture with its slide, caption, credit, source and a link to its license page. **Keep** it, **⟳ Swap** it for the next result, **🔎 More pictures** to search with your own words and pick from up to 8 free pictures from every source, or **✕ Remove** it (the slide stays drawn). **＋ Add a picture to a slide** puts one on a slide that didn't get one. Turn it off on the ★ Easy tab (*Approve pictures first*) or in the Look tab when you want videos made without waiting, e.g. for a long queue.
- **Fact check you can see:** the fact-check pass (Script tab / Easy) can either fix the lines it finds or **only flag them** and keep your wording. Either way the slide shows what was found (Slides tab, under the preview), the storyboard marks it ("check fact: …" in orange, "fact fixed" in blue), and each render saves `fact_check.txt` with every line it changed or flagged, before and after.
- **Works with antivirus HTTPS scanning:** downloads and updates also trust the Windows certificate store, so antivirus programs that scan encrypted traffic (e.g. Bitdefender *Encrypted Web Scan*) or company networks no longer cause "SSL: CERTIFICATE_VERIFY_FAILED" errors. Connections are still fully checked.
- **Pictures that fit the slide:** searches use the most concrete thing a slide is about (the headline's real subject, or a name or place from the narration, plus the video's topic), and every picture found must actually be about those words in its title, description or categories. When nothing clearly fits, the slide stays drawn instead of getting a random picture. Wikipedia-page pictures need a real match with a slide too.
- **Pictures of people:** allowed by default, to show who someone is or what they did (switch in the Look tab). The license is checked exactly like any other picture. Publicity / personality rights limit using a person to sell or endorse something, so these pictures are never put in the thumbnail, and you shouldn't use them in ads or sponsor segments or suggest the person backs your video. Pictures of children are never used.
- **Picture sources:** Wikimedia Commons first; when it has nothing free for a slide, the app also looks in (each can be switched off in the Look tab):
  - **NASA Image Library** — generally not copyrighted. NASA logos/insignia and anything crediting someone else or mentioning copyright are skipped.
  - **Openverse** — only CC0, public domain or CC BY (CC BY-SA if allowed) marked for commercial use; pictures tagged with logos are skipped. The credit names the original site (e.g. "· Flickr").
  - **Smithsonian Open Access** — CC0 media only. Needs a free key from [api.data.gov/signup](https://api.data.gov/signup/), pasted in the Look tab.
  - **The Met Open Access** — public-domain artworks (CC0).

  CC0 and public domain cover copyright only; trademarks and some buildings can carry other rights, which is why those are avoided, and people are shown only to inform. For anything high-stakes, check the page listed in `picture_licenses.txt`.
- **Photo styles:** photos alternate between a taped frame, a tilted polaroid with a handwritten caption, and a full-screen documentary look (headline over the photo, caption and credit at the bottom). Pick one style or keep *Mixed* in Look → Pictures.
- **Lots of pictures:** turn it on (Look → Pictures or Easy → More options) and plain slides also get a real photo that matches their headline and the video's topic — same free-for-monetized-videos rules, never two photo slides in a row.
- **Storyboard:** 🗂 Storyboard shows every slide on one sheet in a couple of seconds, with timestamps and likely problems flagged (empty picture, a slide on screen too long, the same picture twice). Click a slide to edit it. Tick *Check the slides first* and the Easy tab stops after writing so you can look before the long render.
- **All the switches in one place:** the ★ Easy tab has a Script row (fact-check, check the outline, honest charts) and a Video row (check the slides, animate charts, captions on the video, thumbnail, Shorts). Batch never stops to ask.
- **Diagrams for ideas, not just numbers:** steps with arrows, a cycle, a Venn diagram, a "1 in 4" pictogram of little people, a gauge, a quote card, a two-column comparison or pros-and-cons table, a pyramid of levels and a dictionary-style definition card. The AI writer picks them where they explain things best.
- **Reads like a narrator:** numbers, years, money, times, Roman numerals (Henry VIII, World War II) and abbreviations are spoken naturally, with pauses that follow the punctuation (the same rules as Shelf Reader). **Show what it'll say** on the Voice tab shows the exact text and pauses.
- **Thumbnail and Shorts are separate options**, so you can make just a thumbnail.
- **Real pictures:** maps, places, objects and historical images from Wikimedia Commons, NASA, Openverse, the Smithsonian and The Met (free licenses only, never photos of people), framed on the slide, with the credit shown and added to the description.
- **Branding:** a 3-second intro with your channel name or logo, an end-screen outro with guides for YouTube's end-screen elements, and a corner watermark.
- **Title options:** 3 titles and 3 thumbnail texts to pick from, plus alternate thumbnails for YouTube's "Test & compare".
- **Pronunciation fixes:** a simple `word = how to say it` list.
- **Scheduled uploads:** publish one video every N days at your chosen time. Batch hands out the dates automatically, and Shorts follow a few hours after their video.
- **Learn from your videos:** YouTube Analytics shows views, average % watched, how many viewers are still watching at 30 seconds, and the exact slides where people leave. Ollama turns that into lessons that are added to every new script.
- **🩺 Check my setup:** tests Python, packages, ffmpeg, the NVIDIA encoder, fonts, disk space, internet, Ollama (with a live test), your voice, ComfyUI and YouTube, then makes a 10-second test video. Each problem comes with a plain-English fix, and **Copy diagnostics** gives you a report to paste when asking for help (no API keys included). It's offered on first launch.
- **Outline approval:** see the plan before the script is written, then reorder, cut, add or reword sections (tick "Check the outline first"). Batch skips this so it can run unattended.
- **Music ducking:** background music dips under the voice and comes back up in pauses.
- **Faster rendering:** animation frames are drawn on several CPU cores at once, and clips are encoded two or three at a time.
- **⟳ Update button:** pulls the newest version from GitHub. Your settings, projects and voices are kept.

## Download (Windows)

**[⬇ StickExplainer-Windows-v1.0.31.zip](https://github.com/kefirman9000/stick-explainer/raw/main/releases/StickExplainer-Windows-v1.0.31.zip)** — unzip it anywhere, then follow the steps below. Newer versions arrive through the app's ⟳ Update button.

## How to use it (Windows)

1. Download the zip above (or click **Code → Download ZIP**), then unzip it anywhere (for example, your Desktop).
2. Double-click **Start Stick Explainer.bat**.
   - The first time, it installs everything by itself, including Python and Ollama if you don't have them (say **Y** when it asks). Just wait.
   - After that, the same file opens the app straight away.
3. In the **★ Easy** tab, type a topic (or paste a Wikipedia link or an article, or press **🎲 Give me an idea**), choose how long, who talks, the voice and the language, and press **🎬 Make my video**.

That's all. The video opens by itself when it's done.

- The first video takes longer, because the AI writer (about 4.7 GB) and the voice (about 330 MB) download once. Ollama is started for you, and a model is downloaded automatically if you don't have one.
- Stuck? Press **🩺 Check my setup** in the app, then **📋 Copy diagnostics** and paste the result when asking for help. If the app won't open at all, double-click **Troubleshoot (shows errors).bat**. If the app ever closes by itself, the reason is saved in `crash.log`.
- Optional: **install_voice_clone.bat** adds voice cloning (about 4 GB, works on RTX 50-series cards).

## More control (the other tabs)

1. **Script:** start from a topic (with 💡 idea suggestions or 📈 Wikipedia most-read), a link, a pasted article, or your own script. Choose 1-3 hosts and the Ollama model.
2. **Slides:** edit narration, captions, speakers and scenes. **Preview** redraws a slide and **▶** plays it.
3. **Voice:** pick a voice for each host, a style, and a speed; add premium keys or a cloning sample.
4. **Look:** choose a theme, font, accent and wobble, and whether ComfyUI draws the pictures.
5. **Render:** music (built-in or your own), sound effects, thumbnail and Shorts, subtitles, the encoder, and YouTube (connect once, then upload).
6. **Batch:** a queue of topics or links that are made one after another.
7. **Channel:** host looks, branding (name, logo, intro, outro, watermark), the upload schedule, and the analytics and lessons.

The bar at the top shows whether **Ollama** and **ComfyUI** are running and has **Start / Stop / Free GPU** buttons for each, plus **Stop sound** and **Stop current job**. To use ComfyUI's Start button, set your ComfyUI folder in the Look tab (portable build, git install or a folder with `main.py`).

### YouTube setup (one time)

1. Go to the [Google Cloud console](https://console.cloud.google.com/apis/library/youtube.googleapis.com), create a project and enable **YouTube Data API v3**.
2. Set up the **OAuth consent screen** as External and add yourself as a test user.
3. Go to **Credentials → Create OAuth client ID → Desktop app**, then download the JSON file.
4. In the Render tab, pick that file and press **Connect**. Sign in once.

Uploads are private by default. Choose **scheduled** to use the time and spacing set in the Channel tab. Custom thumbnails only work once your channel is phone-verified. If you connected before analytics existed, press **Connect** once more so the app can read your stats.

### ComfyUI video clips (Wan 2.2 etc.)

1. Build your image-to-video workflow in ComfyUI.
2. Type `{{IMAGE}}` as the **Load Image** file name and `{{PROMPT}}` in the positive prompt. You can also put `{{SEED}}` in the seed field.
3. Use **Export (API)** and pick the file in the Look tab.
4. Choose to animate the first slide of each section, or only the slides you tick in the Slides tab (**ComfyUI video clip**). Clips loop for as long as the narration runs.

Press **Load sample** in the toolbar to try a ready-made script without Ollama.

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
