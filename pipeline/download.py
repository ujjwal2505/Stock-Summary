import json
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import yt_dlp

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_CACHE_DIR = _PROJECT_ROOT / "cache"


def check_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        print("ERROR: ffmpeg is not installed or not in PATH.", file=sys.stderr)
        print("  macOS:  brew install ffmpeg", file=sys.stderr)
        print("  Ubuntu: sudo apt install ffmpeg", file=sys.stderr)
        sys.exit(1)


def extract_video_id(url: str) -> str:
    parsed = urlparse(url)
    if parsed.hostname in ("www.youtube.com", "youtube.com"):
        qs = parse_qs(parsed.query)
        if "v" in qs:
            return qs["v"][0]
        # Handle /shorts/VIDEO_ID and /embed/VIDEO_ID share URLs
        path_parts = parsed.path.strip("/").split("/")
        if len(path_parts) >= 2 and path_parts[0] in ("shorts", "embed"):
            return path_parts[1]
    if parsed.hostname == "youtu.be":
        video_id = parsed.path.lstrip("/").split("/")[0]
        if video_id:
            return video_id
    raise ValueError(f"Could not extract video ID from URL: {url}")


def get_audio_cache_path(video_id: str, ext: str) -> Path:
    return _CACHE_DIR / f"{video_id}.{ext}"


def _meta_path(video_id: str) -> Path:
    return _CACHE_DIR / f"{video_id}.meta.json"


def _save_meta(video_id: str, title: str, duration: int) -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _meta_path(video_id).write_text(
        json.dumps({"title": title, "duration": duration}), encoding="utf-8"
    )


def _load_meta(video_id: str) -> dict | None:
    p = _meta_path(video_id)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def download_audio(url: str) -> dict:
    """Download audio as mp3 at 48kbps (~20MB/hr, under OpenAI 25MB limit).
    Returns metadata dict: video_id, title, duration, audio_path, url."""
    video_id = extract_video_id(url)
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = get_audio_cache_path(video_id, "mp3")

    if cached.exists():
        print(f"[download] Using cached audio: {cached}")
        meta = _load_meta(video_id)
        if meta is None:
            # Sidecar missing (pre-sidecar cache) — fetch metadata from network once
            with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
                info = ydl.extract_info(url, download=False)
            meta = {
                "title": info.get("title", "Unknown Title"),
                "duration": info.get("duration", 0),
            }
            _save_meta(video_id, meta["title"], meta["duration"])
        return {
            "video_id": video_id,
            "title": meta["title"],
            "duration": meta["duration"],
            "audio_path": cached,
            "url": url,
        }

    print(f"[download] Downloading audio for {video_id}...")
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(_CACHE_DIR / f"{video_id}.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "48",
        }],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as e:
        print(f"ERROR: yt-dlp failed — {e}", file=sys.stderr)
        print("Possible causes: private video, region lock, or invalid URL.", file=sys.stderr)
        sys.exit(1)

    if not cached.exists():
        print("ERROR: Downloaded audio file not found in cache/", file=sys.stderr)
        sys.exit(1)

    title = info.get("title", "Unknown Title")
    duration = info.get("duration", 0)
    _save_meta(video_id, title, duration)

    return {
        "video_id": video_id,
        "title": title,
        "duration": duration,
        "audio_path": cached,
        "url": url,
    }
