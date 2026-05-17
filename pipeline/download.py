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


def _cookies_opt(cookies_from_browser: str | None) -> dict:
    return {"cookiesfrombrowser": (cookies_from_browser,)} if cookies_from_browser else {}


def _download_live_segment(
    url: str,
    video_id: str,
    start_before: float,
    end_before: float | None,
    cookies_from_browser: str | None = None,
) -> dict:
    """Download a time-bounded slice of an ongoing live stream using relative-to-now offsets."""
    try:
        with yt_dlp.YoutubeDL({"quiet": True, **_cookies_opt(cookies_from_browser)}) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        print(f"ERROR: yt-dlp failed — {e}", file=sys.stderr)
        print("Possible causes: private video, region lock, cookie auth required, or invalid URL.", file=sys.stderr)
        sys.exit(1)

    if not (info.get("is_live") or info.get("live_status") == "is_live"):
        print(
            "ERROR: --start-before/--end-before are only valid for live streams. "
            "Use --start-time/--end-time for regular videos.",
            file=sys.stderr,
        )
        sys.exit(1)

    stream_elapsed = time.time() - info["release_timestamp"]

    if start_before > stream_elapsed:
        print(
            f"ERROR: --start-before ({start_before:.0f}s) exceeds stream duration "
            f"({stream_elapsed:.0f}s). Stream has only been running for {_fmt_elapsed(stream_elapsed)}.",
            file=sys.stderr,
        )
        sys.exit(1)

    if end_before is not None and start_before <= end_before:
        print(
            f"ERROR: --start-before ({start_before:.0f}s) must be greater than "
            f"--end-before ({end_before:.0f}s). Start must be further back in time than end.",
            file=sys.stderr,
        )
        sys.exit(1)

    abs_start = stream_elapsed - start_before
    abs_end = stream_elapsed - (end_before or 0.0)
    seg_duration = abs_end - abs_start
    title = info.get("title", "Unknown Title")

    seg_path = _CACHE_DIR / f"{video_id}_t{int(abs_start)}s-{int(abs_end)}s.mp3"
    segment_id = seg_path.stem

    if seg_path.exists():
        print(f"[download] Using cached live segment: {seg_path.name}")
        return {"video_id": segment_id, "title": title, "duration": seg_duration, "audio_path": seg_path, "url": url}

    print(f"[download] Downloading live segment ({int(abs_start)}s–{int(abs_end)}s from stream start)...")
    ydl_opts = {
        # Prefer HLS (m3u8) streams for live — they don't require n-challenge solving.
        "format": "bestaudio[protocol=m3u8_native]/bestaudio[protocol=m3u8]/bestaudio/best",
        "concurrent_fragment_downloads": 4,
        "outtmpl": str(_CACHE_DIR / f"{video_id}_t{int(abs_start)}s-{int(abs_end)}s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "download_ranges": yt_dlp.utils.download_range_func(None, [(abs_start, abs_end)]),
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "48",
        }],
        **_cookies_opt(cookies_from_browser),
    }

    t0 = time.perf_counter()
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as e:
        print(f"ERROR: yt-dlp failed — {e}", file=sys.stderr)
        print("Possible causes: private video, region lock, or invalid URL.", file=sys.stderr)
        sys.exit(1)
    elapsed = time.perf_counter() - t0

    size_str = ""
    if seg_path.exists():
        size_mb = seg_path.stat().st_size / (1024 * 1024)
        size_str = f" ({size_mb:.1f} MB)"
    print(f"[download] Live segment downloaded in {_fmt_elapsed(elapsed)}{size_str}")

    return {"video_id": segment_id, "title": title, "duration": seg_duration, "audio_path": seg_path, "url": url}


def download_audio(
    url: str,
    start_time: float | None = None,
    end_time: float | None = None,
    start_before: float | None = None,
    end_before: float | None = None,
    cookies_from_browser: str | None = None,
) -> dict:
    """Download audio as mp3 at 48kbps (~20MB/hr, under OpenAI 25MB limit).
    Returns metadata dict: video_id, title, duration, audio_path, url.
    For VODs: use start_time/end_time (absolute offsets from video start).
    For live streams: use start_before/end_before (seconds before now)."""
    video_id = extract_video_id(url)
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if start_before is not None:
        return _download_live_segment(url, video_id, start_before, end_before, cookies_from_browser)

    cached = get_audio_cache_path(video_id, "mp3")

    if cached.exists():
        print(f"[download] Using cached audio: {cached}")
        meta = _load_meta(video_id)
        if meta is None:
            # Sidecar missing (pre-sidecar cache) — fetch metadata from network once
            with yt_dlp.YoutubeDL({"quiet": True, **_cookies_opt(cookies_from_browser)}) as ydl:
                info = ydl.extract_info(url, download=False)
            meta = {
                "title": info.get("title", "Unknown Title"),
                "duration": info.get("duration", 0),
            }
            _save_meta(video_id, meta["title"], meta["duration"])
    else:
        # Pre-check: detect live streams before starting a potentially infinite download
        try:
            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, **_cookies_opt(cookies_from_browser)}) as ydl:
                pre_info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as e:
            print(f"ERROR: yt-dlp failed — {e}", file=sys.stderr)
            print("Possible causes: private video, region lock, cookie auth required, or invalid URL.", file=sys.stderr)
            sys.exit(1)

        if pre_info.get("is_live") or pre_info.get("live_status") == "is_live":
            print(
                "ERROR: Live stream detected. Use --start-before to specify how far back to start.",
                file=sys.stderr,
            )
            print("  Example: --start-before 6:00:00 --end-before 4:00:00", file=sys.stderr)
            sys.exit(1)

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
            **_cookies_opt(cookies_from_browser),
        }

        try:
            t0 = time.perf_counter()
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.extract_info(url, download=True)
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

        title = pre_info.get("title", "Unknown Title")
        duration = pre_info.get("duration", 0)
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
