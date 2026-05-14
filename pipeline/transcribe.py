import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_CACHE_DIR = _PROJECT_ROOT / "cache"


def get_transcript_cache_path(video_id: str) -> Path:
    return _CACHE_DIR / f"{video_id}.transcript.txt"


def load_cached_transcript(video_id: str) -> str | None:
    path = get_transcript_cache_path(video_id)
    if path.exists():
        return path.read_text(encoding="utf-8")
    return None


def save_transcript_cache(video_id: str, text: str) -> None:
    path = get_transcript_cache_path(video_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def transcribe_openai(audio_path: Path, api_key: str) -> str:
    # Uses translations endpoint: Hindi audio → English text directly
    # whisper-1 is OpenAI's model identifier; large-v3 is used server-side
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    print("[transcribe] Sending to OpenAI Whisper API (translate: Hindi → English)...")
    with open(audio_path, "rb") as f:
        response = client.audio.translations.create(
            model="whisper-1",
            file=f,
            response_format="text",
        )
    return response.strip()


def transcribe_local(audio_path: Path) -> str:
    try:
        import whisper
    except ImportError:
        print("ERROR: openai-whisper not installed. Run: pip install openai-whisper torch", file=sys.stderr)
        sys.exit(1)
    print("[transcribe] Loading local Whisper large-v3 model (this takes a moment)...")
    model = whisper.load_model("large-v3")
    print("[transcribe] Running transcription with translate task (Hindi → English)...")
    result = model.transcribe(str(audio_path), task="translate", language="hi")
    return result["text"].strip()


def transcribe(audio_path: Path, video_id: str, api_key: str, use_local: bool = False, skip_cache: bool = False) -> str:
    if not skip_cache:
        cached = load_cached_transcript(video_id)
        if cached is not None:
            print(f"[transcribe] Using cached transcript for {video_id} ({len(cached):,} chars)")
            return cached

    if use_local:
        text = transcribe_local(audio_path)
    else:
        text = transcribe_openai(audio_path, api_key)

    save_transcript_cache(video_id, text)
    print(f"[transcribe] Transcript cached ({len(text):,} chars)")
    return text
