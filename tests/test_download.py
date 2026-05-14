import pytest
from pathlib import Path
from unittest.mock import patch
from pipeline.download import extract_video_id, get_audio_cache_path, check_ffmpeg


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
