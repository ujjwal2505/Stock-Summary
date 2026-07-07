import sys
import time
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_CACHE_DIR = _PROJECT_ROOT / "cache"

# Apple Silicon: MLX runs Whisper on Neural Engine + GPU — 30–60× faster than
# openai-whisper's CPU fallback. Turbo is the distilled large-v3 variant
# (~8× faster, ~2-3% WER increase, perfectly acceptable for downstream Claude extraction).
MLX_WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"

def _fmt_elapsed(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    m = int(seconds // 60)
    s = seconds % 60
    return f"{m}m {s:.1f}s"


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
    size_mb = audio_path.stat().st_size / (1024 * 1024)
    print(f"[transcribe] Sending {size_mb:.1f} MB to OpenAI Whisper API (translate: Hindi → English)...")
    t0 = time.perf_counter()
    with open(audio_path, "rb") as f:
        response = client.audio.translations.create(
            model="whisper-1",
            file=f,
            response_format="text",
        )
    elapsed = time.perf_counter() - t0
    text = response.strip()
    print(f"[transcribe] Whisper API responded in {_fmt_elapsed(elapsed)} ({len(text):,} chars)")
    return text


def transcribe_local(audio_path: Path) -> str:
    try:
        import mlx_whisper
    except ImportError:
        print("ERROR: mlx-whisper not installed. Run: pip install mlx-whisper", file=sys.stderr)
        print("       (Requires Apple Silicon Mac and macOS 13.5+)", file=sys.stderr)
        sys.exit(1)
    size_mb = audio_path.stat().st_size / (1024 * 1024)
    model_name = MLX_WHISPER_MODEL.split("/")[-1]
    model_cached = (Path.home() / ".cache" / "huggingface" / "hub" / f"models--mlx-community--{model_name}").exists()
    print(
        f"[transcribe] Running mlx-whisper {model_name} on {size_mb:.1f} MB "
        f"(translate: Hindi → English)..."
    )
    if not model_cached:
        print("[transcribe] First run: downloading ~1.5 GB to ~/.cache/huggingface/ ...")
    t0 = time.perf_counter()
    result = mlx_whisper.transcribe(
        str(audio_path),
        path_or_hf_repo=MLX_WHISPER_MODEL,
        task="translate",
        language="hi")
    elapsed = time.perf_counter() - t0
    text = result["text"].strip()
    print(f"[transcribe] Local transcription done in {_fmt_elapsed(elapsed)} ({len(text):,} chars)")
    return text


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
