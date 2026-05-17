#!/usr/bin/env python3
import argparse
import os
import sys
import time

from dotenv import load_dotenv

from pipeline.download import check_ffmpeg, download_audio, parse_time
from pipeline.transcribe import transcribe
from pipeline.extract import extract_recommendations
from pipeline.render import write_outputs


def _fmt_elapsed(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    m = int(seconds // 60)
    s = seconds % 60
    return f"{m}m {s:.1f}s"


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Extract stock recommendations from a Zee Business YouTube video."
    )
    parser.add_argument("youtube_url", help="YouTube URL of the Zee Business episode")
    parser.add_argument(
        "--local",
        action="store_true",
        help="Use local Whisper large-v3 instead of OpenAI API (requires openai-whisper + torch)",
    )
    parser.add_argument(
        "--skip-cache",
        action="store_true",
        help="Force re-transcription even if a cached transcript exists",
    )
    parser.add_argument(
        "--start-time",
        metavar="TIME",
        help="Start of the segment to transcribe (e.g. 5:00 or 300). Skips audio before this point.",
    )
    parser.add_argument(
        "--end-time",
        metavar="TIME",
        help="End of the segment to transcribe (e.g. 45:00 or 2700). Discards audio after this point.",
    )
    parser.add_argument(
        "--start-before",
        metavar="TIME",
        help="Live streams only: how far before now to start (e.g. 6:00:00 = 6 hours ago).",
    )
    parser.add_argument(
        "--end-before",
        metavar="TIME",
        help="Live streams only: how far before now to end (e.g. 4:00:00 = 4 hours ago). Defaults to now.",
    )
    parser.add_argument(
        "--cookies-from-browser",
        metavar="BROWSER",
        help="Browser to pull cookies from for YouTube auth (e.g. chrome, firefox, safari).",
    )
    args = parser.parse_args()

    start_time = parse_time(args.start_time) if args.start_time else None
    end_time = parse_time(args.end_time) if args.end_time else None
    start_before = parse_time(args.start_before) if args.start_before else None
    end_before = parse_time(args.end_before) if args.end_before else None

    if start_time is not None and end_time is not None and end_time <= start_time:
        print(
            f"ERROR: --end-time ({args.end_time}) must be greater than --start-time ({args.start_time}).",
            file=sys.stderr,
        )
        sys.exit(1)

    if (start_time is not None or end_time is not None) and (start_before is not None or end_before is not None):
        print("ERROR: --start-time/--end-time and --start-before/--end-before cannot be used together.", file=sys.stderr)
        sys.exit(1)

    check_ffmpeg()

    openai_key = os.getenv("OPENAI_API_KEY", "")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")

    if not args.local and not openai_key:
        print("ERROR: OPENAI_API_KEY not set. Add it to .env or use --local.", file=sys.stderr)
        sys.exit(1)
    if not anthropic_key:
        print("ERROR: ANTHROPIC_API_KEY not set. Add it to .env.", file=sys.stderr)
        sys.exit(1)

    t_pipeline = time.perf_counter()

    t_stage = time.perf_counter()
    meta = download_audio(args.youtube_url, start_time=start_time, end_time=end_time,
                          start_before=start_before, end_before=end_before,
                          cookies_from_browser=args.cookies_from_browser)
    print(f"[timing] download stage: {_fmt_elapsed(time.perf_counter() - t_stage)}")

    t_stage = time.perf_counter()
    transcript = transcribe(
        audio_path=meta["audio_path"],
        video_id=meta["video_id"],
        api_key=openai_key,
        use_local=args.local,
        skip_cache=args.skip_cache,
    )
    print(f"[timing] transcribe stage: {_fmt_elapsed(time.perf_counter() - t_stage)}")

    t_stage = time.perf_counter()
    try:
        recommendations = extract_recommendations(transcript, anthropic_key)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    print(f"[timing] extract stage: {_fmt_elapsed(time.perf_counter() - t_stage)}")

    if not recommendations:
        print("[warn] No recommendations extracted from transcript.")

    md_path, csv_path, markdown_output = write_outputs(meta, recommendations)

    print("\n" + "=" * 70)
    print(markdown_output)
    print("=" * 70)
    print(f"\nSaved: {md_path}  |  {csv_path}")
    print(f"[timing] total pipeline: {_fmt_elapsed(time.perf_counter() - t_pipeline)}")


if __name__ == "__main__":
    main()
