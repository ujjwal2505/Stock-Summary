import pytest
import json
from pipeline.extract import chunk_transcript, dedup_recommendations, parse_claude_response, EXTRACTION_PROMPT

MAX_CHARS = 150_000


def test_chunk_transcript_short():
    text = "hello world"
    chunks = chunk_transcript(text, MAX_CHARS)
    assert chunks == ["hello world"]


def test_chunk_transcript_long():
    text = "x" * 200_000
    chunks = chunk_transcript(text, MAX_CHARS)
    assert len(chunks) == 2
    assert len(chunks[0]) <= MAX_CHARS
    assert len(chunks[1]) <= MAX_CHARS
    assert "".join(chunks) == text


def test_chunk_transcript_very_long():
    # 400k chars: bisecting once gives 200k halves, each still over limit — recursive split required
    text = "x" * 400_000
    chunks = chunk_transcript(text, MAX_CHARS)
    assert all(len(c) <= MAX_CHARS for c in chunks)
    assert "".join(chunks) == text


def test_dedup_recommendations_no_overlap():
    a = [{"stock_name": "RELIANCE", "analyst_name": "Anil"}]
    b = [{"stock_name": "TCS", "analyst_name": "Suresh"}]
    result = dedup_recommendations(a, b)
    assert len(result) == 2


def test_dedup_recommendations_with_overlap():
    a = [{"stock_name": "RELIANCE", "analyst_name": "Anil", "action": "BUY"}]
    b = [
        {"stock_name": "RELIANCE", "analyst_name": "Anil", "action": "BUY"},
        {"stock_name": "TCS", "analyst_name": "Suresh"},
    ]
    result = dedup_recommendations(a, b)
    assert len(result) == 2


def test_dedup_recommendations_case_insensitive():
    a = [{"stock_name": "reliance", "analyst_name": "anil"}]
    b = [{"stock_name": "RELIANCE", "analyst_name": "ANIL"}]
    result = dedup_recommendations(a, b)
    assert len(result) == 1


def test_dedup_recommendations_with_none_values():
    # Claude may return null for stock_name/analyst_name — must not crash
    a = [{"stock_name": None, "analyst_name": None, "action": "BUY"}]
    b = [{"stock_name": "TCS", "analyst_name": "Suresh"}]
    result = dedup_recommendations(a, b)
    assert len(result) == 2


def test_parse_claude_response_valid():
    data = [{"stock_name": "RELIANCE", "action": "BUY"}]
    raw = json.dumps(data)
    result = parse_claude_response(raw)
    assert result == data


def test_parse_claude_response_with_markdown_fence():
    data = [{"stock_name": "RELIANCE", "action": "BUY"}]
    raw = f"```json\n{json.dumps(data)}\n```"
    result = parse_claude_response(raw)
    assert result == data


def test_parse_claude_response_with_preamble():
    # Claude sometimes prepends text before the JSON fence — must still parse correctly
    data = [{"stock_name": "RELIANCE", "action": "BUY"}]
    raw = f"Sure, here are the recommendations:\n\n```json\n{json.dumps(data)}\n```"
    result = parse_claude_response(raw)
    assert result == data


def test_parse_claude_response_bare_json_with_preamble():
    # Preamble with no fence — bracket-search fallback
    data = [{"stock_name": "TCS", "action": "SELL"}]
    raw = f"Here is the JSON:\n{json.dumps(data)}"
    result = parse_claude_response(raw)
    assert result == data


def test_parse_claude_response_invalid():
    with pytest.raises(ValueError, match="Failed to parse"):
        parse_claude_response("this is not json {{{{")


# --- EXTRACTION_PROMPT language handling ---

def test_prompt_does_not_assume_english_only():
    """Prompt must not assume transcript is already translated — turbo model outputs Hindi."""
    assert "translated to English" not in EXTRACTION_PROMPT


def test_prompt_handles_hindi_transcript():
    """Prompt must explicitly tell Claude the transcript may be in Hindi or English."""
    prompt_lower = EXTRACTION_PROMPT.lower()
    assert "hindi" in prompt_lower


def test_prompt_includes_hindi_buy_sell_terms():
    """Prompt must map common Hindi trading terms so Claude doesn't miss them."""
    # खरीद = buy, बेच = sell — if these are absent the prompt relies on Claude guessing
    assert "खरीद" in EXTRACTION_PROMPT or "buy" in EXTRACTION_PROMPT.lower()
    assert "बेच" in EXTRACTION_PROMPT or "sell" in EXTRACTION_PROMPT.lower()
