"""Optional: render slide pictures with your local ComfyUI instead of drawing them in code.

In ComfyUI: build any text-to-image workflow, type {{PROMPT}} into the positive prompt box
(and optionally {{SEED}} into the seed field, {{NEGATIVE}} into the negative prompt), then use
Workflow > Export (API) and pick that .json in the app's settings.
"""
import copy
import io
import json
import os
import random
import time
import uuid

import requests
from PIL import Image

STYLE_PREFIX = ("simple hand-drawn stick figure cartoon, thick black marker lines, round heads with dot eyes, "
                "flat pastel accent colors, plain off-white paper background, minimalist explainer video style, "
                "clean composition, no text, ")
NEGATIVE = "text, letters, words, watermark, realistic, photo, 3d render, detailed faces, shading, clutter"


class ComfyClient:
    def __init__(self, url="http://127.0.0.1:8188", workflow_path="", style_prefix=STYLE_PREFIX,
                 negative=NEGATIVE, timeout=600):
        self.url = url.rstrip("/")
        self.workflow_path = workflow_path
        self.style_prefix = style_prefix
        self.negative = negative
        self.timeout = timeout
        self._wf = None

    def ping(self):
        r = requests.get(self.url + "/system_stats", timeout=5)
        r.raise_for_status()
        return True

    def workflow(self):
        if self._wf is None:
            if not self.workflow_path:
                raise RuntimeError("No ComfyUI workflow chosen. Export one in API format (see README).")
            with open(self.workflow_path, "r", encoding="utf-8") as f:
                wf = json.load(f)
            if "nodes" in wf and "links" in wf:
                raise RuntimeError("That workflow is the normal UI format. In ComfyUI use Workflow > Export (API).")
            if "{{PROMPT}}" not in json.dumps(wf) and "{{IMAGE}}" not in json.dumps(wf):
                raise RuntimeError("Put {{PROMPT}} in your workflow's positive prompt text before exporting.")
            self._wf = wf
        return self._wf

    @staticmethod
    def _fill(obj, values):
        if isinstance(obj, dict):
            return {k: ComfyClient._fill(v, values) for k, v in obj.items()}
        if isinstance(obj, list):
            return [ComfyClient._fill(v, values) for v in obj]
        if isinstance(obj, str):
            if obj.strip() == "{{SEED}}":
                return values["{{SEED}}"]
            for k, v in values.items():
                if k != "{{SEED}}":
                    obj = obj.replace(k, str(v))
        return obj

    def _run(self, wf, cancel=None):
        """Queue a filled workflow and wait; returns the list of output files."""
        cid = str(uuid.uuid4())
        r = requests.post(self.url + "/prompt", json={"prompt": wf, "client_id": cid}, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"ComfyUI rejected the workflow: {r.text[:400]}")
        pid = r.json()["prompt_id"]
        t0 = time.time()
        while time.time() - t0 < self.timeout:
            if cancel and cancel():
                requests.post(self.url + "/interrupt", timeout=5)
                raise RuntimeError("Cancelled")
            h = requests.get(f"{self.url}/history/{pid}", timeout=10).json()
            if pid in h:
                entry = h[pid]
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    msgs = [m for m in status.get("messages", []) if m and m[0] == "execution_error"]
                    detail = msgs[0][1].get("exception_message", "") if msgs else ""
                    raise RuntimeError("ComfyUI reported an error running the workflow. " + detail[:300])
                files = []
                for node_out in entry.get("outputs", {}).values():
                    for key in ("videos", "gifs", "images", "animated"):
                        for it in node_out.get(key, []) or []:
                            if isinstance(it, dict) and it.get("filename"):
                                files.append(it)
                if files:
                    return files
                if status.get("completed"):
                    raise RuntimeError("Workflow finished but produced no output (add a Save node)")
            time.sleep(1.0)
        raise RuntimeError("ComfyUI timed out")

    def _download(self, it):
        q = {"filename": it["filename"], "subfolder": it.get("subfolder", ""), "type": it.get("type", "output")}
        return requests.get(self.url + "/view", params=q, timeout=300).content

    def upload_image(self, path):
        with open(path, "rb") as f:
            r = requests.post(self.url + "/upload/image", files={"image": (os.path.basename(path), f, "image/png")},
                              data={"overwrite": "true"}, timeout=60)
        r.raise_for_status()
        j = r.json()
        return (j.get("subfolder") + "/" if j.get("subfolder") else "") + j["name"]

    def generate(self, scene_prompt, seed=None, cancel=None):
        seed = seed if seed is not None else random.randint(1, 2 ** 31)
        wf = self._fill(copy.deepcopy(self.workflow()), {
            "{{PROMPT}}": self.style_prefix + scene_prompt, "{{NEGATIVE}}": self.negative, "{{SEED}}": seed})
        files = self._run(wf, cancel)
        img = next((f for f in files if f["filename"].lower().endswith((".png", ".jpg", ".jpeg", ".webp"))),
                   files[0])
        return Image.open(io.BytesIO(self._download(img))).convert("RGB")

    def generate_video(self, prompt, image_path, out_path, seed=None, cancel=None):
        """Image-to-video (e.g. Wan 2.2 I2V). The workflow needs {{IMAGE}} as the Load Image file name."""
        wf = self.workflow()
        if "{{IMAGE}}" not in json.dumps(wf):
            raise RuntimeError("The video workflow needs {{IMAGE}} typed as the Load Image file name.")
        name = self.upload_image(image_path)
        seed = seed if seed is not None else random.randint(1, 2 ** 31)
        wf = self._fill(copy.deepcopy(wf), {"{{PROMPT}}": prompt, "{{NEGATIVE}}": self.negative or NEGATIVE,
                                            "{{SEED}}": seed, "{{IMAGE}}": name})
        files = self._run(wf, cancel)
        vids = [f for f in files if f["filename"].lower().endswith((".mp4", ".webm", ".mov", ".gif", ".webp"))]
        if not vids:
            raise RuntimeError("The video workflow didn't output a video file (use Save Video / Video Combine).")
        best = sorted(vids, key=lambda f: not f["filename"].lower().endswith((".mp4", ".webm", ".mov")))[0]
        data = self._download(best)
        ext = os.path.splitext(best["filename"])[1].lower()
        if ext in (".mp4", ".webm", ".mov"):
            tmp = out_path + ext
            with open(tmp, "wb") as f:
                f.write(data)
            from .ffmpeg_util import ffmpeg_exe, run_quiet
            run_quiet([ffmpeg_exe(), "-y", "-i", tmp, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                       "-pix_fmt", "yuv420p", out_path])
            os.remove(tmp)
        else:
            tmp = out_path + ext
            with open(tmp, "wb") as f:
                f.write(data)
            from .ffmpeg_util import ffmpeg_exe, run_quiet
            run_quiet([ffmpeg_exe(), "-y", "-i", tmp, "-c:v", "libx264", "-pix_fmt", "yuv420p", out_path])
            os.remove(tmp)
        return out_path


def scene_to_prompt(slide):
    if slide.get("image_prompt"):
        return slide["image_prompt"]
    bits = []
    for f in slide.get("figures", []):
        bits.append(f"a stick figure {f.get('pose', 'standing')} looking {f.get('expression', 'happy')}")
        if f.get("holding"):
            bits.append(f"holding a {f['holding'].replace('_', ' ')}")
    for p in slide.get("props", []):
        if p.get("name") not in ("board", "text", "sign"):
            bits.append(f"a {p['name'].replace('_', ' ')}")
    return ", ".join(bits) or slide.get("caption", "")
