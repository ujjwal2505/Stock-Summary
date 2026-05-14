import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from pipeline.download import extract_video_id, get_audio_cache_path, check_ffmpeg, parse_time, get_trimmed_audio_cache_path


def test_extract_video_id_standard():
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert extract_video_id(url) == "dQw4w9WgXcQ"


def test_extract_video_id_short():
    url = "https://youtu.be/dQw4w9WgXcQ"
    assert extract_video_id(url) == "dQw4w9WgXcQ"


def test_extract_video_id_with_playlist():
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLxxx"
    assert extract_video_id(url) == "dQw4w9WgXcQ"


def test_extract_video_id_shorts():
    url = "https://www.youtube.com/shorts/dQw4w9WgXcQ"
    assert extract_video_id(url) == "dQw4w9WgXcQ"


def test_extract_video_id_embed():
    url = "https://www.youtube.com/embed/dQw4w9WgXcQ"
    assert extract_video_id(url) == "dQw4w9WgXcQ"


def test_extract_video_id_invalid():
    with pytest.raises(ValueError, match="Could not extract video ID"):
        extract_video_id("https://example.com/not-a-youtube-url")


def test_get_audio_cache_path():
    path = get_audio_cache_path("dQw4w9WgXcQ", "mp3")
    assert path.name == "dQw4w9WgXcQ.mp3"
    assert path.parent.name == "cache"
    assert path.is_absolute()


def test_check_ffmpeg_found():
    with patch("shutil.which", return_value="/usr/bin/ffmpeg"):
        check_ffmpeg()  # Should not raise


def test_check_ffmpeg_missing():
    with patch("shutil.which", return_value=None):
        with pytest.raises(SystemExit):
            check_ffmpeg()


# --- parse_time ---

def test_parse_time_plain_seconds():
    assert parse_time("300") == 300.0
    assert parse_time("2700") == 2700.0


def test_parse_time_mm_ss():
    assert parse_time("5:00") == 300.0
    assert parse_time("45:00") == 2700.0
    assert parse_time("1:30") == 90.0


def test_parse_time_hh_mm_ss():
    assert parse_time("1:15:00") == 4500.0
    assert parse_time("0:45:30") == 2730.0
    assert parse_time("2:00:00") == 7200.0


def test_parse_time_invalid():
    with pytest.raises(ValueError):
        parse_time("not_a_time")

    with pytest.raises(ValueError):
        parse_time("1:2:3:4")


# --- get_trimmed_audio_cache_path ---

def test_get_trimmed_audio_cache_path_start_and_end():
    path = get_trimmed_audio_cache_path("abc123", start_time=300.0, end_time=2700.0)
    assert path.name == "abc123_t300s-2700s.mp3"
    assert path.parent.name == "cache"
    assert path.is_absolute()


def test_get_trimmed_audio_cache_path_end_only():
    path = get_trimmed_audio_cache_path("abc123", start_time=None, end_time=2700.0)
    assert path.name == "abc123_t0s-2700s.mp3"


def test_get_trimmed_audio_cache_path_start_only():
    path = get_trimmed_audio_cache_path("abc123", start_time=300.0, end_time=None)
    assert path.name == "abc123_t300s-end.mp3"


# --- download_audio with time range returns correct segment_id in meta ---

def test_download_audio_time_range_sets_segment_id(tmp_path):
    """When start/end time given, video_id in returned meta encodes the segment."""
    from pipeline.download import download_audio

    fake_audio = tmp_path / "dQw4w9WgXcQ.mp3"
    fake_audio.write_bytes(b"fake")
    fake_trimmed = tmp_path / "dQw4w9WgXcQ_t0s-2700s.mp3"
    fake_trimmed.write_bytes(b"trimmed")
    fake_meta = tmp_path / "dQw4w9WgXcQ.meta.json"
    fake_meta.write_text('{"title": "Test Video", "duration": 3600}')

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("pipeline.download._trim_audio", return_value=fake_trimmed) as mock_trim:
        result = download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            end_time=2700.0,
        )

    assert result["video_id"] == "dQw4w9WgXcQ_t0s-2700s"
    assert result["audio_path"] == fake_trimmed
    assert result["duration"] == 2700.0
    mock_trim.assert_called_once()
