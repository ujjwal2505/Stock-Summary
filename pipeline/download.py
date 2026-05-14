import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import yt_dlp

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_CACHE_DIR = _PROJECT_ROOT / "cache"


def _fmt_elapsed(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    m = int(seconds // 60)
    s = seconds % 60
    return f"{m}m {s:.1f}s"


def check_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        print("ERROR: ffmpeg is not installed or not in PATH.", file=sys.stderr)
        print("  macOS:  brew install ffmpeg", file=sys.stderr)
        print("  Ubuntu: sudo apt install ffmpeg", file=sys.stderr)
        sys.exit(1)


def parse_time(t: str) -> float:
    """Convert time string to seconds. Accepts HH:MM:SS, MM:SS, or plain seconds.
    Negative values are rejected — time positions in a video are non-negative."""
    t = t.strip()
    if ":" in t:
        parts = t.split(":")
        if len(parts) == 2:
            value = int(parts[0]) * 60 + float(parts[1])
        elif len(parts) == 3:
            value = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        else:
            raise ValueError(f"Invalid time format: {t!r}")
    else:
        try:
            value = float(t)
        except ValueError:
            raise ValueError(f"Invalid time format: {t!r}")
    if value < 0 or t.startswith("-"):
        raise ValueError(f"Time must be non-negative, got negative value: {t!r}")
    return value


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


def get_trimmed_audio_cache_path(video_id: str, start_time: float | None, end_time: float | None) -> Path:
    start = int(start_time or 0)
    end = f"{int(end_time)}s" if end_time is not None else "end"
    return _CACHE_DIR / f"{video_id}_t{start}s-{end}.mp3"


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


def _trim_audio(source: Path, video_id: str, start_time: float | None, end_time: float | None) -> Path:
    trimmed = get_trimmed_audio_cache_path(video_id, start_time, end_time)
    if trimmed.exists():
        print(f"[download] Using cached trimmed audio: {trimmed.name}")
        return trimmed

    start_sec = start_time or 0.0
    end_label = f"{int(end_time)}s" if end_time is not None else "end"
    print(f"[download] Trimming audio to {int(start_sec)}s–{end_label}...")

    cmd = ["ffmpeg", "-y"]
    if start_sec > 0:
        cmd += ["-ss", str(start_sec)]
    cmd += ["-i", str(source)]
    if end_time is not None:
        cmd += ["-t", str(end_time - start_sec)]
    cmd += ["-acodec", "copy", str(trimmed)]

    t0 = time.perf_counter()
    result = subprocess.run(cmd, capture_output=True)
    elapsed = time.perf_counter() - t0
    if result.returncode != 0:
        print(f"ERROR: ffmpeg trim failed:\n{result.stderr.decode()}", file=sys.stderr)
        sys.exit(1)
    size_str = ""
    if trimmed.exists():
        size_mb = trimmed.stat().st_size / (1024 * 1024)
        size_str = f" ({size_mb:.1f} MB)"
    print(f"[download] ffmpeg trim done in {_fmt_elapsed(elapsed)}{size_str}")
    return trimmed


def download_audio(url: str, start_time: float | None = None, end_time: float | None = None) -> dict:
    """Download audio as mp3 at 48kbps (~20MB/hr, under OpenAI 25MB limit).
    Returns metadata dict: video_id, title, duration, audio_path, url.
    If start_time/end_time are given, trims the audio and encodes the range in video_id."""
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
    else:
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
            t0 = time.perf_counter()
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
            dl_elapsed = time.perf_counter() - t0
        except yt_dlp.utils.DownloadError as e:
            print(f"ERROR: yt-dlp failed — {e}", file=sys.stderr)
            print("Possible causes: private video, region lock, or invalid URL.", file=sys.stderr)
            sys.exit(1)

        if not cached.exists():
            print("ERROR: Downloaded audio file not found in cache/", file=sys.stderr)
            sys.exit(1)

        size_mb = cached.stat().st_size / (1024 * 1024)
        print(f"[download] yt-dlp finished in {_fmt_elapsed(dl_elapsed)} ({size_mb:.1f} MB)")

        title = info.get("title", "Unknown Title")
        duration = info.get("duration", 0)
        _save_meta(video_id, title, duration)
        meta = {"title": title, "duration": duration}

    full_duration = meta["duration"]
    title = meta["title"]

    # Normalize a zero-start no-op: --start-time 0 with no --end-time is the full video.
    # Without this, ffmpeg would copy the full file under a different name for nothing.
    if start_time == 0.0 and end_time is None:
        start_time = None

    if start_time is not None or end_time is not None:
        audio_path = _trim_audio(cached, video_id, start_time, end_time)
        segment_id = audio_path.stem  # e.g. "abc123_t0s-2700s"
        seg_start = start_time or 0.0
        # Clamp end_time to actual video length so duration reported in the header
        # reflects the real trimmed audio, not the (possibly inflated) CLI argument.
        effective_end = min(end_time, full_duration) if end_time is not None else full_duration
        seg_duration = max(0.0, effective_end - seg_start)
    else:
        audio_path = cached
        segment_id = video_id
        seg_duration = full_duration

    return {
        "video_id": segment_id,
        "title": title,
        "duration": seg_duration,
        "audio_path": audio_path,
        "url": url,
    }
