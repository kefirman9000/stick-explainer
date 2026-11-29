"""Start / stop / status for the helper programs: Ollama and ComfyUI."""
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import urlparse

import requests

WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WIN else 0
NEW_CONSOLE = 0x00000010 if WIN else 0


def _get(url, timeout=2):
    try:
        return requests.get(url, timeout=timeout).ok
    except Exception:
        return False


def _kill(args):
    subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)


def pids_on_port(port):
    """PIDs listening on a TCP port (Windows netstat, or lsof elsewhere)."""
    try:
        if WIN:
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                                 creationflags=NO_WINDOW).stdout
            pids = set()
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[3].upper() == "LISTENING" and parts[1].endswith(f":{port}"):
                    pids.add(int(parts[4]))
            return sorted(pids)
        out = subprocess.run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
        return [int(x) for x in out.split()]
    except Exception:
        return []


def kill_pid_tree(pid):
    if WIN:
        _kill(["taskkill", "/PID", str(pid), "/T", "/F"])
    else:
        _kill(["kill", "-9", str(pid)])


# ---------------------------------------------------------------- Ollama
class OllamaService:
    def __init__(self, url="http://localhost:11434"):
        self.url = url.rstrip("/")
        self.proc = None

    def running(self):
        return _get(self.url + "/api/tags")

    def exe(self):
        p = shutil.which("ollama")
        if p:
            return p
        p = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
        return p if os.path.isfile(p) else None

    def start(self, log=print):
        if self.running():
            log("Ollama is already running")
            return True
        from .script_gen import Ollama
        Ollama(self.url).ensure_running(log)
        log("Ollama started")
        return True

    def stop(self, log=print):
        if WIN:
            for name in ("ollama app.exe", "ollama.exe", "ollama_llama_server.exe"):
                _kill(["taskkill", "/IM", name, "/T", "/F"])
        else:
            port = urlparse(self.url).port or 11434
            for pid in pids_on_port(port):
                kill_pid_tree(pid)
        log("Ollama stopped (its GPU memory is free now)")

    def loaded_models(self):
        try:
            return [m["name"] for m in requests.get(self.url + "/api/ps", timeout=3).json().get("models", [])]
        except Exception:
            return []

    def free_vram(self, log=print):
        ms = self.loaded_models()
        for m in ms:
            try:
                requests.post(self.url + "/api/generate", json={"model": m, "keep_alive": 0}, timeout=10)
            except Exception:
                pass
        log("Unloaded " + (", ".join(ms) if ms else "nothing (no model was loaded)"))


# ---------------------------------------------------------------- ComfyUI
class ComfyService:
    def __init__(self, url="http://127.0.0.1:8188", folder=""):
        self.url = url.rstrip("/")
        self.folder = folder
        self.proc = None

    def running(self):
        return _get(self.url + "/system_stats")

    def launch_cmd(self):
        """Works with the Windows portable build, a git install with a venv, or ComfyUI Desktop's folder."""
        d = os.path.abspath(self.folder) if self.folder else ""
        if not d or not os.path.isdir(d):
            raise RuntimeError("Set your ComfyUI folder in the Look tab first (the folder with run_nvidia_gpu.bat, "
                               "or the one with main.py).")
        port = str(urlparse(self.url).port or 8188)
        emb = os.path.join(d, "python_embeded", "python.exe")
        if os.path.isfile(emb) and os.path.isfile(os.path.join(d, "ComfyUI", "main.py")):
            return [emb, "-s", os.path.join("ComfyUI", "main.py"), "--port", port], d
        if os.path.isfile(os.path.join(d, "main.py")):
            for py in (os.path.join(d, "venv", "Scripts", "python.exe"), os.path.join(d, ".venv", "Scripts",
                                                                                      "python.exe"),
                       os.path.join(d, "venv", "bin", "python"), os.path.join(d, ".venv", "bin", "python")):
                if os.path.isfile(py):
                    return [py, "main.py", "--port", port], d
            return [sys.executable.replace("pythonw.exe", "python.exe"), "main.py", "--port", port], d
        for bat in ("run_nvidia_gpu.bat", "run_cpu.bat"):
            if os.path.isfile(os.path.join(d, bat)):
                return ["cmd", "/c", bat], d
        raise RuntimeError("That folder doesn't look like ComfyUI (no main.py or run_nvidia_gpu.bat found).")

    def start(self, log=print, wait=180):
        import time
        if self.running():
            log("ComfyUI is already running")
            return True
        cmd, cwd = self.launch_cmd()
        log("Starting ComfyUI (its own window shows the progress)…")
        self.proc = subprocess.Popen(cmd, cwd=cwd, creationflags=NEW_CONSOLE)
        t0 = time.time()
        while time.time() - t0 < wait:
            if self.running():
                log("ComfyUI is ready")
                return True
            if self.proc.poll() is not None:
                raise RuntimeError("ComfyUI closed while starting. Check its window for the error.")
            time.sleep(1.5)
        raise RuntimeError("ComfyUI is taking too long to start. Check its window.")

    def stop(self, log=print):
        if self.proc and self.proc.poll() is None:
            kill_pid_tree(self.proc.pid)
        port = urlparse(self.url).port or 8188
        for pid in pids_on_port(port):
            kill_pid_tree(pid)
        self.proc = None
        log("ComfyUI stopped (its GPU memory is free now)")

    def free_vram(self, log=print):
        try:
            requests.post(self.url + "/free", json={"unload_models": True, "free_memory": True}, timeout=10)
            log("ComfyUI unloaded its models")
        except Exception as e:
            log(f"Couldn't reach ComfyUI: {e.__class__.__name__}")
