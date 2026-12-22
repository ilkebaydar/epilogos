"""WBS-6.3: benchmark helpers (scripts/benchmark.py) — WER, DER, reference readers, report.

jiwer and pyannote.metrics are benchmark-only tools: tests that need them are skipped when they
are not installed. The end-to-end run uses stub mode, so no model or network is needed.
"""

import io
import json
import shutil
import sys
import time
import wave
from pathlib import Path

import pytest

from app.core.config import Settings
from app.pipeline import diarize as dz
from app.pipeline import transcribe as tr
from app.pipeline.types import RawSegment, SpeakerTurn
from scripts import benchmark as bm

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _silence(path: Path, seconds: float, rate: int = 16_000) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))
    return path


def _turn(start_ms: int, end_ms: int, label: str) -> SpeakerTurn:
    return SpeakerTurn(start_ms=start_ms, end_ms=end_ms, label=label)


def _words_xml(path: Path, words: list[tuple[float, float, str] | str]) -> Path:
    """AMI NXT words file. A plain str entry is a punctuation token."""
    lines = [
        '<?xml version="1.0" encoding="ISO-8859-1" standalone="yes"?>',
        '<nite:root nite:id="X.words" xmlns:nite="http://nite.sourceforge.net/">',
    ]
    t = 0.0
    for i, w in enumerate(words):
        if isinstance(w, str):
            lines.append(f'<w nite:id="w{i}" starttime="{t}" endtime="{t}" punc="true">{w}</w>')
        else:
            t = w[0]
            lines.append(f'<w nite:id="w{i}" starttime="{w[0]}" endtime="{w[1]}">{w[2]}</w>')
    lines.append('<vocalsound nite:id="v1" starttime="1.0" endtime="1.5" type="laugh"/>')
    lines.append('<disfmarker nite:id="d1" starttime="2.0" endtime="2.1"/>')
    lines.append("</nite:root>")
    path.write_text("\n".join(lines), encoding="iso-8859-1")
    return path


# --------------------------------------------------------------------------- text and references


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Hello, World!", "hello world"),
        ("  We'll   ship   it.  ", "we'll ship it"),
        ("Mm-hmm. Okay?", "mm hmm okay"),
        ("", ""),
    ],
)
def test_normalize_text(raw: str, expected: str) -> None:
    assert bm.normalize_text(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Um, so we're gonna buy a T_V_ uh mm-hmm.", "so we're going to buy a tv"),
        ("I wanna, hmm, mhm, I gotta go.", "i want to i got to go"),
        ("Yeah okay.", "yeah okay"),  # real words are kept
    ],
)
def test_standardize_text_removes_fillers_and_spelling_variants(raw: str, expected: str) -> None:
    assert bm.standardize_text(raw) == expected


def test_read_ami_words_merges_speakers_in_time_order(tmp_path: Path) -> None:
    a = _words_xml(tmp_path / "M.A.words.xml", [(0.0, 0.4, "Okay"), ".", (2.0, 2.3, "next")])
    b = _words_xml(tmp_path / "M.B.words.xml", [(1.0, 1.2, "yes"), (3.0, 3.4, "done"), "?"])

    assert bm.read_ami_words([a, b]) == "Okay yes next done"


def test_read_ami_words_crops_by_start_time(tmp_path: Path) -> None:
    a = _words_xml(tmp_path / "M.A.words.xml", [(0.0, 0.4, "one"), (5.0, 5.4, "two")])
    assert bm.read_ami_words([a], max_seconds=5.0) == "one"


def test_read_rttm_and_crop(tmp_path: Path) -> None:
    rttm = tmp_path / "m.rttm"
    rttm.write_text(
        "SPEAKER m 1 0.00 4.00 <NA> <NA> spk_a <NA> <NA>\n"
        "SPEAKER m 1 4.00 5.50 <NA> <NA> spk_b <NA> <NA>\n"
        "\n"
        "SPEAKER m 1 12.00 1.00 <NA> <NA> spk_a <NA> <NA>\n",
        encoding="utf-8",
    )

    assert bm.read_rttm(rttm) == [
        _turn(0, 4000, "spk_a"), _turn(4000, 9500, "spk_b"), _turn(12_000, 13_000, "spk_a")
    ]
    assert bm.read_rttm(rttm, max_seconds=6.0) == [
        _turn(0, 4000, "spk_a"), _turn(4000, 6000, "spk_b")  # spk_b clipped at the crop
    ]


def test_read_uem(tmp_path: Path) -> None:
    uem = tmp_path / "m.uem"
    uem.write_text("m 1 5.120 1049.300\n\nm 1 1100.0 1200.0\n", encoding="utf-8")
    assert bm.read_uem(uem) == [(5.12, 1049.3), (1100.0, 1200.0)]


def test_read_uem_keeps_only_the_given_meeting(tmp_path: Path) -> None:
    # The official AMI UEM is one file for the whole test set.
    uem = tmp_path / "all.uem"
    uem.write_text("ES2004a 1 5.12 1049.3\nIS1009a 1 0.0 838.8\nES2004a 1 1100 1200\n")
    assert bm.read_uem(uem, "ES2004a") == [(5.12, 1049.3), (1100.0, 1200.0)]
    with pytest.raises(ValueError, match="TS3003a"):
        bm.read_uem(uem, "TS3003a")


def test_crop_wav(tmp_path: Path) -> None:
    src = _silence(tmp_path / "long.wav", 10.0)
    dst = bm.crop_wav(src, tmp_path / "clip.wav", 2.5)
    assert bm.wav_seconds(dst) == 2.5
    assert bm.crop_wav(src, tmp_path / "all.wav", 60.0) == src  # shorter than the crop: unchanged


# --------------------------------------------------------------------------- manifest


def test_load_manifest_resolves_paths_relative_to_it(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    manifest = tmp_path / "data" / "manifest.json"
    elsewhere = tmp_path / "elsewhere" / "short.wav"  # absolute on every OS
    manifest.write_text(
        json.dumps(
            [
                {
                    "id": "ES2004a",
                    "audio": "ES2004a.Mix-Headset.wav",
                    "reference_words": ["words/ES2004a.A.words.xml"],
                    "reference_rttm": "ES2004a.rttm",
                    "num_speakers": 4,
                },
                {"id": "short", "audio": str(elsewhere), "reference_text": "short.txt"},
            ]
        ),
        encoding="utf-8",
    )

    first, second = bm.load_manifest(manifest)

    data = tmp_path / "data"
    assert first.audio == data / "ES2004a.Mix-Headset.wav"
    assert first.reference_words == [data / "words" / "ES2004a.A.words.xml"]
    assert first.reference_rttm == data / "ES2004a.rttm"
    assert first.num_speakers == 4
    assert second.audio == elsewhere
    assert second.reference_text == data / "short.txt"
    assert second.reference_rttm is None and second.num_speakers is None


@pytest.mark.parametrize(
    "entry",
    [
        {"audio": "a.wav", "reference_text": "a.txt"},  # no id
        {"id": "a", "audio": "a.wav"},  # no reference transcript
        {"id": "a", "audio": "a.wav", "reference_text": "a.txt", "reference_words": ["a.xml"]},
    ],
)
def test_load_manifest_rejects_bad_entries(tmp_path: Path, entry: dict) -> None:
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps([entry]), encoding="utf-8")
    with pytest.raises(ValueError):
        bm.load_manifest(manifest)


# --------------------------------------------------------------------------- metrics


def test_word_error_rate() -> None:
    pytest.importorskip("jiwer")
    assert bm.word_error_rate(["Hello, world."], ["hello world"]) == 0.0
    assert bm.word_error_rate(["a b c d"], ["a x c d"]) == 0.25
    # corpus level: 1 error over 5 reference words, not the mean of per-item rates
    assert bm.word_error_rate(["a b c d", "e"], ["a b c d", "f"]) == pytest.approx(0.2)


def test_word_error_rate_standard_normalisation() -> None:
    pytest.importorskip("jiwer")
    ref, hyp = ["Um, I'm gonna go."], ["I'm going to go"]
    assert bm.word_error_rate(ref, hyp, standard=True) == 0.0
    assert bm.word_error_rate(ref, hyp) > 0.0  # strict keeps "um" and "gonna"


def test_word_error_rate_needs_reference_words() -> None:
    pytest.importorskip("jiwer")
    with pytest.raises(ValueError):
        bm.word_error_rate([" .. "], ["anything"])


def test_der_is_label_invariant_and_accumulates() -> None:
    pytest.importorskip("pyannote.metrics")
    metric = bm.make_der_metric(collar=0.0)
    ref = [_turn(0, 4000, "a"), _turn(4000, 8000, "b")]
    renamed = [_turn(0, 4000, "Speaker 2"), _turn(4000, 8000, "Speaker 1")]
    one_speaker = [_turn(0, 8000, "Speaker 1")]

    assert bm.der(metric, ref, renamed, uem_seconds=8.0) == 0.0
    assert bm.der(metric, ref, one_speaker, uem_seconds=8.0) == pytest.approx(0.5)
    assert abs(metric) == pytest.approx(0.25)  # total over both items: 4 s wrong of 16 s


def test_der_only_scores_inside_the_uem() -> None:
    pytest.importorskip("pyannote.metrics")
    metric = bm.make_der_metric(collar=0.0)
    ref = [_turn(0, 4000, "a"), _turn(4000, 8000, "b")]
    hyp = [_turn(0, 4000, "x"), _turn(4000, 8000, "x")]
    assert bm.der(metric, ref, hyp, uem_seconds=4.0) == 0.0


def test_der_scores_only_inside_uem_regions_clipped_to_the_audio() -> None:
    pytest.importorskip("pyannote.metrics")
    metric = bm.make_der_metric(collar=0.0)
    ref = [_turn(2000, 6000, "a")]
    hyp = [_turn(0, 6000, "x")]  # 0-2 s is a false alarm, but outside the annotated region
    assert bm.der(metric, ref, hyp, uem_seconds=6.0, uem_regions=[(2.0, 60.0)]) == 0.0
    assert bm.der(metric, ref, hyp, uem_seconds=6.0) == pytest.approx(0.5)


def test_load_manifest_reads_optional_uem(tmp_path: Path) -> None:
    manifest = tmp_path / "m.json"
    manifest.write_text(
        json.dumps([{"id": "a", "audio": "a.wav", "reference_text": "a.txt",
                     "reference_uem": "a.uem"}]),
        encoding="utf-8",
    )
    assert bm.load_manifest(manifest)[0].reference_uem == tmp_path / "a.uem"


# --------------------------------------------------------------------------- speaker attribution


def _seg(start_s: float, end_s: float, text: str, speaker: str | None) -> RawSegment:
    return RawSegment(start_ms=round(start_s * 1000), end_ms=round(end_s * 1000), text=text,
                      speaker=speaker)


def test_speaker_attribution_counts_words_given_to_the_reference_speaker() -> None:
    pytest.importorskip("pyannote.metrics")
    reference = [_turn(0, 5000, "A"), _turn(5000, 10_000, "B")]
    segments = [
        _seg(0, 4, "one two three", "Speaker 1"),  # A → right
        _seg(5, 9, "four five", "Speaker 2"),  # B → right
        _seg(5.5, 9, "six", "Speaker 1"),  # B spoke, labelled as A's speaker → wrong
        _seg(6, 7, "eight", None),  # no label → wrong
        _seg(20, 21, "seven", "Speaker 2"),  # nobody spoke in the reference → not scored
    ]

    assert bm.speaker_attribution(segments, reference) == (5, 7)


def test_speaker_attribution_ignores_label_names() -> None:
    pytest.importorskip("pyannote.metrics")
    reference = [_turn(0, 5000, "A"), _turn(5000, 10_000, "B")]
    renamed = [_turn(0, 5000, "zed"), _turn(5000, 10_000, "amy")]
    segments = [_seg(0, 4, "one two", "Speaker 2"), _seg(5, 9, "three", "Speaker 1")]
    assert bm.speaker_attribution(segments, reference) == (3, 3)
    assert bm.speaker_attribution(segments, renamed) == (3, 3)


# --------------------------------------------------------------------------- report


def test_markdown_report_has_rows_totals_targets_and_settings() -> None:
    results = [
        bm.ItemResult(id="ES2004a", audio_s=600.0, wer=0.2, der=0.25, stt_s=300.0, diar_s=120.0,
                      wer_strict=0.26, attribution_correct=80, attribution_words=100),
        bm.ItemResult(id="IS1009a", audio_s=300.0, wer=0.3, der=None, stt_s=150.0, diar_s=None),
    ]
    report = bm.format_markdown(
        results, total_wer=0.233, total_der=0.25, env={"local_whisper_model": "small"},
        total_wer_strict=0.29,
    )

    assert (
        "| ES2004a | 10.0 | 20.0 % | 26.0 % | 25.0 % | 80.0 % | 300.0 | 0.50 | 120.0 | 0.20 |"
        in report
    )
    assert "| IS1009a | 5.0 | 30.0 % | — | — | — | 150.0 | 0.50 | — | — |" in report
    assert "| **Total** | 15.0 | 23.3 % | 29.0 % | 25.0 % | 80.0 % |" in report
    assert "Speaker attribution" in report
    assert "WER ≤ 25 %" in report and "DER ≤ 30 %" in report  # NFR-14 targets
    assert "local_whisper_model" in report and "small" in report


def test_print_report_survives_a_console_without_unicode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Windows consoles (e.g. Turkish cp1254) cannot encode "≤"; the run must not crash there.
    buffer = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(buffer, encoding="cp1254"))
    bm.print_report("WER ≤ 25 % — met")
    sys.stdout.flush()
    assert b"WER" in buffer.getvalue()


@pytest.mark.parametrize(
    ("version", "expected"),
    [("10.0.26300", "Windows 11 (build 26300)"), ("10.0.19045", "Windows 10 (build 19045)")],
)
def test_platform_label_tells_windows_11_from_10(version: str, expected: str) -> None:
    # platform.platform() says "Windows-10-…" on Windows 11 too; build 22000+ is Windows 11.
    assert bm.platform_label("Windows", version, "Windows-10-x") == expected
    assert bm.platform_label("Linux", "6.8", "Linux-6.8-x86_64") == "Linux-6.8-x86_64"


def test_peak_memory_is_measured_on_windows_and_linux() -> None:
    value = bm.peak_memory_mb()
    if sys.platform in ("win32", "linux"):
        assert value is not None and value > 10  # this Python process alone uses more
    else:
        assert value is None or value > 0


def test_environment_info_records_models_and_machine() -> None:
    env = bm.environment_info(Settings(_env_file=None, inference_mode="local"))
    for key in ("date", "python", "platform", "cpu_count", "inference_mode",
                "local_whisper_model", "diarization_model", "packages"):
        assert key in env
    assert env["diarization_model"] == dz.DIARIZATION_MODEL
    assert "faster-whisper" in env["packages"]  # "n/a" when not installed
    assert "language en" in env["whisper_settings"]
    assert "simplified" in env["wer_normaliser"]  # not Whisper's own EnglishTextNormalizer


def test_environment_info_says_where_each_model_ran() -> None:
    settings = Settings(
        _env_file=None, inference_mode="local", local_whisper_device="cuda",
        diarization_device="cuda",
    )
    env = bm.environment_info(settings)
    assert env["whisper_settings"].startswith("cuda, float16")
    assert env["diarization_device"] == "cuda"
    cpu = bm.environment_info(Settings(_env_file=None, inference_mode="local"))
    assert cpu["whisper_settings"].startswith("cpu, int8")
    assert cpu["gpu"] is None  # not used, so not named


def test_gpu_memory_is_the_highest_value_seen() -> None:
    readings = iter([1000.0, 3000.0, 2000.0])
    with bm.GpuMemory(lambda: next(readings, 1500.0), every_s=0.001) as gpu:
        time.sleep(0.1)
    assert (gpu.before_mb, gpu.peak_mb) == (1000.0, 3000.0)
    with bm.GpuMemory(None) as none:
        pass
    assert (none.before_mb, none.peak_mb) == (None, None)


def test_gpu_memory_needs_a_cuda_build_of_pytorch(monkeypatch: pytest.MonkeyPatch) -> None:
    # faster-whisper can use the GPU while PyTorch is the CPU build: measure nothing, no crash.
    cuda = Settings(_env_file=None, inference_mode="local", local_whisper_device="cuda")
    monkeypatch.setattr(bm, "_gpu_name", lambda: None)
    assert bm.gpu_memory_reader(cuda) is None
    monkeypatch.setattr(bm, "_gpu_name", lambda: "a GPU")
    assert bm.gpu_memory_reader(cuda) is bm._gpu_used_mb
    assert bm.gpu_memory_reader(Settings(_env_file=None, inference_mode="local")) is None


# --------------------------------------------------------------------------- end to end (stub)


def test_main_refuses_to_benchmark_stub_mode_by_accident(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bm, "get_settings", lambda: Settings(_env_file=None, inference_mode="stub"))
    manifest = tmp_path / "m.json"
    manifest.write_text("[]", encoding="utf-8")

    assert bm.main([str(manifest)]) == 2
    assert "INFERENCE_MODE=local" in capsys.readouterr().err


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not on PATH")
def test_main_end_to_end_in_stub_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("jiwer")
    pytest.importorskip("pyannote.metrics")
    stub = Settings(_env_file=None, inference_mode="stub")
    for module in (bm, tr, dz):
        monkeypatch.setattr(module, "get_settings", lambda: stub)

    # Reference = exactly what the stub produces, so WER and DER must both be 0.
    audio = _silence(tmp_path / "meeting.wav", 21.0)
    (tmp_path / "meeting.txt").write_text(
        " ".join(text for _, _, text in tr.STUB_SCRIPT), encoding="utf-8"
    )
    (tmp_path / "meeting.rttm").write_text(
        "".join(
            f"SPEAKER meeting 1 {s / 1000} {(e - s) / 1000} <NA> <NA> spk{i % 2} <NA> <NA>\n"
            for i, (s, e) in enumerate(dz.STUB_TURNS)
        ),
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps([{"id": "meeting", "audio": audio.name, "reference_text": "meeting.txt",
                     "reference_rttm": "meeting.rttm", "num_speakers": 2}]),
        encoding="utf-8",
    )
    out_json, out_md = tmp_path / "results.json", tmp_path / "results.md"
    calls: list[tuple[str, str, object]] = []
    real_transcribe, real_diarize = bm.transcribe, bm.diarize

    def spy_transcribe(chunks: list) -> list:
        calls.append(("stt", chunks[0].path.name, None))
        return real_transcribe(chunks)

    def spy_diarize(audio: Path, num_speakers: int | None) -> list:
        calls.append(("diarize", Path(audio).name, num_speakers))
        return real_diarize(audio, num_speakers)

    monkeypatch.setattr(bm, "transcribe", spy_transcribe)
    monkeypatch.setattr(bm, "diarize", spy_diarize)

    code = bm.main([
        str(manifest), "--allow-stub", "--work-dir", str(tmp_path / "work"),
        "--out-json", str(out_json), "--out-md", str(out_md),
    ])

    assert code == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["total_wer"] == 0.0
    assert data["total_wer_strict"] == 0.0
    assert data["total_der"] == 0.0
    assert data["total_attribution"] == 1.0
    item = data["items"][0]
    assert item["id"] == "meeting"
    assert item["audio_s"] == pytest.approx(21.0, abs=0.1)
    assert item["attribution_words"] > 0
    env = data["environment"]
    assert env["inference_mode"] == "stub"
    assert env["meetings"] == ["meeting"]
    assert env["speaker_hint"].startswith("oracle")
    assert env["skip_overlap"] is False
    assert env["collar_s"] == 0.25
    assert set(env["model_load_s"]) == {"stt", "diarization"}  # timed apart from the items
    assert "| meeting |" in out_md.read_text(encoding="utf-8")
    # Models are warmed up on a short clip before anything is timed; the hint is passed.
    assert calls[0][:2] == ("stt", "warmup.wav")
    assert calls[1][:2] == ("diarize", "warmup.wav")
    assert ("diarize", "audio.wav", 2) in calls

    calls.clear()
    assert bm.main([
        str(manifest), "--allow-stub", "--no-speaker-hint", "--work-dir", str(tmp_path / "work"),
        "--out-json", str(out_json),
    ]) == 0
    assert ("diarize", "audio.wav", None) in calls
    assert json.loads(out_json.read_text(encoding="utf-8"))["environment"]["speaker_hint"] == (
        "none (pyannote estimates the number of speakers)"
    )
