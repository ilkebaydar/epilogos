"""WBS-4.1: FFmpeg preprocessing — probe (FR-08, AC-06) and audio extraction (FR-15, AC-11).

Two groups of tests:
- pure tests (ffprobe output parsing, WAV chunk splitting) that need no FFmpeg;
- tests marked ``requires_ffmpeg`` that build tiny media files with FFmpeg's ``sine`` /
  ``anullsrc`` / ``color`` sources and run the real binaries. They are skipped when FFmpeg is
  not on PATH.
"""

import shutil
import subprocess
import wave
from array import array
from pathlib import Path

import pytest

from app.pipeline import preprocess
from app.pipeline.preprocess import (
    MAX_CHUNK_BYTES,
    extract_audio,
    media_info_from_probe,
    probe,
    split_wav,
)
from app.pipeline.types import AudioChunk

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
requires_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not on PATH")

GROQ_LIMIT_BYTES = 25 * 1000 * 1000  # "25 MB", read in the strictest (decimal) sense


# --------------------------------------------------------------------------- helpers


def _write_wav(path: Path, n_frames: int, rate: int = 16_000) -> None:
    """16-bit mono WAV whose sample i has value i % 30000, so order and loss are checkable."""
    samples = array("h", (i % 30_000 for i in range(n_frames)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())


def _read_frames(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes())


def _wav_params(path: Path) -> tuple[int, int, int, float]:
    """(channels, sample width in bytes, rate, duration in s)."""
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        return w.getnchannels(), w.getsampwidth(), rate, w.getnframes() / rate


def _ffmpeg(*args: str) -> None:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args],
        check=True,
        capture_output=True,
    )


SINE = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=3"]
VIDEO = ["-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=3"]


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Tiny 3-second recordings in every accepted format, plus some invalid files."""
    if not HAS_FFMPEG:
        pytest.skip("ffmpeg/ffprobe not on PATH")
    d = tmp_path_factory.mktemp("media")
    files = {
        "mp4": d / "meeting.mp4",
        "mkv": d / "meeting.mkv",
        "wav": d / "meeting.wav",
        "stereo_wav": d / "stereo.wav",
        "wav_16k": d / "exact_16k.wav",
        "video_only": d / "video_only.mp4",
        "long_wav": d / "long.wav",
        "pdf": d / "notes.pdf",
        "fake_mp4": d / "fake.mp4",
    }
    _ffmpeg(*VIDEO, *SINE, "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(files["mp4"]))
    _ffmpeg(*VIDEO, *SINE, "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(files["mkv"]))
    _ffmpeg(*SINE, "-c:a", "pcm_s16le", str(files["wav"]))
    _ffmpeg(*SINE, "-ac", "2", "-c:a", "pcm_s16le", str(files["stereo_wav"]))
    _ffmpeg(
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000:duration=3",
        "-c:a", "pcm_s16le", str(files["wav_16k"]),
    )
    _ffmpeg(*VIDEO, "-c:v", "mpeg4", str(files["video_only"]))
    # 95 minutes of silence at a very low sample rate: AC-06's "95-minute WAV", kept small (~6 MB).
    _ffmpeg(
        "-f", "lavfi", "-i", "anullsrc=r=1000:cl=mono", "-t", "5700",
        "-c:a", "pcm_u8", str(files["long_wav"]),
    )
    # An HLS playlist whose segment is another local file in a format HLS normally accepts.
    segment = d / "other.ts"
    _ffmpeg(*SINE, "-c:a", "aac", "-f", "mpegts", str(segment))
    files["playlist"] = d / "meeting.m3u8"
    files["playlist"].write_text(
        "#EXTM3U\n#EXT-X-TARGETDURATION:3\n#EXTINF:3.0,\n"
        f"{segment.as_posix()}\n#EXT-X-ENDLIST\n",
        encoding="utf-8",
    )
    files["pdf"].write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n")
    files["fake_mp4"].write_text("this is not a video", encoding="utf-8")
    return files


# --------------------------------------------------------------------------- chunk size rule


def test_max_chunk_bytes_respects_groq_limit() -> None:
    assert MAX_CHUNK_BYTES < GROQ_LIMIT_BYTES


def test_default_chunk_length_fits_under_the_limit() -> None:
    # 16 kHz * 1 channel * 2 bytes per sample, plus a WAV header.
    bytes_per_second = 16_000 * 2
    assert preprocess.CHUNK_SECONDS * bytes_per_second + 1024 < MAX_CHUNK_BYTES
    assert preprocess.CHUNK_SECONDS >= 60  # chunks are not needlessly small


# --------------------------------------------------------------------------- split_wav (pure)


def test_split_wav_offsets_and_lengths(tmp_path: Path) -> None:
    src = tmp_path / "audio.wav"
    _write_wav(src, n_frames=16_000 * 5 + 8_000)  # 5.5 s

    chunks = split_wav(src, tmp_path, chunk_seconds=2)

    assert [c.offset_ms for c in chunks] == [0, 2000, 4000]
    assert [_wav_params(c.path)[3] for c in chunks] == [2.0, 2.0, 1.5]
    assert all(c.path.parent == tmp_path and c.path != src for c in chunks)


def test_split_wav_loses_and_duplicates_no_samples(tmp_path: Path) -> None:
    src = tmp_path / "audio.wav"
    _write_wav(src, n_frames=16_000 * 5 + 123)

    chunks = split_wav(src, tmp_path, chunk_seconds=2)

    assert b"".join(_read_frames(c.path) for c in chunks) == _read_frames(src)
    for c in chunks:
        assert _wav_params(c.path)[:3] == (1, 2, 16_000)


def test_split_wav_exact_multiple_has_no_empty_tail(tmp_path: Path) -> None:
    src = tmp_path / "audio.wav"
    _write_wav(src, n_frames=16_000 * 4)

    chunks = split_wav(src, tmp_path, chunk_seconds=2)

    assert [c.offset_ms for c in chunks] == [0, 2000]


def test_split_wav_short_audio_returns_the_file_itself(tmp_path: Path) -> None:
    src = tmp_path / "audio.wav"
    _write_wav(src, n_frames=16_000 * 2)

    assert split_wav(src, tmp_path, chunk_seconds=2) == [AudioChunk(path=src, offset_ms=0)]


def test_split_wav_removes_stale_chunks_from_an_earlier_attempt(tmp_path: Path) -> None:
    # A retried stage (FR-13) must not hand old chunks to transcription.
    src = tmp_path / "audio.wav"
    _write_wav(src, n_frames=16_000 * 3)
    split_wav(src, tmp_path, chunk_seconds=1)  # 3 chunks
    assert len(list(tmp_path.glob("chunk_*.wav"))) == 3

    chunks = split_wav(src, tmp_path, chunk_seconds=2)  # 2 chunks now

    assert sorted(tmp_path.glob("chunk_*.wav")) == sorted(c.path for c in chunks)
    assert len(chunks) == 2


# --------------------------------------------------------------------------- probe parsing (pure)


def _probe_json(format_name: str, duration: str | None = "12.5", audio: bool = True) -> dict:
    streams = [{"codec_type": "video", "codec_name": "h264"}]
    if audio:
        streams.append({"codec_type": "audio", "codec_name": "aac"})
    fmt: dict = {"format_name": format_name}
    if duration is not None:
        fmt["duration"] = duration
    return {"streams": streams, "format": fmt}


@pytest.mark.parametrize(
    ("format_name", "expected"),
    [("mov,mp4,m4a,3gp,3g2,mj2", "mp4"), ("matroska,webm", "mkv"), ("wav", "wav")],
)
def test_media_info_from_probe_maps_formats(format_name: str, expected: str) -> None:
    info = media_info_from_probe(_probe_json(format_name), size_bytes=4096)
    assert info.format == expected
    assert info.duration_s == 12.5
    assert info.size_bytes == 4096


@pytest.mark.parametrize("format_name", ["png_pipe", "mp3", "avi", "ogg", "flv"])
def test_media_info_from_probe_rejects_other_formats(format_name: str) -> None:
    with pytest.raises(ValueError, match="format"):
        media_info_from_probe(_probe_json(format_name), size_bytes=1)


def test_media_info_from_probe_requires_an_audio_track() -> None:
    with pytest.raises(ValueError, match="audio"):
        media_info_from_probe(_probe_json("matroska,webm", audio=False), size_bytes=1)


def test_media_info_duration_falls_back_to_the_audio_stream() -> None:
    data = _probe_json("matroska,webm", duration=None)
    data["streams"][1]["duration"] = "62.5"
    assert media_info_from_probe(data, size_bytes=1).duration_s == 62.5


def test_media_info_duration_falls_back_to_the_matroska_duration_tag() -> None:
    # Some MKV writers put the length only in a per-stream DURATION tag.
    data = _probe_json("matroska,webm", duration=None)
    data["streams"][1]["tags"] = {"DURATION": "01:02:03.500000000"}
    assert media_info_from_probe(data, size_bytes=1).duration_s == pytest.approx(3723.5)


def test_media_info_duration_from_format_tag() -> None:
    data = _probe_json("matroska,webm", duration="N/A")
    data["format"]["tags"] = {"DURATION": "00:00:12.25"}
    assert media_info_from_probe(data, size_bytes=1).duration_s == pytest.approx(12.25)


@pytest.mark.parametrize("duration", [None, "N/A", "0", "-1"])
def test_media_info_from_probe_requires_a_duration(duration: str | None) -> None:
    with pytest.raises(ValueError, match="duration"):
        media_info_from_probe(_probe_json("wav", duration=duration), size_bytes=1)


def test_media_info_from_probe_rejects_missing_format_section() -> None:
    with pytest.raises(ValueError):
        media_info_from_probe({"streams": []}, size_bytes=1)


# --------------------------------------------------------------------------- probe (ffprobe)


@requires_ffmpeg
@pytest.mark.parametrize("kind", ["mp4", "mkv", "wav"])
def test_probe_valid_recordings(media: dict[str, Path], kind: str) -> None:
    info = probe(media[kind])
    assert info.format == kind
    assert info.duration_s == pytest.approx(3.0, abs=0.1)
    assert info.size_bytes == media[kind].stat().st_size


@requires_ffmpeg
def test_probe_reports_long_duration_so_upload_can_reject_it(media: dict[str, Path]) -> None:
    # AC-06: "a 95-minute WAV file" is rejected for duration — probe must report it correctly.
    info = probe(media["long_wav"])
    assert info.format == "wav"
    assert info.duration_s == pytest.approx(95 * 60, abs=1)


@requires_ffmpeg
@pytest.mark.parametrize("kind", ["pdf", "fake_mp4"])
def test_probe_rejects_non_media_files(media: dict[str, Path], kind: str) -> None:
    # AC-06: "a PDF file" is rejected for format; so is a text file with an .mp4 name.
    with pytest.raises(ValueError, match="format"):
        probe(media[kind])


@requires_ffmpeg
def test_probe_rejects_video_without_audio(media: dict[str, Path]) -> None:
    with pytest.raises(ValueError, match="audio"):
        probe(media["video_only"])


@pytest.mark.parametrize("func", ["probe", "extract_audio"])
def test_ffmpeg_inputs_are_limited_to_local_files_and_our_formats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, func: str
) -> None:
    # A crafted upload (e.g. an HLS playlist) must not make FFmpeg open URLs or other files.
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    seen: list[list[str]] = []

    def fake_run(cmd: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "", "stop")

    monkeypatch.setattr(preprocess, "_run", fake_run)
    with pytest.raises((ValueError, RuntimeError)):
        if func == "probe":
            probe(src)
        else:
            extract_audio(src, tmp_path / "w", chunk_for_cloud=False)

    cmd = seen[0]
    i = cmd.index("-i") if "-i" in cmd else cmd.index(str(src))
    before_input = cmd[:i]
    assert before_input[before_input.index("-protocol_whitelist") + 1] == "file"
    allowed = set(before_input[before_input.index("-format_whitelist") + 1].split(","))
    assert {"wav", "matroska", "mov"} <= allowed
    assert "hls" not in allowed and "concat" not in allowed


@requires_ffmpeg
def test_probe_rejects_a_playlist(media: dict[str, Path]) -> None:
    with pytest.raises(ValueError, match="format"):
        probe(media["playlist"])


@requires_ffmpeg
def test_extract_audio_rejects_a_playlist(media: dict[str, Path], tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="ffmpeg"):
        extract_audio(media["playlist"], tmp_path, chunk_for_cloud=False)
    assert not (tmp_path / "audio.wav").exists()  # nothing was read from the playlist's target


def test_probe_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        probe(tmp_path / "nope.mp4")


# --------------------------------------------------------------------------- extract_audio


@requires_ffmpeg
@pytest.mark.parametrize("kind", ["mp4", "mkv", "wav"])
def test_extract_audio_gives_16k_mono_wav(
    media: dict[str, Path], tmp_path: Path, kind: str
) -> None:
    # FR-15 / AC-11: the audio track of a video (or WAV) recording is extracted for transcription.
    chunks = extract_audio(media[kind], tmp_path, chunk_for_cloud=False)

    assert len(chunks) == 1
    assert chunks[0].offset_ms == 0
    assert chunks[0].path.parent == tmp_path
    channels, width, rate, duration = _wav_params(chunks[0].path)
    assert (channels, width, rate) == (1, 2, 16_000)
    assert duration == pytest.approx(3.0, abs=0.1)


@requires_ffmpeg
def test_extract_audio_downmixes_and_resamples(media: dict[str, Path], tmp_path: Path) -> None:
    chunks = extract_audio(media["stereo_wav"], tmp_path, chunk_for_cloud=False)
    assert _wav_params(chunks[0].path)[:3] == (1, 2, 16_000)


@requires_ffmpeg
def test_extract_audio_keeps_the_original(media: dict[str, Path], tmp_path: Path) -> None:
    before = media["mp4"].read_bytes()
    extract_audio(media["mp4"], tmp_path, chunk_for_cloud=True)
    assert media["mp4"].read_bytes() == before


@requires_ffmpeg
def test_extract_audio_creates_work_dir(media: dict[str, Path], tmp_path: Path) -> None:
    work = tmp_path / "jobs" / "abc"
    chunks = extract_audio(media["wav"], work, chunk_for_cloud=False)
    assert chunks[0].path.is_file() and chunks[0].path.parent == work


@requires_ffmpeg
def test_extract_audio_cloud_short_recording_is_one_chunk(
    media: dict[str, Path], tmp_path: Path
) -> None:
    chunks = extract_audio(media["mp4"], tmp_path, chunk_for_cloud=True)
    assert len(chunks) == 1
    assert chunks[0].offset_ms == 0
    assert chunks[0].path.stat().st_size < MAX_CHUNK_BYTES


@requires_ffmpeg
def test_extract_audio_cloud_splits_with_correct_offsets(
    media: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preprocess, "CHUNK_SECONDS", 1)

    chunks = extract_audio(media["wav_16k"], tmp_path, chunk_for_cloud=True)

    assert [c.offset_ms for c in chunks] == [0, 1000, 2000]
    for c in chunks:
        assert c.path.stat().st_size < MAX_CHUNK_BYTES
        assert _wav_params(c.path) == (1, 2, 16_000, 1.0)


@requires_ffmpeg
def test_extract_audio_cloud_chunks_cover_the_whole_recording(
    media: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preprocess, "CHUNK_SECONDS", 1)

    chunks = extract_audio(media["mkv"], tmp_path, chunk_for_cloud=True)

    offsets = [c.offset_ms for c in chunks]
    assert offsets == [i * 1000 for i in range(len(chunks))]
    total = sum(_wav_params(c.path)[3] for c in chunks)
    assert total == pytest.approx(3.0, abs=0.1)


@requires_ffmpeg
@pytest.mark.parametrize("kind", ["pdf", "video_only"])
def test_extract_audio_fails_without_an_audio_track(
    media: dict[str, Path], tmp_path: Path, kind: str
) -> None:
    with pytest.raises(RuntimeError, match="ffmpeg"):
        extract_audio(media[kind], tmp_path, chunk_for_cloud=False)


def test_extract_audio_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        extract_audio(tmp_path / "nope.mp4", tmp_path / "work", chunk_for_cloud=False)


# --------------------------------------------------------------------------- compress_audio


@requires_ffmpeg
def test_compressed_audio_is_smaller_and_gives_the_same_samples_back(tmp_path: Path) -> None:
    # WBS-12.4: what the remote diarization service receives must be the same audio.
    tone = tmp_path / "tone.wav"
    _ffmpeg(*SINE, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tone))

    packed = preprocess.compress_audio(tone, tmp_path / "upload.mka")

    assert packed == tmp_path / "upload.mka"
    assert packed.stat().st_size < tone.stat().st_size
    assert probe(packed).format == "mkv"  # passes the input guard
    (chunk,) = extract_audio(packed, tmp_path / "out", chunk_for_cloud=False)
    assert _read_frames(chunk.path) == _read_frames(tone)


@requires_ffmpeg
def test_compressing_an_unreadable_file_leaves_nothing_behind(tmp_path: Path) -> None:
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    with pytest.raises(RuntimeError, match="compress"):
        preprocess.compress_audio(bad, tmp_path / "upload.mka")
    assert not (tmp_path / "upload.mka").exists()
