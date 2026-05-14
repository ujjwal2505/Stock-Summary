import pytest
from pathlib import Path
from pipeline.transcribe import get_transcript_cache_path, load_cached_transcript, save_transcript_cache


def test_get_transcript_cache_path():
    path = get_transcript_cache_path("dQw4w9WgXcQ")
    assert path.name == "dQw4w9WgXcQ.transcript.txt"
    assert path.parent.name == "cache"
    assert path.is_absolute()


def test_load_cached_transcript_exists(tmp_path):
    cache_file = tmp_path / "abc.transcript.txt"
    cache_file.write_text("hello world transcript")
    from unittest.mock import patch
    with patch("pipeline.transcribe.get_transcript_cache_path", return_value=cache_file):
        result = load_cached_transcript("abc")
    assert result == "hello world transcript"


def test_load_cached_transcript_missing(tmp_path):
    missing = tmp_path / "xyz.transcript.txt"
    from unittest.mock import patch
    with patch("pipeline.transcribe.get_transcript_cache_path", return_value=missing):
        result = load_cached_transcript("xyz")
    assert result is None


def test_save_transcript_cache(tmp_path):
    cache_file = tmp_path / "abc.transcript.txt"
    from unittest.mock import patch
    with patch("pipeline.transcribe.get_transcript_cache_path", return_value=cache_file):
        save_transcript_cache("abc", "my transcript text")
    assert cache_file.read_text() == "my transcript text"


def test_save_transcript_cache_creates_parent(tmp_path):
    # mkdir guard: parent directory must be created if it doesn't exist
    nested = tmp_path / "subdir" / "abc.transcript.txt"
    from unittest.mock import patch
    with patch("pipeline.transcribe.get_transcript_cache_path", return_value=nested):
        save_transcript_cache("abc", "text")
    assert nested.read_text() == "text"
