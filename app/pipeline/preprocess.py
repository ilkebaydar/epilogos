"""FFmpeg preprocessing (docs/CONTRACTS.md §2.2). Owner: Furkan, WBS-4.1.

- ``probe(media_path)``: ffprobe the upload and return ``MediaInfo`` (FR-08). Raises ``ValueError``
  if the file is not a readable MP4/MKV/WAV with an audio track. The upload endpoint compares
  ``size_bytes`` and ``duration_s`` with the limits in settings; this module only measures.
- ``extract_audio(media_path, work_dir, *, chunk_for_cloud)``: take the first audio track and write
  ``work_dir/audio.wav`` as 16 kHz mono 16-bit PCM (FR-15). With ``chunk_for_cloud`` the audio is
  cut into ``chunk_NNN.wav`` files that each stay under the STT provider's 25 MB upload limit;
  ``offset_ms`` is where each chunk starts in the recording.
- ``compress_audio(wav_path, out_path)``: a lossless, smaller copy of the audio (FLAC in Matroska)
  to send to the remote diarization service, which opens it with ``extract_audio``.

Uploads are untrusted: FFmpeg may only read the local file itself, with one of our demuxers
(``INPUT_GUARD``), so a crafted file such as an HLS playlist cannot make it open URLs or other
local files (NFR-05). Pure functions: no database, no network, no settings. The FFmpeg
binaries must be on PATH (the Dockerfile installs them). Chunks are cut in Python on exact
sample boundaries, so offsets are exact and no sample is lost or repeated between chunks.
"""

import json
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

from app.pipeline.types import AudioChunk, MediaInfo

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

SAMPLE_RATE = 16_000  # Hz, what Whisper expects
AUDIO_FILENAME = "audio.wav"
CHUNK_PREFIX = "chunk_"

# Groq rejects uploads of 25 MB or more. Stay well below it (decimal MB, 1 MB margin).
MAX_CHUNK_BYTES = 24 * 1000 * 1000
# 600 s * 16 000 samples/s * 2 bytes = 19.2 MB per chunk, comfortably under MAX_CHUNK_BYTES.
CHUNK_SECONDS = 600

PROBE_TIMEOUT_S = 60
FFMPEG_TIMEOUT_S = 30 * 60  # a 90-minute recording converts in well under a minute

# Put before "-i": local files only, and only the demuxers for WAV, Matroska and MP4/MOV.
INPUT_GUARD: tuple[str, ...] = (
    "-protocol_whitelist", "file",
    "-format_whitelist", "wav,matroska,webm,mov,mp4,m4a",
)

# ffprobe container names (from "format_name", comma-separated) → our format names.
_FORMATS: tuple[tuple[str, str], ...] = (("wav", "wav"), ("matroska", "mkv"), ("mp4", "mp4"))


def probe(media_path: Path) -> MediaInfo:
    """Describe an uploaded recording; ``ValueError`` if it is not a valid MP4/MKV/WAV (FR-08)."""
    media_path = Path(media_path)
    if not media_path.is_file():
        raise FileNotFoundError(media_path)
    result = _run(
        [FFPROBE, "-v", "error", *INPUT_GUARD, "-print_format", "json", "-show_format",
         "-show_streams", "-i", str(media_path)],
        timeout=PROBE_TIMEOUT_S,
    )
    if result.returncode != 0:
        raise ValueError("invalid media format: the file is not a readable recording")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid media format: the file is not a readable recording") from exc
    return media_info_from_probe(data, size_bytes=media_path.stat().st_size)


def media_info_from_probe(data: dict[str, Any], size_bytes: int) -> MediaInfo:
    """Parse ffprobe JSON (``-show_format -show_streams``) into ``MediaInfo``; ValueError if bad."""
    fmt: dict[str, Any] = data.get("format") or {}  # missing → empty name → rejected below
    format_name = str(fmt.get("format_name", ""))
    names = set(format_name.split(","))
    kind = next((ours for theirs, ours in _FORMATS if theirs in names), None)
    if kind is None:
        raise ValueError(
            f"unsupported media format {format_name!r}: only MP4, MKV and WAV are accepted"
        )

    streams: list[dict[str, Any]] = data.get("streams") or []
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if not audio:
        raise ValueError("the recording has no audio track")

    duration = _first_duration(fmt, audio, streams)
    if duration is None:
        raise ValueError("could not read the recording duration")

    return MediaInfo(format=kind, duration_s=duration, size_bytes=size_bytes)


def _first_duration(
    fmt: dict[str, Any], audio: list[dict[str, Any]], streams: list[dict[str, Any]]
) -> float | None:
    """Container duration, else the audio/any stream's, else a Matroska ``DURATION`` tag."""
    candidates: list[Any] = [fmt.get("duration")]
    candidates += [s.get("duration") for s in [*audio, *streams]]
    candidates += [(s.get("tags") or {}).get("DURATION") for s in [*audio, *streams]]
    candidates.append((fmt.get("tags") or {}).get("DURATION"))
    for value in candidates:
        seconds = _seconds(value)
        if seconds is not None:
            return seconds
    return None


def _seconds(value: Any) -> float | None:
    """``"62.5"`` or ``"01:02:03.5"`` → seconds; ``None`` if missing, invalid or not positive."""
    if value is None:
        return None
    text = str(value).strip()
    try:
        if ":" in text:
            hours, minutes, secs = text.split(":")
            seconds = int(hours) * 3600 + int(minutes) * 60 + float(secs)
        else:
            seconds = float(text)
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds > 0 else None


def extract_audio(media_path: Path, work_dir: Path, *, chunk_for_cloud: bool) -> list[AudioChunk]:
    """Extract the audio as 16 kHz mono WAV; split into < 25 MB chunks when ``chunk_for_cloud``."""
    media_path = Path(media_path)
    work_dir = Path(work_dir)
    if not media_path.is_file():
        raise FileNotFoundError(media_path)
    work_dir.mkdir(parents=True, exist_ok=True)

    audio = work_dir / AUDIO_FILENAME
    result = _run(
        [
            FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            *INPUT_GUARD, "-i", str(media_path),
            "-map", "0:a:0",  # first audio track only; drops video, subtitles, data
            "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
            # plain 44-byte WAV header without metadata, readable by Python's wave module
            "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
            str(audio),
        ],
        timeout=FFMPEG_TIMEOUT_S,
    )
    if result.returncode != 0:
        audio.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg could not extract the audio track: {_tail(result.stderr)}")

    if not chunk_for_cloud:
        return [AudioChunk(path=audio, offset_ms=0)]
    return split_wav(audio, work_dir, CHUNK_SECONDS)


def compress_audio(wav_path: Path, out_path: Path) -> Path:
    """Write ``wav_path`` as FLAC in a Matroska file (``.mka``), which INPUT_GUARD accepts."""
    result = _run(
        [
            FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            *INPUT_GUARD, "-i", str(wav_path),
            "-map", "0:a:0", "-map_metadata", "-1", "-c:a", "flac", "-f", "matroska",
            str(out_path),
        ],
        timeout=FFMPEG_TIMEOUT_S,
    )
    if result.returncode != 0:
        out_path.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg could not compress the audio: {_tail(result.stderr)}")
    return out_path


def split_wav(wav_path: Path, out_dir: Path, chunk_seconds: int) -> list[AudioChunk]:
    """Cut a PCM WAV into ``chunk_NNN.wav`` files of ``chunk_seconds`` (the last one shorter).

    Chunks left in ``out_dir`` by an earlier attempt are deleted first. If the audio already fits
    in one chunk, the file itself is returned as the only chunk.
    """
    wav_path = Path(wav_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{CHUNK_PREFIX}*.wav"):
        if old.resolve() != wav_path.resolve():
            old.unlink()

    with wave.open(str(wav_path), "rb") as src:
        params = src.getparams()
        rate = src.getframerate()
        total = src.getnframes()
        per_chunk = chunk_seconds * rate
        if total <= per_chunk:
            return [AudioChunk(path=wav_path, offset_ms=0)]

        chunks: list[AudioChunk] = []
        for index, start in enumerate(range(0, total, per_chunk)):
            path = out_dir / f"{CHUNK_PREFIX}{index:03d}.wav"
            with wave.open(str(path), "wb") as dst:
                dst.setparams(params)  # frame count in the header is fixed on close
                dst.writeframes(src.readframes(per_chunk))
            chunks.append(AudioChunk(path=path, offset_ms=start * 1000 // rate))
    return chunks


def _run(cmd: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"{cmd[0]} not found on PATH: install FFmpeg") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{cmd[0]} did not finish within {timeout} s") from exc


def _tail(stderr: str, lines: int = 3) -> str:
    text = " | ".join(stderr.strip().splitlines()[-lines:])
    return text[:500] or "no error output"
