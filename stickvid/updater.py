"""In-app updates straight from GitHub (no git needed)."""
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile

import requests

from . import net

net.use_system_certificates()  # antivirus HTTPS scanning (e.g. Bitdefender) otherwise breaks updates

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_FILE = os.path.join(APP_DIR, "version.json")
KEEP = {"settings.json", "projects", "voices", ".venv", "tools", "version.json", "fonts", "music", "releases",
        "batch.json", "uploads.json", "youtube_token.json", "crash.log"}
RELEASE_TAG = "[release]"  # commits that only add download files; not an app update


def local_version():
    try:
        with open(VERSION_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"commit": "", "date": ""}


def latest(repo, branch="main"):
    """Newest commit that changed the app (skips '[release]' commits that only add download zips)."""
    r = _get(f"https://api.github.com/repos/{repo}/commits", params={"sha": branch, "per_page": 20},
                     timeout=15, headers={"Accept": "application/vnd.github+json"})
    if r.status_code == 404:
        raise RuntimeError(f"Repo {repo} (branch {branch}) not found or private.")
    r.raise_for_status()
    commits = r.json()
    pick = next((c for c in commits if not c["commit"]["message"].startswith(RELEASE_TAG)), commits[0])
    return {"commit": pick["sha"], "date": pick["commit"]["committer"]["date"],
            "message": pick["commit"]["message"].splitlines()[0]}


def _get(url, **kw):
    try:
        return requests.get(url, **kw)
    except requests.exceptions.RequestException as e:
        raise RuntimeError(net.friendly(e)) from None


def check(repo, branch="main"):
    new = latest(repo, branch)
    cur = local_version()
    return new, new["commit"] != cur.get("commit")


def apply_update(repo, branch="main", log=print):
    new = latest(repo, branch)
    log(f"Downloading {repo}@{new['commit'][:7]}…")
    r = _get(f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}", timeout=120)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    top = z.namelist()[0].split("/")[0]
    n = 0
    for info in z.infolist():
        rel = info.filename[len(top) + 1:]
        if not rel or info.is_dir():
            continue
        first = rel.split("/")[0]
        if first in KEEP or ".." in rel.split("/"):
            continue
        dest = os.path.join(APP_DIR, *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with z.open(info) as src, open(dest + ".new", "wb") as out:
            shutil.copyfileobj(src, out)
        os.replace(dest + ".new", dest)
        n += 1
    with open(VERSION_FILE, "w", encoding="utf-8") as f:
        json.dump(new, f)
    log(f"Updated {n} files. Checking packages…")
    req = os.path.join(APP_DIR, "requirements.txt")
    if os.path.isfile(req):
        flags = 0x08000000 if sys.platform == "win32" else 0
        subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install", "-q", "-r", req],
                       creationflags=flags)
    return new


def restart():
    os.execv(sys.executable, [sys.executable, os.path.join(APP_DIR, "app.py")])
