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


def test_parse_time_zero():
    # "0" is a legitimate value meaning "from the very beginning"
    assert parse_time("0") == 0.0
    assert parse_time("0:00") == 0.0
    assert parse_time("0:00:00") == 0.0


def test_parse_time_negative_rejected():
    # Negative time has no meaning in this domain — must raise
    with pytest.raises(ValueError, match="negative|must be"):
        parse_time("-5")

    with pytest.raises(ValueError, match="negative|must be"):
        parse_time("-1:00")

    with pytest.raises(ValueError, match="negative|must be"):
        parse_time("-0:30:00")


def test_parse_time_whitespace_only():
    with pytest.raises(ValueError):
        parse_time("   ")

    with pytest.raises(ValueError):
        parse_time("")


def test_parse_time_fractional_seconds():
    # Fractional seconds in the seconds slot should pass through
    assert parse_time("45:30.5") == 2730.5
    assert parse_time("0:00:00.25") == 0.25
    assert parse_time("2700.5") == 2700.5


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


def test_download_audio_start_zero_no_end_skips_trim(tmp_path):
    """--start-time 0 with no --end-time is a no-op — trim must not run."""
    from pipeline.download import download_audio

    fake_audio = tmp_path / "dQw4w9WgXcQ.mp3"
    fake_audio.write_bytes(b"fake")
    fake_meta = tmp_path / "dQw4w9WgXcQ.meta.json"
    fake_meta.write_text('{"title": "Test Video", "duration": 3600}')

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("pipeline.download._trim_audio") as mock_trim:
        result = download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_time=0.0,
            end_time=None,
        )

    mock_trim.assert_not_called()
    assert result["video_id"] == "dQw4w9WgXcQ"
    assert result["audio_path"] == fake_audio
    assert result["duration"] == 3600


def test_download_audio_end_time_exceeds_video_clamped(tmp_path):
    """If --end-time exceeds actual video length, seg_duration must clamp to video length."""
    from pipeline.download import download_audio

    fake_audio = tmp_path / "dQw4w9WgXcQ.mp3"
    fake_audio.write_bytes(b"fake")
    fake_trimmed = tmp_path / "dQw4w9WgXcQ_t0s-7200s.mp3"
    fake_trimmed.write_bytes(b"trimmed")
    fake_meta = tmp_path / "dQw4w9WgXcQ.meta.json"
    # Real video is 3600 seconds (1 hour)
    fake_meta.write_text('{"title": "Test Video", "duration": 3600}')

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("pipeline.download._trim_audio", return_value=fake_trimmed):
        result = download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            end_time=7200.0,  # 2 hours — exceeds the 1-hour video
        )

    # Reported duration must reflect actual audio, not the inflated CLI input
    assert result["duration"] == 3600.0


def test_download_audio_start_beyond_full_duration_clamped(tmp_path):
    """If --start-time is past video end, duration must clamp to zero (not negative)."""
    from pipeline.download import download_audio

    fake_audio = tmp_path / "dQw4w9WgXcQ.mp3"
    fake_audio.write_bytes(b"fake")
    fake_trimmed = tmp_path / "dQw4w9WgXcQ_t5000s-end.mp3"
    fake_trimmed.write_bytes(b"trimmed")
    fake_meta = tmp_path / "dQw4w9WgXcQ.meta.json"
    fake_meta.write_text('{"title": "Test Video", "duration": 3600}')

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("pipeline.download._trim_audio", return_value=fake_trimmed):
        result = download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_time=5000.0,  # past the 3600-second video
            end_time=None,
        )

    assert result["duration"] == 0.0


# --- _trim_audio direct unit tests ---

def test_trim_audio_cache_hit_skips_ffmpeg(tmp_path):
    """If the trimmed file already exists, ffmpeg must not run."""
    from pipeline.download import _trim_audio

    source = tmp_path / "abc.mp3"
    source.write_bytes(b"src")
    trimmed = tmp_path / "abc_t0s-2700s.mp3"
    trimmed.write_bytes(b"already_trimmed")

    with patch("pipeline.download.get_trimmed_audio_cache_path", return_value=trimmed), \
         patch("pipeline.download.subprocess.run") as mock_run:
        result = _trim_audio(source, "abc", start_time=0.0, end_time=2700.0)

    mock_run.assert_not_called()
    assert result == trimmed


def test_trim_audio_builds_correct_ffmpeg_command_with_start_and_end(tmp_path):
    from pipeline.download import _trim_audio

    source = tmp_path / "abc.mp3"
    source.write_bytes(b"src")
    trimmed = tmp_path / "abc_t300s-2700s.mp3"  # doesn't exist yet

    completed = MagicMock(returncode=0, stderr=b"")
    with patch("pipeline.download.get_trimmed_audio_cache_path", return_value=trimmed), \
         patch("pipeline.download.subprocess.run", return_value=completed) as mock_run:
        _trim_audio(source, "abc", start_time=300.0, end_time=2700.0)

    cmd = mock_run.call_args[0][0]
    assert cmd[0] == "ffmpeg"
    assert "-ss" in cmd
    assert "-t" in cmd
    # duration argument value: 2700 - 300 = 2400
    t_idx = cmd.index("-t")
    assert float(cmd[t_idx + 1]) == 2400.0
    assert "-acodec" in cmd and "copy" in cmd
    assert str(source) in cmd
    assert str(trimmed) in cmd


def test_trim_audio_omits_ss_when_start_is_zero(tmp_path):
    """With start_time=0, no -ss flag should be passed (input seek would be a no-op)."""
    from pipeline.download import _trim_audio

    source = tmp_path / "abc.mp3"
    source.write_bytes(b"src")
    trimmed = tmp_path / "abc_t0s-2700s.mp3"

    completed = MagicMock(returncode=0, stderr=b"")
    with patch("pipeline.download.get_trimmed_audio_cache_path", return_value=trimmed), \
         patch("pipeline.download.subprocess.run", return_value=completed) as mock_run:
        _trim_audio(source, "abc", start_time=0.0, end_time=2700.0)

    cmd = mock_run.call_args[0][0]
    assert "-ss" not in cmd
    assert "-t" in cmd


def test_trim_audio_omits_t_when_end_is_none(tmp_path):
    """With end_time=None, no -t flag should be passed (trim to EOF)."""
    from pipeline.download import _trim_audio

    source = tmp_path / "abc.mp3"
    source.write_bytes(b"src")
    trimmed = tmp_path / "abc_t300s-end.mp3"

    completed = MagicMock(returncode=0, stderr=b"")
    with patch("pipeline.download.get_trimmed_audio_cache_path", return_value=trimmed), \
         patch("pipeline.download.subprocess.run", return_value=completed) as mock_run:
        _trim_audio(source, "abc", start_time=300.0, end_time=None)

    cmd = mock_run.call_args[0][0]
    assert "-ss" in cmd
    assert "-t" not in cmd


def test_trim_audio_exits_on_ffmpeg_failure(tmp_path):
    from pipeline.download import _trim_audio

    source = tmp_path / "abc.mp3"
    source.write_bytes(b"src")
    trimmed = tmp_path / "abc_t0s-100s.mp3"

    failed = MagicMock(returncode=1, stderr=b"ffmpeg: something went wrong")
    with patch("pipeline.download.get_trimmed_audio_cache_path", return_value=trimmed), \
         patch("pipeline.download.subprocess.run", return_value=failed):
        with pytest.raises(SystemExit):
            _trim_audio(source, "abc", start_time=0.0, end_time=100.0)
