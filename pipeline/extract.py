import json
import re
import sys
import time

CLAUDE_MODEL = "claude-opus-4-7"


def _fmt_elapsed(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    m = int(seconds // 60)
    s = seconds % 60
    return f"{m}m {s:.1f}s"

EXTRACTION_PROMPT = """You are analyzing a transcript from a Hindi Indian stock market TV show (Zee Business). Panel members (analysts) recommend specific stocks with target prices and stop losses.

The transcript may be in Hindi (Devanagari script), English, or a mix of both — this depends on how it was transcribed. Understand and extract from whichever language is present.

Common Hindi trading terms to recognise:
- खरीद / खरीदारी / बाई करें = BUY
- बेच / बेचना / सेल = SELL
- होल्ड / होल्ड करें = HOLD
- टारगेट / टागेट = target price
- स्टॉप लॉस / स्टॉपलॉस / SL = stop loss
- इंट्राडे = intraday  |  शॉर्ट टर्म = short-term  |  पोजिशनल = positional

Extract EVERY concrete stock recommendation into a structured list. For each recommendation, capture:

- **stock_name**: The stock or company name (use the NSE/BSE ticker if mentioned, otherwise the company name)
- **action**: One of: BUY, SELL, HOLD, SHORT, BOOK PROFIT, AVOID
- **target_price**: The target price in INR (number only, or null if not given)
- **stop_loss**: The stop loss price in INR (number only, or null if not given)
- **timeframe**: e.g. "intraday", "short-term", "1-2 weeks", "positional", "long-term", or null
- **analyst_name**: Name of the panel member giving the recommendation, or "Unknown" if unclear
- **rationale**: 1-2 sentence summary in English of WHY they recommend it (technical setup, news, results, etc.)
- **confidence**: HIGH if all key fields (action + target OR stop loss) are clearly stated; MEDIUM if action is clear but levels are vague; LOW if it's more of a general view than a concrete call

CRITICAL RULES:
1. Do NOT include stocks merely mentioned in market commentary without a clear recommendation.
2. Do NOT include disclosures ("I hold this stock" / "my family owns this") as recommendations — only include if the analyst makes an active call on it during the show.
3. If a viewer asks about a stock and the analyst responds with a view, INCLUDE it.
4. If the same stock is recommended by multiple analysts, create a separate entry for each.
5. Translate Indian number conventions correctly: "450 ka target" = target 450; "SL 420" = stop loss 420.
6. If transcription is garbled but you can confidently infer the stock name from context (e.g. "Reliance" misheard as "Riliance"), correct it. If you cannot confidently infer it, skip the recommendation rather than guess.
7. Always write the rationale field in English regardless of the transcript language.

Return your answer as a JSON array of objects with the exact field names above. Return ONLY the JSON, no preamble or explanation.

Transcript:

<<<TRANSCRIPT>>>"""

MAX_TRANSCRIPT_CHARS = 150_000


def chunk_transcript(text: str, max_len: int = MAX_TRANSCRIPT_CHARS) -> list[str]:
    if len(text) <= max_len:
        return [text]
    # Recursive bisection ensures every chunk stays within max_len regardless of input size
    mid = len(text) // 2
    return chunk_transcript(text[:mid], max_len) + chunk_transcript(text[mid:], max_len)


def dedup_recommendations(list1: list[dict], list2: list[dict]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    result: list[dict] = []
    for rec in list1 + list2:
        key = (
            (rec.get("stock_name") or "").lower().strip(),
            (rec.get("analyst_name") or "").lower().strip(),
        )
        if key not in seen:
            seen.add(key)
            result.append(rec)
    return result


def parse_claude_response(raw: str) -> list[dict]:
    # Try to extract JSON array from inside a code fence first (handles ```json ... ``` with preamble)
    fence_match = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", raw, flags=re.DOTALL)
    if fence_match:
        json_str = fence_match.group(1)
    else:
        # Fall back: find the first [...] block anywhere in the response
        bracket_match = re.search(r"\[.*\]", raw, flags=re.DOTALL)
        json_str = bracket_match.group(0) if bracket_match else raw.strip()
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        raise ValueError(f"Failed to parse Claude response as JSON: {e}\n\nRaw response:\n{raw}")


def call_claude(transcript_chunk: str, api_key: str) -> list[dict]:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    prompt = EXTRACTION_PROMPT.replace("<<<TRANSCRIPT>>>", transcript_chunk)
    print(f"[extract] Sending {len(transcript_chunk):,} chars to Claude {CLAUDE_MODEL}...")
    t0 = time.perf_counter()
    message = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=8192,
        messages=[{"role": "user", "content": prompt}],
    )
    elapsed = time.perf_counter() - t0
    usage = getattr(message, "usage", None)
    if usage is not None:
        print(
            f"[extract] Claude responded in {_fmt_elapsed(elapsed)} "
            f"(in={usage.input_tokens} tok, out={usage.output_tokens} tok)"
        )
    else:
        print(f"[extract] Claude responded in {_fmt_elapsed(elapsed)}")
    return parse_claude_response(message.content[0].text)


def extract_recommendations(transcript: str, api_key: str) -> list[dict]:
    t_total = time.perf_counter()
    chunks = chunk_transcript(transcript)
    if len(chunks) == 1:
        result = call_claude(chunks[0], api_key)
        print(f"[extract] Total extract stage: {_fmt_elapsed(time.perf_counter() - t_total)}")
        return result
    print(f"[extract] Transcript is large ({len(transcript):,} chars), splitting into {len(chunks)} chunks...")
    results: list[dict] = []
    for i, chunk in enumerate(chunks, 1):
        print(f"[extract] Processing chunk {i}/{len(chunks)}...")
        chunk_recs = call_claude(chunk, api_key)
        results = dedup_recommendations(results, chunk_recs)
    print(f"[extract] Total recommendations after dedup: {len(results)}")
    print(f"[extract] Total extract stage: {_fmt_elapsed(time.perf_counter() - t_total)}")
    return results
