#!/usr/bin/env python3
import argparse
import os
import sys

from dotenv import load_dotenv

from pipeline.download import check_ffmpeg, download_audio
from pipeline.transcribe import transcribe
from pipeline.extract import extract_recommendations
from pipeline.render import format_markdown_table, write_outputs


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
    args = parser.parse_args()

    check_ffmpeg()

    openai_key = os.getenv("OPENAI_API_KEY", "")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")

    if not args.local and not openai_key:
        print("ERROR: OPENAI_API_KEY not set. Add it to .env or use --local.", file=sys.stderr)
        sys.exit(1)
    if not anthropic_key:
        print("ERROR: ANTHROPIC_API_KEY not set. Add it to .env.", file=sys.stderr)
        sys.exit(1)

    meta = download_audio(args.youtube_url)

    transcript = transcribe(
        audio_path=meta["audio_path"],
        video_id=meta["video_id"],
        api_key=openai_key,
        use_local=args.local,
        skip_cache=args.skip_cache,
    )

    try:
        recommendations = extract_recommendations(transcript, anthropic_key)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    if not recommendations:
        print("[warn] No recommendations extracted from transcript.")

    md_path, csv_path = write_outputs(meta, recommendations)
    markdown_output = format_markdown_table(meta, recommendations)

    print("\n" + "=" * 70)
    print(markdown_output)
    print("=" * 70)
    print(f"\nSaved: {md_path}  |  {csv_path}")


if __name__ == "__main__":
    main()
