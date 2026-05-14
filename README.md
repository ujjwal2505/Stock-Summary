# zee-summary

Extract structured stock recommendations from Zee Business Hindi panel discussion videos.

## What it does

1. Downloads audio from a YouTube URL using yt-dlp (mp3 at 48kbps, ~20MB/hr)
2. Translates Hindi speech to English using OpenAI Whisper (or local Whisper `large-v3`)
3. Sends the transcript to Claude claude-opus-4-7 to extract every concrete BUY/SELL/HOLD recommendation
4. Outputs a Markdown table + CSV with: stock name, action, target price, stop loss, timeframe, analyst name, rationale, confidence

## Requirements

- Python 3.10+
- ffmpeg (`brew install ffmpeg` on macOS, `sudo apt install ffmpeg` on Ubuntu/Debian)
- OpenAI API key (for Whisper translation, unless using `--local`)
- Anthropic API key (for Claude extraction — always required)

## Install

```bash
pip install -r requirements.txt
```

For local Whisper mode (avoids OpenAI API calls for transcription, requires a GPU for reasonable speed):

```bash
pip install openai-whisper torch
```

## Setup

```bash
cp .env.example .env
# Edit .env and fill in your API keys
```

## Usage

```bash
# Standard: OpenAI Whisper API + Claude
python zee_summary.py "https://www.youtube.com/watch?v=VIDEO_ID"

# Local Whisper large-v3 + Claude (no OpenAI key needed)
python zee_summary.py --local "https://www.youtube.com/watch?v=VIDEO_ID"

# Force re-transcription (ignore cached transcript)
python zee_summary.py --skip-cache "https://www.youtube.com/watch?v=VIDEO_ID"
```

## Example Output

```
======================================================================
# Stock Recommendations — Zee Business Panel | Market Special

- **URL:** https://www.youtube.com/watch?v=EXAMPLE_ID
- **Duration:** 42m 17s
- **Total Recommendations:** 15
- **Breakdown:** 10 BUY, 3 SELL, 1 HOLD, 1 BOOK PROFIT

| Stock | Action | Target (INR) | Stop Loss (INR) | Timeframe | Analyst | Rationale | Confidence |
|---|---|---|---|---|---|---|---|
| HDFC Bank | BUY | 1850 | 1750 | short-term | Anil Kumar | Strong credit growth, Q4 results beat estimates. | HIGH |
| Reliance | BUY | 3200 | 3050 | positional | Anil Kumar | Jio subscriber growth driving ARPU expansion. | HIGH |
| TCS | SELL | 3800 | 3950 | intraday | Priya Sharma | Overbought RSI, near resistance zone. | MEDIUM |
======================================================================

Saved: output/EXAMPLE_ID.md  |  output/EXAMPLE_ID.csv
```

## Caching

- Audio is cached in `cache/<video_id>.mp3` — re-running the same URL skips download
- Transcripts are cached in `cache/<video_id>.transcript.txt` — re-running skips transcription (the expensive step)
- Use `--skip-cache` to force a fresh transcription

## Notes

- **File size limit:** OpenAI Whisper API has a 25MB file size limit. Audio is downloaded at 48kbps mp3 (~20MB/hr) which comfortably fits episodes up to ~70 minutes. For longer videos, use `--local` mode.
- **Chunking:** Transcripts longer than 150,000 characters are split in half and processed in two Claude calls; duplicate recommendations are merged by `stock_name + analyst_name`.
- **Hindi number conventions:** Claude is instructed to convert Indian conventions (e.g. "450 ka target, SL 420") to plain INR numbers.
