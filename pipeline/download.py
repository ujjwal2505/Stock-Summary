import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import yt_dlp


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
    if parsed.hostname == "youtu.be":
        video_id = parsed.path.lstrip("/").split("/")[0]
        if video_id:
            return video_id
    raise ValueError(f"Could not extract video ID from URL: {url}")


def get_audio_cache_path(video_id: str, ext: str) -> Path:
    return Path("cache") / f"{video_id}.{ext}"


def download_audio(url: str) -> dict:
    """Download audio as mp3 at 48kbps (~20MB/hr, under OpenAI 25MB limit).
    Returns metadata dict: video_id, title, duration, audio_path, url."""
    video_id = extract_video_id(url)
    cached = get_audio_cache_path(video_id, "mp3")

    if cached.exists():
        print(f"[download] Using cached audio: {cached}")
        with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
            info = ydl.extract_info(url, download=False)
        return {
            "video_id": video_id,
            "title": info.get("title", "Unknown Title"),
            "duration": info.get("duration", 0),
            "audio_path": cached,
            "url": url,
        }

    print(f"[download] Downloading audio for {video_id}...")
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(Path("cache") / f"{video_id}.%(ext)s"),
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

    return {
        "video_id": video_id,
        "title": info.get("title", "Unknown Title"),
        "duration": info.get("duration", 0),
        "audio_path": cached,
        "url": url,
    }
