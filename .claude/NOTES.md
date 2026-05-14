# Development Notes — zee-summary

## Review 1: Full Implementation (Tasks 1–7)
**Commit range:** `f5c0531` → `2a34c10`  
**Test count at time of review:** 26 passing

### Issues Found & Fixed

| # | Severity | Issue | Fix |
|---|---|---|---|
| 1 | Critical | `parse_claude_response` crashes when Claude prepends preamble before JSON fence | Replaced regex strip with fence-match + bracket-search fallback |
| 2 | Critical | `dedup_recommendations` AttributeError when `stock_name`/`analyst_name` is `None` (Claude returns null) | `(rec.get("field") or "")` guard |
| 3 | Critical | Shorts/embed URLs (`/shorts/VIDEO_ID`, `/embed/VIDEO_ID`) raise `ValueError` | Added path-part matching in `extract_video_id` |
| 4 | Important | `chunk_transcript` single bisect — chunks can exceed `max_len` on transcripts > 300k chars | Made recursive |
| 5 | Important | Cache hit in `download_audio` still makes live network call for metadata | Added JSON sidecar (`<video_id>.meta.json`) |
| 6 | Important | `save_transcript_cache` raises `FileNotFoundError` if `cache/` doesn't exist | Added `mkdir(parents=True, exist_ok=True)` |
| 7 | Important | All paths relative (`Path("cache")`) — break if CLI invoked from different directory | Anchored to `Path(__file__).resolve().parent.parent` |
| 8 | Important | `format_duration(-1)` produces nonsense (yt-dlp sometimes returns -1 as sentinel) | `max(0, seconds)` clamp |
| 9 | Important | No tests for bugs 1–3 | Added 9 new tests |
| 10 | Minor | `write_outputs` double-rendered markdown | Returns `(md_path, csv_path, md_content)` 3-tuple |
| 11 | Minor | `CLAUDE_MODEL` string hardcoded twice | Extracted to module constant |
| 12 | Minor | `str(response)` redundant in `transcribe_openai` (SDK already returns `str`) | Removed |

**After fixes:** 35 passing tests.

---

## Review 2: `--start-time` / `--end-time` Feature
**Commit range:** `ddcd208` → `84f9c58`  
**Test count at time of review:** 43 passing  
**Test count after fixes:** 55 passing

### Issues Found

#### Critical
| # | Issue | Location | Status |
|---|---|---|---|
| 1 | `parse_time("-5")` returns `-5.0` silently — produces broken cache filenames (`_t-5s-end.mp3`) and ffmpeg silently starts from 0 instead, creating a poisoned cache entry that is never invalidated | `pipeline/download.py` `parse_time`, `zee_summary.py` | **Fixed** |

#### Important
| # | Issue | Location | Status |
|---|---|---|---|
| 2 | `--start-time 0` triggers an unnecessary ffmpeg full-file copy (different cache key from the full mp3) | `download_audio` in `download.py` | **Fixed** |
| 3 | `seg_duration` computed from CLI args, not clamped to actual video length — header shows wrong duration when `--end-time` exceeds video length | `download_audio` line ~166 | **Fixed** |
| 4 | `_trim_audio` has zero unit tests — core ffmpeg command construction never exercised; only mocked away in integration test | `tests/test_download.py` | **Fixed** |
| 5 | `parse_time` missing test cases: `"0"`, `"-5"`, `"  "`, `"45:30.5"` | `tests/test_download.py` | **Fixed** |

#### Minor
| # | Issue | Status |
|---|---|---|
| 6 | Fractional seconds (`45:30.5`) truncated to int in cache key (`_t2730s`) but float used internally — two different inputs could hit same cache file | Low priority |
| 7 | ffmpeg full stderr printed on error — noisy for non-technical users | Low priority |
| 8 | Full-download-then-trim design: could use yt-dlp `download_ranges` for partial fetches on very long videos | Design trade-off, acceptable for now |

---

## Edge Cases Documented

### `extract_video_id`
- Standard `?v=` ✅
- `youtu.be/` short link ✅
- `?v=` with `&list=` playlist param ✅
- `/shorts/VIDEO_ID` ✅
- `/embed/VIDEO_ID` ✅
- Non-YouTube URL → `ValueError` ✅

### `parse_claude_response`
- Plain JSON array ✅
- ` ```json ... ``` ` fence with no preamble ✅
- Preamble text before ` ```json ``` ` fence ✅
- Preamble text with bare JSON (no fence) ✅
- Completely invalid input → `ValueError` ✅

### `dedup_recommendations`
- No overlap ✅
- Full overlap ✅
- Case-insensitive keys ✅
- `None` values in `stock_name`/`analyst_name` ✅

### `chunk_transcript`
- Short (< max_len) → single chunk ✅
- 200k chars (2× max) → 2 chunks ✅
- 400k chars (needs recursive split) → 3–4 chunks, all ≤ max_len ✅

### `format_duration`
- Normal value ✅
- Zero ✅
- Negative (yt-dlp sentinel -1) → clamped to 0 ✅

### `parse_time`
- Plain seconds (`"300"`, `"2700"`) ✅
- `MM:SS` (`"45:00"`, `"1:30"`) ✅
- `HH:MM:SS` (`"1:15:00"`, `"2:00:00"`) ✅
- Invalid string → `ValueError` ✅
- Too many colons → `ValueError` ✅
- Negative values → `ValueError` ✅ (e.g. `"-5"`, `"-1:00"`, `"-0:30:00"`)
- `"0"`, `"0:00"`, `"0:00:00"` → 0.0 ✅
- Whitespace only / empty string → `ValueError` ✅
- Fractional seconds (`"45:30.5"`, `"2700.5"`) → float passthrough ✅
- Cache key still truncates to int (Minor #6, documented trade-off)

### `get_trimmed_audio_cache_path`
- Both start and end → `_t{start}s-{end}s.mp3` ✅
- End only → `_t0s-{end}s.mp3` ✅
- Start only → `_t{start}s-end.mp3` ✅
- `start_time=0.0` produces same key as `start_time=None` for end-only case ✅

---

## Architecture Decisions

| Decision | Rationale |
|---|---|
| Audio format: mp3 at 48kbps | Speech-adequate quality; ~20MB/hr keeps files under OpenAI Whisper's 25MB limit |
| Whisper `translations` endpoint | Hindi → English in a single API call; no separate translation step |
| Claude model: `claude-opus-4-7` | Most capable for structured extraction from noisy translated transcripts |
| Chunking: recursive bisect at 150k chars | Keeps each Claude call within context; simple and predictable |
| Full-download-then-trim | Simpler than yt-dlp `download_ranges`; full audio cached for re-use with different time ranges |
| Segment ID encoded in `video_id` | Propagates automatically through transcript cache, output filenames, header — zero extra plumbing |
| Metadata JSON sidecar | Avoids live network call on cache hit; survives offline re-runs |
