import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock, call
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


# --- live stream tests ---

_FAKE_STREAM_START_TS = 1_747_000_000
_FAKE_NOW = float(_FAKE_STREAM_START_TS + 28_800)  # stream has been live 8 hours
_FAKE_ELAPSED = 28_800.0                            # 8 hours in seconds


def _live_info():
    return {
        "title": "Live Business Show",
        "is_live": True,
        "live_status": "is_live",
        "release_timestamp": _FAKE_STREAM_START_TS,
        "duration": -1,
    }


def _vod_info():
    return {
        "title": "Business Show VOD",
        "is_live": False,
        "live_status": "not_live",
        "release_timestamp": _FAKE_STREAM_START_TS,
        "duration": 3600,
    }


def _make_ydl_mock(info):
    mock_ydl = MagicMock()
    mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
    mock_ydl.__exit__ = MagicMock(return_value=False)
    mock_ydl.extract_info.return_value = info
    return mock_ydl


def test_live_stream_computes_abs_times_and_segment_id(tmp_path):
    """start_before/end_before are converted to absolute stream offsets for segment_id and duration."""
    from pipeline.download import download_audio

    start_before = 21_600.0  # 6 hours ago
    end_before = 14_400.0    # 4 hours ago
    abs_start = int(_FAKE_ELAPSED - start_before)   # 7200
    abs_end = int(_FAKE_ELAPSED - end_before)        # 14400

    mock_ydl = _make_ydl_mock(_live_info())
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl):
        result = download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=start_before,
            end_before=end_before,
        )

    assert result["video_id"] == f"dQw4w9WgXcQ_t{abs_start}s-{abs_end}s"
    assert result["duration"] == pytest.approx(abs_end - abs_start)
    assert result["title"] == "Live Business Show"


def test_live_stream_end_before_defaults_to_now(tmp_path):
    """Omitting end_before captures up to the current live moment."""
    from pipeline.download import download_audio

    start_before = 14_400.0  # 4 hours ago
    abs_start = int(_FAKE_ELAPSED - start_before)
    abs_end = int(_FAKE_ELAPSED)  # now

    mock_ydl = _make_ydl_mock(_live_info())
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl):
        result = download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=start_before,
        )

    assert result["video_id"] == f"dQw4w9WgXcQ_t{abs_start}s-{abs_end}s"
    assert result["duration"] == pytest.approx(abs_end - abs_start)


def test_live_stream_uses_concurrent_fragment_downloads(tmp_path):
    """Live segment download must request parallel HLS chunk downloads to reduce latency."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())
    ydl_class_mock = MagicMock(return_value=mock_ydl)

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", ydl_class_mock):
        download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=7_200.0,
            end_before=3_600.0,
        )

    download_opts = next(
        c[0][0] for c in ydl_class_mock.call_args_list if "download_ranges" in c[0][0]
    )
    assert download_opts.get("concurrent_fragment_downloads", 1) > 1


def test_live_stream_passes_download_ranges_to_ytdlp(tmp_path):
    """yt-dlp opts must contain a callable download_ranges for the computed time window."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())
    ydl_class_mock = MagicMock(return_value=mock_ydl)

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", ydl_class_mock):
        download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=21_600.0,
            end_before=14_400.0,
        )

    # The download call (not the info-only call) must include download_ranges
    download_opts = next(
        c[0][0] for c in ydl_class_mock.call_args_list if "download_ranges" in c[0][0]
    )
    assert callable(download_opts["download_ranges"])


def test_live_stream_does_not_call_trim_audio(tmp_path):
    """_trim_audio must never be invoked for live stream downloads."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl), \
         patch("pipeline.download._trim_audio") as mock_trim:
        download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=21_600.0,
            end_before=14_400.0,
        )

    mock_trim.assert_not_called()


def test_live_stream_duration_ignores_ytdlp_sentinel(tmp_path):
    """seg_duration must equal abs_end - abs_start, never come from yt-dlp's -1 sentinel."""
    from pipeline.download import download_audio

    start_before = 7_200.0  # 2 hours
    end_before = 3_600.0    # 1 hour
    expected_duration = start_before - end_before  # 3600 s

    mock_ydl = _make_ydl_mock(_live_info())  # duration=-1 in info
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl):
        result = download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=start_before,
            end_before=end_before,
        )

    assert result["duration"] == pytest.approx(expected_duration)


def test_live_stream_error_start_before_exceeds_elapsed(tmp_path, capsys):
    """start_before larger than stream elapsed time must exit with a clear error."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())  # stream elapsed = 8h = 28800s
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl):
        with pytest.raises(SystemExit):
            download_audio(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                start_before=30_000.0,  # 8.3 hours — exceeds 8h stream
            )

    assert "start-before" in capsys.readouterr().err.lower()


def test_live_stream_error_start_before_not_greater_than_end_before(tmp_path, capsys):
    """start_before must exceed end_before; equal or reversed values must exit with an error."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl):
        with pytest.raises(SystemExit):
            download_audio(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                start_before=3_600.0,
                end_before=7_200.0,  # end_before > start_before — invalid
            )

    assert "end-before" in capsys.readouterr().err.lower()


def test_start_before_on_non_live_video_errors(tmp_path, capsys):
    """--start-before on a VOD must exit with an error mentioning live streams."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_vod_info())
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl):
        with pytest.raises(SystemExit):
            download_audio(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                start_before=3_600.0,
            )

    assert "live" in capsys.readouterr().err.lower()


def test_live_stream_without_start_before_errors(tmp_path, capsys):
    """A live URL without --start-before must error before attempting any download."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())
    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("pipeline.download.yt_dlp.YoutubeDL", return_value=mock_ydl):
        with pytest.raises(SystemExit):
            download_audio("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    assert "live" in capsys.readouterr().err.lower()


# --- cookies_from_browser tests ---

def test_cookies_from_browser_passed_to_live_download_opts(tmp_path):
    """cookies_from_browser must appear as cookiesfrombrowser tuple in every yt-dlp call for live path."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())
    ydl_class_mock = MagicMock(return_value=mock_ydl)

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", ydl_class_mock):
        download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=7_200.0,
            end_before=3_600.0,
            cookies_from_browser="chrome",
        )

    for c in ydl_class_mock.call_args_list:
        opts = c[0][0]
        assert opts.get("cookiesfrombrowser") == ("chrome",), \
            f"cookiesfrombrowser missing or wrong in opts: {opts}"


def test_cookies_from_browser_passed_to_vod_precheck_and_download_opts(tmp_path):
    """cookies_from_browser must appear in both the pre-check and the actual download yt-dlp calls."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_vod_info())
    ydl_class_mock = MagicMock(return_value=mock_ydl)

    # Pre-create the audio file so the "file not found" guard doesn't trigger
    # (we want to test that the download opts include cookies, not that the file exists)
    fake_audio = tmp_path / "dQw4w9WgXcQ.mp3"

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("pipeline.download.yt_dlp.YoutubeDL", ydl_class_mock):
        # The download call will "succeed" (mock) then fail at file-not-found.
        # We only care that the opts were built correctly before the exit.
        with pytest.raises(SystemExit):
            download_audio(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                cookies_from_browser="firefox",
            )

    for c in ydl_class_mock.call_args_list:
        opts = c[0][0]
        assert opts.get("cookiesfrombrowser") == ("firefox",), \
            f"cookiesfrombrowser missing or wrong in opts: {opts}"


def test_cookies_from_browser_none_omits_key(tmp_path):
    """When cookies_from_browser is not given, cookiesfrombrowser must not appear in yt-dlp opts."""
    from pipeline.download import download_audio

    mock_ydl = _make_ydl_mock(_live_info())
    ydl_class_mock = MagicMock(return_value=mock_ydl)

    with patch("pipeline.download._CACHE_DIR", tmp_path), \
         patch("time.time", return_value=_FAKE_NOW), \
         patch("pipeline.download.yt_dlp.YoutubeDL", ydl_class_mock):
        download_audio(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_before=7_200.0,
            end_before=3_600.0,
        )

    for c in ydl_class_mock.call_args_list:
        opts = c[0][0]
        assert "cookiesfrombrowser" not in opts, \
            f"cookiesfrombrowser should be absent when not set, got: {opts}"
