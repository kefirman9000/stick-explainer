"""Optional: render slide pictures with your local ComfyUI instead of drawing them in code.

In ComfyUI: build any text-to-image workflow, type {{PROMPT}} into the positive prompt box
(and optionally {{SEED}} into the seed field, {{NEGATIVE}} into the negative prompt), then use
Workflow > Export (API) and pick that .json in the app's settings.
"""
import copy
import io
import json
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
            if "{{PROMPT}}" not in json.dumps(wf):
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

    def generate(self, scene_prompt, seed=None, cancel=None):
        seed = seed if seed is not None else random.randint(1, 2 ** 31)
        wf = self._fill(copy.deepcopy(self.workflow()), {
            "{{PROMPT}}": self.style_prefix + scene_prompt, "{{NEGATIVE}}": self.negative, "{{SEED}}": seed})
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
                    raise RuntimeError("ComfyUI reported an error running the workflow")
                for node_out in entry.get("outputs", {}).values():
                    for im in node_out.get("images", []):
                        q = {"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                             "type": im.get("type", "output")}
                        data = requests.get(self.url + "/view", params=q, timeout=60).content
                        return Image.open(io.BytesIO(data)).convert("RGB")
                if status.get("completed"):
                    raise RuntimeError("Workflow finished but produced no image output (add a Save Image node)")
            time.sleep(1.0)
        raise RuntimeError("ComfyUI timed out")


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
