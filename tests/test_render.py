import csv
import io
import pytest
from pipeline.render import build_header, format_duration, format_markdown_table, format_csv, sort_recommendations

SAMPLE_RECS = [
    {
        "stock_name": "TCS",
        "action": "BUY",
        "target_price": 4000,
        "stop_loss": 3800,
        "timeframe": "short-term",
        "analyst_name": "Anil Kumar",
        "rationale": "Strong quarterly results.",
        "confidence": "HIGH",
    },
    {
        "stock_name": "RELIANCE",
        "action": "SELL",
        "target_price": 2800,
        "stop_loss": None,
        "timeframe": None,
        "analyst_name": "Anil Kumar",
        "rationale": "Overbought on technicals.",
        "confidence": "MEDIUM",
    },
    {
        "stock_name": "HDFC",
        "action": "BUY",
        "target_price": 1800,
        "stop_loss": 1700,
        "timeframe": "positional",
        "analyst_name": "Priya Sharma",
        "rationale": "Banking sector tailwind.",
        "confidence": "HIGH",
    },
]

SAMPLE_META = {
    "title": "Zee Business Panel 2024",
    "url": "https://www.youtube.com/watch?v=testid",
    "duration": 3661,
    "video_id": "testid",
}


def test_sort_recommendations():
    sorted_recs = sort_recommendations(SAMPLE_RECS)
    names = [r["analyst_name"] for r in sorted_recs]
    assert names[0] == names[1] == "Anil Kumar"
    assert names[2] == "Priya Sharma"
    # Within Anil Kumar: RELIANCE before TCS (alphabetical)
    assert sorted_recs[0]["stock_name"] == "RELIANCE"
    assert sorted_recs[1]["stock_name"] == "TCS"


def test_build_header_contains_title():
    header = build_header(SAMPLE_META, SAMPLE_RECS)
    assert "Zee Business Panel 2024" in header


def test_build_header_contains_counts():
    header = build_header(SAMPLE_META, SAMPLE_RECS)
    assert "2 BUY" in header
    assert "1 SELL" in header


def test_build_header_duration_format():
    header = build_header(SAMPLE_META, SAMPLE_RECS)
    assert "1h 01m 01s" in header


def test_format_markdown_table_has_headers():
    table = format_markdown_table(SAMPLE_META, SAMPLE_RECS)
    assert "| Stock" in table
    assert "| Action" in table
    assert "| Analyst" in table


def test_format_markdown_table_has_data():
    table = format_markdown_table(SAMPLE_META, SAMPLE_RECS)
    assert "TCS" in table
    assert "RELIANCE" in table
    assert "HDFC" in table


def test_format_csv_parseable():
    csv_content = format_csv(SAMPLE_RECS)
    reader = csv.DictReader(io.StringIO(csv_content))
    rows = list(reader)
    assert len(rows) == 3
    assert set(rows[0].keys()) == {
        "stock_name", "action", "target_price", "stop_loss",
        "timeframe", "analyst_name", "rationale", "confidence",
    }


def test_format_duration_zero():
    assert format_duration(0) == "0m 00s"


def test_format_duration_negative():
    # yt-dlp occasionally returns -1 as a sentinel; must clamp to zero
    assert format_duration(-1) == "0m 00s"
    assert format_duration(-3600) == "0m 00s"
