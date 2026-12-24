"""Local-mode accuracy and speed benchmark (WBS-6.3, NFR-07, NFR-14). Owner: Furkan.

Runs the real pipeline — extract_audio → transcribe → diarize → assign_speakers — on a few
meetings and reports WER (jiwer) and DER (pyannote.metrics) against reference annotations, the
speaker attribution of the aligned transcript, CPU time, the real-time factor (processing time /
audio length) and the process's peak memory; on a GPU also the card's memory.
Targets (NFR-14): WER ≤ 25 %, DER ≤ 30 %.
Both models are loaded and warmed up on a short clip first; that time is reported on its own.

Setup (once):
    pip install -e ".[local,bench]"
    .env: INFERENCE_MODE=local, LOCAL_WHISPER_MODEL=small, HF_TOKEN=… (pyannote licence accepted)

Data: a small AMI subset, e.g. a few meetings from the AMI test set (ES2004a, IS1009a, …):
    audio  — {ID}.Mix-Headset.wav from the AMI corpus mirror
             (groups.inf.ed.ac.uk/ami/AMICorpusMirror/amicorpus/{ID}/audio/)
    words  — {ID}.{A,B,C,D}.words.xml from the AMI manual annotations (ami_public_manual_1.6.2)
    rttm   — {ID}.rttm from github.com/pyannote/AMI-diarization-setup (only_words/rttms/test/)
    uem    — {ID}.uem from the same repository (uems/test/): the annotated part of the meeting

Manifest (JSON list; paths relative to the manifest file):
    [{"id": "ES2004a", "audio": "ES2004a.Mix-Headset.wav",
      "reference_words": ["words/ES2004a.A.words.xml", "words/ES2004a.B.words.xml", ...],
      "reference_rttm": "ES2004a.rttm", "reference_uem": "ES2004a.uem", "num_speakers": 4}]
    "reference_text": "x.txt" (plain text) may replace "reference_words", but cannot be cropped.

Run:
    python scripts/benchmark.py data/ami/manifest.json --max-seconds 600 \
        --out-json bench.json --out-md bench.md

``--max-seconds`` scores only the first N seconds of each meeting (CPU limits): the audio is
cut, the reference words are kept by start time, and DER is scored inside [0, N] only
(intersected with the UEM when one is given, as in the standard AMI evaluation).
``num_speakers`` from the manifest is passed to pyannote as an oracle hint;
``--no-speaker-hint`` lets pyannote estimate the number instead (the realistic case).
DER uses pyannote.metrics with a forgiveness collar (``--collar``, default 0.25 s) and
overlapping speech scored (``skip_overlap=False``).
WER is reported twice. "WER" uses a simplified normalisation inspired by Whisper's English text
normaliser (it is not ``EnglishTextNormalizer`` itself): lower case, no punctuation, fillers
um/uh/hmm/mm/mhm/mmm removed, gonna/wanna/gotta spelled out, AMI acronyms (T_V_) joined.
"WER strict" only lower-cases and drops punctuation. The NFR-14 verdict uses "WER".
"""

import argparse
import json
import math
import os
import platform
import re
import sys
import threading
import time
import wave
import xml.etree.ElementTree as ET
from array import array
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any, Self

from app.core.config import Settings, get_settings
from app.pipeline import diarize as dz
from app.pipeline import transcribe as tr
from app.pipeline.align import assign_speakers
from app.pipeline.diarize import diarize
from app.pipeline.preprocess import extract_audio
from app.pipeline.transcribe import transcribe
from app.pipeline.types import AudioChunk, RawSegment, SpeakerTurn

TARGET_WER = 0.25  # NFR-14
TARGET_DER = 0.30  # NFR-14
PACKAGES = (
    "faster-whisper", "ctranslate2", "pyannote.audio", "torch", "jiwer", "pyannote.metrics",
)
_INSTALL_HINT = 'benchmark tools missing: pip install -e ".[bench]"'
FILLERS = frozenset({"hmm", "mm", "mhm", "mmm", "uh", "um"})  # Whisper's normaliser drops these
WER_NORMALISER = (
    "simplified, inspired by Whisper's English normaliser (not EnglishTextNormalizer): "
    "fillers removed, gonna/wanna/gotta spelled out, acronyms joined"
)
HINT_ORACLE = "oracle (num_speakers from the manifest)"
HINT_NONE = "none (pyannote estimates the number of speakers)"
WARMUP_SECONDS = 5
SPELLING_VARIANTS = {"gonna": "going to", "wanna": "want to", "gotta": "got to"}


# --------------------------------------------------------------------------- manifest


@dataclass
class BenchItem:
    id: str
    audio: Path
    reference_text: Path | None = None
    reference_words: list[Path] = field(default_factory=list)
    reference_rttm: Path | None = None
    reference_uem: Path | None = None
    num_speakers: int | None = None


@dataclass
class ItemResult:
    id: str
    audio_s: float
    wer: float | None
    der: float | None
    stt_s: float
    diar_s: float | None
    wer_strict: float | None = None
    attribution_correct: int | None = None  # words given to the speaker who said them
    attribution_words: int | None = None  # words said where the reference has a speaker

    @property
    def attribution(self) -> float | None:
        if not self.attribution_words or self.attribution_correct is None:
            return None
        return self.attribution_correct / self.attribution_words


def load_manifest(path: Path) -> list[BenchItem]:
    base = Path(path).parent
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise TypeError("manifest must be a JSON list of meetings")

    def resolve(p: str) -> Path:
        return Path(p) if Path(p).is_absolute() else base / p

    items: list[BenchItem] = []
    for n, entry in enumerate(data, start=1):
        if not entry.get("id") or not entry.get("audio"):
            raise ValueError(f"manifest entry {n}: 'id' and 'audio' are required")
        if bool(entry.get("reference_text")) == bool(entry.get("reference_words")):
            raise ValueError(
                f"manifest entry {n}: give exactly one of 'reference_text', 'reference_words'"
            )
        items.append(
            BenchItem(
                id=str(entry["id"]),
                audio=resolve(entry["audio"]),
                reference_text=resolve(entry["reference_text"])
                if entry.get("reference_text") else None,
                reference_words=[resolve(p) for p in entry.get("reference_words") or []],
                reference_rttm=resolve(entry["reference_rttm"])
                if entry.get("reference_rttm") else None,
                reference_uem=resolve(entry["reference_uem"])
                if entry.get("reference_uem") else None,
                num_speakers=entry.get("num_speakers"),
            )
        )
    return items


# --------------------------------------------------------------------------- references


def normalize_text(text: str) -> str:
    """Lower case, punctuation and hyphens to spaces, apostrophes inside words kept."""
    cleaned = re.sub(r"[^\w' ]+", " ", text.lower().replace("-", " "))
    words = (w.strip("'") for w in cleaned.split())
    return " ".join(w for w in words if w)


def standardize_text(text: str) -> str:
    """``normalize_text`` plus filler removal, spelled-out contractions and joined acronyms."""
    text = re.sub(r"\b((?:[a-z]_)+)", lambda m: m.group(1).replace("_", ""), normalize_text(text))
    words: list[str] = []
    for word in text.split():
        if word not in FILLERS:
            words.extend(SPELLING_VARIANTS.get(word, word).split())
    return " ".join(words)


def read_ami_words(paths: list[Path], max_seconds: float | None = None) -> str:
    """Merge AMI ``*.words.xml`` files (one per speaker) into one text in time order."""
    words: list[tuple[float, int, int, str]] = []
    for file_index, path in enumerate(paths):
        last_start = 0.0
        for order, element in enumerate(ET.parse(path).getroot().iter("w")):
            text = (element.text or "").strip()
            if element.get("punc") == "true" or not text:
                continue
            start_attr = element.get("starttime")
            start = float(start_attr) if start_attr else last_start  # a few words lack times
            last_start = start
            if max_seconds is not None and start >= max_seconds:
                continue
            words.append((start, file_index, order, text))
    words.sort()
    return " ".join(w[3] for w in words)


def read_reference(item: BenchItem, max_seconds: float | None) -> str:
    if item.reference_words:
        return read_ami_words(item.reference_words, max_seconds)
    if max_seconds is not None:
        raise ValueError(f"{item.id}: --max-seconds needs timed 'reference_words', not text")
    assert item.reference_text is not None
    return item.reference_text.read_text(encoding="utf-8")


def read_rttm(path: Path, max_seconds: float | None = None) -> list[SpeakerTurn]:
    """``SPEAKER <file> <chan> <start> <duration> <NA> <NA> <label> …`` lines → turns."""
    turns: list[SpeakerTurn] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) < 8 or fields[0] != "SPEAKER":
            continue
        start = float(fields[3])
        end = start + float(fields[4])
        if max_seconds is not None:
            if start >= max_seconds:
                continue
            end = min(end, max_seconds)
        start_ms, end_ms = round(start * 1000), round(end * 1000)
        if end_ms > start_ms:
            turns.append(SpeakerTurn(start_ms=start_ms, end_ms=end_ms, label=fields[7]))
    return sorted(turns, key=lambda t: (t.start_ms, t.end_ms))


def read_uem(path: Path, file_id: str | None = None) -> list[tuple[float, float]]:
    """``<file> <channel> <start> <end>`` lines → scored regions in seconds.

    With ``file_id``, only that meeting's lines (one UEM file may cover a whole test set).
    """
    regions: list[tuple[float, float]] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) >= 4 and (file_id is None or fields[0] == file_id):
            regions.append((float(fields[2]), float(fields[3])))
    if file_id is not None and not regions:
        raise ValueError(f"{path}: no UEM region for {file_id}")
    return regions


# --------------------------------------------------------------------------- audio


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def tone_wav(path: Path, seconds: float, rate: int = 16_000) -> Path:
    """A short 220 Hz tone: enough to load and warm up both models."""
    step = 2 * math.pi * 220 / rate
    samples = array("h", (int(8000 * math.sin(step * i)) for i in range(int(seconds * rate))))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return path


def crop_wav(src: Path, dst: Path, max_seconds: float) -> Path:
    """First ``max_seconds`` of a WAV; the source itself if it is not longer."""
    with wave.open(str(src), "rb") as reader:
        keep = int(max_seconds * reader.getframerate())
        if reader.getnframes() <= keep:
            return src
        with wave.open(str(dst), "wb") as writer:
            writer.setparams(reader.getparams())
            writer.writeframes(reader.readframes(keep))
    return dst


# --------------------------------------------------------------------------- metrics


def word_error_rate(
    references: list[str], hypotheses: list[str], *, standard: bool = False
) -> float:
    """Corpus-level WER (total errors / total reference words); ``standard`` → standardize_text."""
    try:
        import jiwer
    except ImportError as exc:
        raise RuntimeError(_INSTALL_HINT) from exc
    clean = standardize_text if standard else normalize_text
    refs = [clean(r) for r in references]
    hyps = [clean(h) for h in hypotheses]
    if not refs or not all(refs):
        raise ValueError("every reference transcript must contain words")
    return float(jiwer.wer(refs, hyps))


def make_der_metric(collar: float) -> Any:
    """A pyannote DER metric; it also accumulates a total over all items (``abs(metric)``)."""
    try:
        from pyannote.metrics.diarization import DiarizationErrorRate
    except ImportError as exc:
        raise RuntimeError(_INSTALL_HINT) from exc
    return DiarizationErrorRate(collar=collar, skip_overlap=False)


def der(
    metric: Any,
    reference: list[SpeakerTurn],
    hypothesis: list[SpeakerTurn],
    uem_seconds: float,
    uem_regions: list[tuple[float, float]] | None = None,
) -> float:
    """DER of one item, scored inside [0, uem_seconds] (and inside ``uem_regions`` if given).

    Labels need not match: pyannote finds the best speaker mapping.
    """
    from pyannote.core import Segment, Timeline

    regions = uem_regions if uem_regions is not None else [(0.0, uem_seconds)]
    clipped = [
        Segment(max(start, 0.0), min(end, uem_seconds))
        for start, end in regions
        if min(end, uem_seconds) > max(start, 0.0)
    ]
    if not clipped:
        raise ValueError("the UEM has no region inside the scored audio")
    return float(
        metric(_annotation(reference), _annotation(hypothesis), uem=Timeline(clipped))
    )


def speaker_attribution(
    segments: list[RawSegment], reference: list[SpeakerTurn]
) -> tuple[int, int]:
    """(words given to the right speaker, words scored) for an aligned transcript.

    Each segment's true speaker is the reference speaker who talks most during it; segments
    where nobody talks in the reference are not scored. Our "Speaker N" labels are matched to
    the reference speakers one-to-one, choosing the mapping with the most shared time.
    """
    try:
        from pyannote.metrics.diarization import DiarizationErrorRate
    except ImportError as exc:
        raise RuntimeError(_INSTALL_HINT) from exc

    labelled = [
        SpeakerTurn(start_ms=s.start_ms, end_ms=s.end_ms, label=s.speaker)
        for s in segments
        if s.speaker and s.end_ms > s.start_ms
    ]
    mapping = (
        DiarizationErrorRate().optimal_mapping(_annotation(reference), _annotation(labelled))
        if labelled else {}
    )
    correct = scored = 0
    for segment in segments:
        talk: dict[str, int] = {}
        for turn in reference:
            shared = min(segment.end_ms, turn.end_ms) - max(segment.start_ms, turn.start_ms)
            if shared > 0:
                talk[turn.label] = talk.get(turn.label, 0) + shared
        if not talk:
            continue
        words = len(normalize_text(segment.text).split())
        scored += words
        if segment.speaker and mapping.get(segment.speaker) == max(talk, key=talk.__getitem__):
            correct += words
    return correct, scored


def _annotation(turns: list[SpeakerTurn]) -> Any:
    from pyannote.core import Annotation, Segment

    annotation = Annotation()
    for index, turn in enumerate(turns):
        annotation[Segment(turn.start_ms / 1000, turn.end_ms / 1000), str(index)] = turn.label
    return annotation


# --------------------------------------------------------------------------- run


def run_item(
    item: BenchItem,
    work_dir: Path,
    *,
    max_seconds: float | None,
    diarization: bool,
    der_metric: Any,
    speaker_hint: bool = True,
) -> tuple[ItemResult, str, str]:
    """Benchmark one meeting; returns the result plus reference and hypothesis text."""
    item_dir = work_dir / re.sub(r"[^\w.-]", "_", item.id)
    audio = extract_audio(item.audio, item_dir, chunk_for_cloud=False)[0].path
    if max_seconds is not None:
        audio = crop_wav(audio, item_dir / "clip.wav", max_seconds)
    audio_s = wav_seconds(audio)
    reference = read_reference(item, max_seconds)

    started = time.perf_counter()
    segments = transcribe([AudioChunk(path=audio, offset_ms=0)])
    stt_s = time.perf_counter() - started
    hypothesis = " ".join(s.text for s in segments)

    der_value: float | None = None
    diar_s: float | None = None
    attribution: tuple[int, int] | None = None
    if diarization:
        started = time.perf_counter()
        turns = diarize(audio, item.num_speakers if speaker_hint else None)
        diar_s = time.perf_counter() - started
        if item.reference_rttm is not None and der_metric is not None:
            reference_turns = read_rttm(item.reference_rttm, max_seconds)
            regions = read_uem(item.reference_uem, item.id) if item.reference_uem else None
            der_value = der(
                der_metric, reference_turns, turns, uem_seconds=audio_s, uem_regions=regions
            )
            attribution = speaker_attribution(assign_speakers(segments, turns), reference_turns)

    result = ItemResult(
        id=item.id,
        audio_s=audio_s,
        wer=word_error_rate([reference], [hypothesis], standard=True),
        der=der_value,
        stt_s=stt_s,
        diar_s=diar_s,
        wer_strict=word_error_rate([reference], [hypothesis]),
        attribution_correct=attribution[0] if attribution else None,
        attribution_words=attribution[1] if attribution else None,
    )
    return result, reference, hypothesis


def warm_up(work_dir: Path, *, diarization: bool) -> dict[str, float]:
    """Load and warm up the models on a short clip, so item timings exclude loading."""
    clip = tone_wav(Path(work_dir) / "warmup.wav", WARMUP_SECONDS)
    started = time.perf_counter()
    transcribe([AudioChunk(path=clip, offset_ms=0)])
    load = {"stt": time.perf_counter() - started}
    if diarization:
        started = time.perf_counter()
        diarize(clip, 1)
        load["diarization"] = time.perf_counter() - started
    return load


def platform_label(system: str, version: str, default: str) -> str:
    """``platform.platform()`` calls Windows 11 "Windows-10"; build 22000+ is Windows 11."""
    parts = version.split(".")
    if system == "Windows" and len(parts) >= 3 and parts[0] == "10" and parts[2].isdigit():
        build = int(parts[2])
        return f"Windows {11 if build >= 22000 else 10} (build {build})"
    return default


def peak_memory_mb() -> float | None:
    """Peak resident memory of this process so far (MiB); ``None`` where not measurable."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = [  # PROCESS_MEMORY_COUNTERS
                ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.K32GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD,
        ]
        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        if not kernel32.K32GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            return None
        return counters.PeakWorkingSetSize / 2**20
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # KiB on Linux, bytes on macOS
    return peak / 2**20 if sys.platform == "darwin" else peak / 1024


def _gpu_used_mb() -> float:
    import torch

    free, total = torch.cuda.mem_get_info()
    return (total - free) / 2**20


def _gpu_name() -> str | None:
    try:
        import torch
    except ImportError:
        return None
    return torch.cuda.get_device_name() if torch.cuda.is_available() else None


class GpuMemory:
    """Memory in use on the whole card (MiB) before and at its highest inside the ``with`` block.

    The whole card, because Windows does not report it per process and faster-whisper allocates
    outside PyTorch: close other GPU programs, and read ``peak - before`` as the pipeline's share.
    ``read=None`` (no GPU used) measures nothing.
    """

    def __init__(self, read: Callable[[], float] | None, every_s: float = 0.1) -> None:
        self._read, self._every_s = read, every_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self.before_mb: float | None = None
        self.peak_mb: float | None = None

    def __enter__(self) -> Self:
        if self._read is not None:
            self.before_mb = self.peak_mb = self._read()
            self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._read is not None:
            self._stop.set()
            self._thread.join()

    def _watch(self) -> None:
        assert self._read is not None
        while not self._stop.wait(self._every_s):
            self.peak_mb = max(self.peak_mb or 0.0, self._read())


def uses_gpu(settings: Settings) -> bool:
    return settings.inference_mode == "local" and "cuda" in (
        settings.local_whisper_device, settings.diarization_device,
    )


def gpu_memory_reader(settings: Settings) -> Callable[[], float] | None:
    return _gpu_used_mb if uses_gpu(settings) and _gpu_name() else None


def environment_info(settings: Settings) -> dict[str, Any]:
    """What was measured on: for the Test Spec results table."""
    packages: dict[str, str] = {}
    for name in PACKAGES:
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = "n/a"
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform_label(platform.system(), platform.version(), platform.platform()),
        "processor": platform.processor() or platform.machine(),
        "cpu_count": os.cpu_count(),
        "inference_mode": settings.inference_mode,
        "local_whisper_model": settings.local_whisper_model,
        "whisper_settings": (
            f"{settings.local_whisper_device}, "
            f"{tr.LOCAL_COMPUTE_TYPE[settings.local_whisper_device]}, beam {tr.LOCAL_BEAM_SIZE}, "
            f"careful VAD filter, no context, language {tr.STT_LANGUAGE}"
        ),
        "diarization_model": dz.DIARIZATION_MODEL,
        "diarization_device": settings.diarization_device,
        "gpu": _gpu_name() if uses_gpu(settings) else None,
        "wer_normaliser": WER_NORMALISER,
        "packages": packages,
    }


# --------------------------------------------------------------------------- report


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f} %"


def _secs(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def _rtf(seconds: float | None, audio_s: float) -> str:
    return "—" if seconds is None or audio_s <= 0 else f"{seconds / audio_s:.2f}"


def format_markdown(
    results: list[ItemResult],
    *,
    total_wer: float | None,
    total_der: float | None,
    env: dict[str, Any],
    total_wer_strict: float | None = None,
) -> str:
    lines = [
        (
            "| Meeting | Audio (min) | WER | WER strict | DER | Speaker attribution "
            "| STT time (s) | STT RTF | Diarization time (s) | Diarization RTF |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        lines.append(
            f"| {r.id} | {r.audio_s / 60:.1f} | {_pct(r.wer)} | {_pct(r.wer_strict)} "
            f"| {_pct(r.der)} | {_pct(r.attribution)} "
            f"| {_secs(r.stt_s)} | {_rtf(r.stt_s, r.audio_s)} "
            f"| {_secs(r.diar_s)} | {_rtf(r.diar_s, r.audio_s)} |"
        )

    audio_total = sum(r.audio_s for r in results)
    stt_total = sum(r.stt_s for r in results)
    diarized = [r for r in results if r.diar_s is not None]
    diar_total = sum(r.diar_s or 0.0 for r in diarized) if diarized else None
    diar_audio = sum(r.audio_s for r in diarized)
    lines.append(
        f"| **Total** | {audio_total / 60:.1f} | {_pct(total_wer)} | {_pct(total_wer_strict)} "
        f"| {_pct(total_der)} | {_pct(total_attribution(results))} "
        f"| {_secs(stt_total)} | {_rtf(stt_total, audio_total)} "
        f"| {_secs(diar_total)} | {_rtf(diar_total, diar_audio)} |"
    )

    def verdict(value: float | None, target: float) -> str:
        if value is None:
            return "not measured"
        return "met" if value <= target else "NOT met"

    lines += [
        "",
        (
            f"Targets (NFR-14): WER ≤ 25 % — {verdict(total_wer, TARGET_WER)}; "
            f"DER ≤ 30 % — {verdict(total_der, TARGET_DER)}."
        ),
        "Totals are corpus-level (all errors / all reference words or time), not averages.",
        (
            "WER: simplified ASR normalisation inspired by Whisper's English normaliser "
            "(fillers um/uh/hmm/mm/mhm/mmm removed, gonna → going to, acronyms joined); "
            "WER strict: lower case and punctuation only."
        ),
        (
            "Speaker attribution: share of transcript words, after alignment, given to the "
            "speaker who said them (best one-to-one label mapping); speech-free parts not scored."
        ),
        "RTF = processing time / audio length; below 1 is faster than real time.",
        "",
        "Settings:",
    ]
    for key, value in env.items():
        if isinstance(value, dict):
            value = ", ".join(f"{k} {v}" for k, v in value.items())
        elif isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        lines.append(f"- {key}: {value}")
    return "\n".join(lines) + "\n"


def total_attribution(results: list[ItemResult]) -> float | None:
    """Corpus-level speaker attribution: all correct words / all scored words."""
    scored = [r for r in results if r.attribution_words]
    if not scored:
        return None
    return sum(r.attribution_correct or 0 for r in scored) / sum(
        r.attribution_words or 0 for r in scored
    )


def _round(value: float | None) -> float | None:
    return None if value is None else round(value)


def print_report(report: str) -> None:
    """Print to the console; characters it cannot show (e.g. "≤" on cp1254) become "?"."""
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    sys.stdout.write(report.encode(encoding, errors="replace").decode(encoding))
    sys.stdout.write("\n")


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local-mode WER/DER benchmark (WBS-6.3).")
    parser.add_argument("manifest", type=Path, help="JSON list of meetings (see module docs)")
    parser.add_argument("--work-dir", type=Path, default=Path("tmp") / "benchmark")
    parser.add_argument("--max-seconds", type=float, default=None,
                        help="score only the first N seconds of each meeting")
    parser.add_argument("--collar", type=float, default=0.25,
                        help="DER forgiveness collar around reference boundaries, in seconds")
    parser.add_argument("--no-diarization", action="store_true", help="WER only")
    parser.add_argument("--no-speaker-hint", action="store_true",
                        help="do not pass num_speakers to pyannote: it estimates the number")
    parser.add_argument("--out-json", type=Path, default=None)
    parser.add_argument("--out-md", type=Path, default=None)
    parser.add_argument("--allow-stub", action="store_true",
                        help="run in stub mode to test the harness (results are meaningless)")
    args = parser.parse_args(argv)

    settings = get_settings()
    stub_ok = args.allow_stub and settings.inference_mode == "stub"
    if settings.inference_mode != "local" and not stub_ok:
        print(
            f"benchmark needs INFERENCE_MODE=local (current: {settings.inference_mode})",
            file=sys.stderr,
        )
        return 2

    items = load_manifest(args.manifest)
    diarization = not args.no_diarization
    der_metric = (
        make_der_metric(args.collar)
        if diarization and any(i.reference_rttm for i in items) else None
    )

    with GpuMemory(gpu_memory_reader(settings)) as gpu:
        return _run(args, settings, items, diarization, der_metric, gpu)


def _run(
    args: argparse.Namespace,
    settings: Settings,
    items: list[BenchItem],
    diarization: bool,
    der_metric: Any,
    gpu: GpuMemory,
) -> int:
    print("loading and warming up the models ...", file=sys.stderr, flush=True)
    model_load = warm_up(args.work_dir, diarization=diarization)

    results: list[ItemResult] = []
    references: list[str] = []
    hypotheses: list[str] = []
    for n, item in enumerate(items, start=1):
        print(f"[{n}/{len(items)}] {item.id} ...", file=sys.stderr, flush=True)
        result, reference, hypothesis = run_item(
            item, args.work_dir, max_seconds=args.max_seconds,
            diarization=diarization, der_metric=der_metric,
            speaker_hint=not args.no_speaker_hint,
        )
        results.append(result)
        references.append(reference)
        hypotheses.append(hypothesis)

    total_wer = word_error_rate(references, hypotheses, standard=True) if references else None
    total_wer_strict = word_error_rate(references, hypotheses) if references else None
    scored_der = der_metric is not None and any(r.der is not None for r in results)
    total_der = float(abs(der_metric)) if scored_der else None

    env = environment_info(settings) | {
        "meetings": [item.id for item in items],
        "max_seconds": args.max_seconds,
        "speaker_hint": HINT_NONE if args.no_speaker_hint else HINT_ORACLE,
        "collar_s": args.collar,
        "skip_overlap": False,
        "model_load_s": {name: round(seconds, 1) for name, seconds in model_load.items()},
        "peak_memory_mb": _round(peak_memory_mb()),
        "gpu_memory_before_mb": _round(gpu.before_mb),
        "gpu_memory_peak_mb": _round(gpu.peak_mb),
    }
    report = format_markdown(
        results, total_wer=total_wer, total_der=total_der, env=env,
        total_wer_strict=total_wer_strict,
    )
    # Files first (UTF-8), so a console problem can never lose a long run's results.
    if args.out_md:
        args.out_md.write_text(report, encoding="utf-8")
    if args.out_json:
        payload = {
            "environment": env,
            "items": [asdict(r) | {"attribution": r.attribution} for r in results],
            "total_wer": total_wer,
            "total_wer_strict": total_wer_strict,
            "total_der": total_der,
            "total_attribution": total_attribution(results),
        }
        args.out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
