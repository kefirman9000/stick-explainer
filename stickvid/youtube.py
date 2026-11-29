"""Upload to YouTube with your own Google account (OAuth). One-time setup:

1. Google Cloud console -> create a project -> enable "YouTube Data API v3".
2. OAuth consent screen: External, add yourself as a test user.
3. Credentials -> Create OAuth client ID -> Desktop app -> Download JSON.
4. In the app's Render tab pick that JSON, press "Connect YouTube" and sign in once.
The sign-in is saved in youtube_token.json next to the app (keep it private).
"""
import os

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN = os.path.join(APP_DIR, "youtube_token.json")
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl"]
SETUP_URL = "https://console.cloud.google.com/apis/library/youtube.googleapis.com"
PRIVACY = ["private", "unlisted", "public"]


def _libs():
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        return Credentials, InstalledAppFlow, Request, build, MediaFileUpload
    except ImportError as e:
        raise RuntimeError("YouTube upload needs Google's libraries. Close the app and double-click "
                           "'Start Stick Explainer.bat' again to install them.") from e


def connected():
    return os.path.isfile(TOKEN)


def connect(client_secret, log=print):
    Credentials, InstalledAppFlow, Request, build, _ = _libs()
    creds = None
    if os.path.isfile(TOKEN):
        creds = Credentials.from_authorized_user_file(TOKEN, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None
    if not creds or not creds.valid:
        if not client_secret or not os.path.isfile(client_secret):
            raise RuntimeError("Pick your Google OAuth client file (client_secret...json) first. "
                               "See the steps in the Render tab.")
        log("A browser window opens: sign in to the Google account that owns your channel…")
        flow = InstalledAppFlow.from_client_secrets_file(client_secret, SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True)
    with open(TOKEN, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
    name = ch[0]["snippet"]["title"] if ch else "(no channel on this account)"
    log(f"Connected to YouTube channel: {name}")
    return yt, name


def disconnect():
    if os.path.isfile(TOKEN):
        os.remove(TOKEN)


def upload(yt, video, title, description, tags=(), privacy="private", thumbnail=None, srt=None,
           language="en", category="27", log=print, progress=None, cancel=None):
    _, _, _, _, MediaFileUpload = _libs()
    body = {"snippet": {"title": title[:100], "description": description[:4900], "tags": list(tags)[:30],
                        "categoryId": category, "defaultLanguage": language, "defaultAudioLanguage": language},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    media = MediaFileUpload(video, chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    log(f"Uploading {os.path.basename(video)} ({privacy})…")
    resp = None
    while resp is None:
        if cancel and cancel():
            raise RuntimeError("Cancelled")
        status, resp = req.next_chunk()
        if status and progress:
            progress(status.progress())
    vid = resp["id"]
    log(f"Uploaded: https://youtu.be/{vid}")
    if thumbnail and os.path.isfile(thumbnail):
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumbnail, mimetype="image/png")).execute()
            log("  thumbnail set")
        except Exception as e:
            log(f"  thumbnail not set (YouTube allows custom thumbnails after phone verification): {str(e)[:120]}")
    if srt and os.path.isfile(srt):
        try:
            yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": language,
                                                                   "name": "Subtitles", "isDraft": False}},
                                 media_body=MediaFileUpload(srt, mimetype="application/octet-stream")).execute()
            log("  subtitles added")
        except Exception as e:
            log(f"  subtitles not added: {str(e)[:120]}")
    return f"https://youtu.be/{vid}"


LANG_CODES = {"English": "en", "Spanish": "es", "French": "fr", "Italian": "it", "Portuguese": "pt", "Hindi": "hi",
              "German": "de", "Dutch": "nl", "Polish": "pl", "Russian": "ru", "Czech": "cs", "Swedish": "sv",
              "Turkish": "tr", "Chinese": "zh"}


def upload_result(yt, project, result, privacy="private", shorts=True, log=print, progress=None, cancel=None):
    """Upload the main video (+ Shorts) from a render result."""
    lang = LANG_CODES.get(project.get("language") or "English", "en")
    desc_path = result.get("description")
    desc = open(desc_path, encoding="utf-8").read() if desc_path and os.path.isfile(desc_path) else ""
    title = project.get("title", "Video")
    links = [upload(yt, result["video"], title, desc.split("\n", 2)[-1] if desc.startswith(title) else desc,
                    project.get("tags", []), privacy, result.get("thumbnail"), result.get("srt"), lang, log=log,
                    progress=progress, cancel=cancel)]
    if shorts:
        for i, sp in enumerate(result.get("shorts") or [], 1):
            stitle = f"{title[:80]} #Shorts" if i == 1 else f"{title[:70]} (part {i}) #Shorts"
            links.append(upload(yt, sp, stitle, f"Full video: {links[0]}\n\n#Shorts", project.get("tags", []),
                                privacy, None, None, lang, log=log, cancel=cancel))
    return links
