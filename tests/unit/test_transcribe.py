"""WBS-5.1: transcription in stub, cloud and local mode (FR-16, FR-18; AC-11, AC-43).

No network: cloud mode is tested against ``respx`` mocks of the OpenAI-compatible
``/audio/transcriptions`` endpoint; local mode against a fake ``faster_whisper`` module.
"""

import logging
import sys
import types
from array import array
from itertools import pairwise
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
import respx

from app.core.config import Settings
from app.pipeline import speech
from app.pipeline import transcribe as tr
from app.pipeline.transcribe import transcribe
from app.pipeline.types import AudioChunk, RawSegment

API_BASE = "https://stt.test/openai/v1"
API_KEY = "test-key-not-real"
URL = f"{API_BASE}/audio/transcriptions"


def _use_settings(monkeypatch: pytest.MonkeyPatch, **overrides: Any) -> Settings:
    settings = Settings(_env_file=None, **overrides)
    monkeypatch.setattr(tr, "get_settings", lambda: settings)
    return settings


def _assert_ordered_segments(segments: list[RawSegment]) -> None:
    # AC-11: a list of segments in time order, each with a start time, an end time and text.
    assert segments
    starts = [s.start_ms for s in segments]
    assert starts == sorted(starts)
    for s in segments:
        assert 0 <= s.start_ms <= s.end_ms
        assert s.text.strip() == s.text and s.text


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record backoff sleeps instead of waiting."""
    recorded: list[float] = []
    monkeypatch.setattr(tr, "_sleep", recorded.append)
    return recorded


# --------------------------------------------------------------------------- stub


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_settings(monkeypatch, inference_mode="stub")


@pytest.mark.usefixtures("stub")
def test_stub_returns_ordered_segments_without_speakers() -> None:
    segments = transcribe([AudioChunk(path=Path("missing.wav"), offset_ms=0)])
    _assert_ordered_segments(segments)
    assert all(s.speaker is None for s in segments)


@pytest.mark.usefixtures("stub")
def test_stub_is_deterministic() -> None:
    chunks = [AudioChunk(path=Path("a.wav"), offset_ms=0)]
    assert transcribe(chunks) == transcribe(chunks)


@pytest.mark.usefixtures("stub")
def test_stub_applies_chunk_offsets() -> None:
    first = transcribe([AudioChunk(path=Path("a.wav"), offset_ms=0)])
    shifted = transcribe([AudioChunk(path=Path("b.wav"), offset_ms=600_000)])
    assert [s.start_ms - 600_000 for s in shifted] == [s.start_ms for s in first]
    assert [s.end_ms - 600_000 for s in shifted] == [s.end_ms for s in first]


@pytest.mark.usefixtures("stub")
def test_stub_multiple_chunks_stay_in_time_order() -> None:
    chunks = [AudioChunk(path=Path(f"c{i}.wav"), offset_ms=i * 600_000) for i in range(3)]
    segments = transcribe(chunks)
    _assert_ordered_segments(segments)
    assert len(segments) == 3 * len(transcribe(chunks[:1]))


@pytest.mark.usefixtures("stub")
def test_stub_contains_seeded_fake_secrets_for_masking_demo() -> None:
    # Downstream stages (masking, CI end-to-end runs) rely on stub text containing fake PII.
    text = " ".join(s.text for s in transcribe([AudioChunk(path=Path("a.wav"), offset_ms=0)]))
    assert "@example.com" in text


@pytest.mark.usefixtures("stub")
def test_no_chunks_gives_no_segments() -> None:
    assert transcribe([]) == []


# --------------------------------------------------------------------------- cloud


@pytest.fixture
def cloud(monkeypatch: pytest.MonkeyPatch) -> Settings:
    return _use_settings(
        monkeypatch,
        inference_mode="cloud",
        inference_api_base=API_BASE + "/",  # trailing slash must not matter
        inference_api_key=API_KEY,
        stt_model="whisper-large-v3",
    )


@pytest.fixture
def chunks(tmp_path: Path) -> list[AudioChunk]:
    paths = []
    for i in range(2):
        p = tmp_path / f"chunk_{i:03d}.wav"
        p.write_bytes(b"RIFF-fake-audio-" + bytes([i]))
        paths.append(p)
    return [AudioChunk(path=paths[0], offset_ms=0), AudioChunk(path=paths[1], offset_ms=600_000)]


def _verbose(*segments: tuple[float, float, str]) -> dict[str, Any]:
    return {
        "task": "transcribe",
        "language": "english",
        "duration": 10.0,
        "text": " ".join(t for _, _, t in segments),
        "segments": [
            {"id": i, "seek": 0, "start": s, "end": e, "text": t}
            for i, (s, e, t) in enumerate(segments)
        ],
    }


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_request_shape(chunks: list[AudioChunk]) -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=_verbose((0, 1, "Hi"))))

    transcribe(chunks[:1])

    assert route.call_count == 1
    request = route.calls.last.request
    assert request.headers["Authorization"] == f"Bearer {API_KEY}"
    body = request.content
    assert b"whisper-large-v3" in body
    assert b"verbose_json" in body
    assert b'name="timestamp_granularities[]"' in body and b"segment" in body
    assert b'name="language"\r\n\r\nen\r\n' in body  # A-01: meetings are mainly English
    assert b"RIFF-fake-audio-\x00" in body  # the chunk file itself is uploaded


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_converts_seconds_and_applies_offsets(chunks: list[AudioChunk]) -> None:
    respx.post(URL).mock(
        side_effect=[
            httpx.Response(200, json=_verbose((0.0, 2.5, " Good morning."), (2.5, 4.25, "Hi."))),
            httpx.Response(200, json=_verbose((1.0, 3.0, " Next item."))),
        ]
    )

    segments = transcribe(chunks)

    assert segments == [
        RawSegment(start_ms=0, end_ms=2500, text="Good morning."),
        RawSegment(start_ms=2500, end_ms=4250, text="Hi."),
        RawSegment(start_ms=601_000, end_ms=603_000, text="Next item."),
    ]
    _assert_ordered_segments(segments)
    assert all(s.speaker is None for s in segments)  # FR-18: no speaker labels in cloud mode


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_drops_empty_segments_and_handles_missing_list(chunks: list[AudioChunk]) -> None:
    respx.post(URL).mock(
        side_effect=[
            httpx.Response(200, json=_verbose((0, 1, "  "), (1, 2, "Kept."))),
            httpx.Response(200, json={"text": "", "segments": None}),
        ]
    )
    assert transcribe(chunks) == [RawSegment(start_ms=1000, end_ms=2000, text="Kept.")]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_rejects_a_response_that_is_not_an_object(chunks: list[AudioChunk]) -> None:
    respx.post(URL).mock(return_value=httpx.Response(200, json=["not", "an", "object"]))
    with pytest.raises(RuntimeError, match="unexpected"):
        transcribe(chunks[:1])


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize("bad", [{"end": 1.0}, {"start": None, "end": 1.0}, {"start": 0.0}])
def test_cloud_segment_without_timestamps_is_a_clear_error(
    chunks: list[AudioChunk], bad: dict[str, Any]
) -> None:
    respx.post(URL).mock(
        return_value=httpx.Response(200, json={"segments": [{"text": "Hi.", **bad}]})
    )
    with pytest.raises(RuntimeError, match="timestamp"):
        transcribe(chunks[:1])


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_long_retry_after_means_quota_exceeded(
    chunks: list[AudioChunk], sleeps: list[float]
) -> None:
    # A daily quota answers 429 with a Retry-After of minutes or hours: retrying is pointless.
    route = respx.post(URL).mock(return_value=httpx.Response(429, headers={"Retry-After": "3600"}))

    with pytest.raises(RuntimeError, match="quota"):
        transcribe(chunks[:1])

    assert route.call_count == 1
    assert sleeps == []


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_retries_429_with_backoff(chunks: list[AudioChunk], sleeps: list[float]) -> None:
    route = respx.post(URL).mock(
        side_effect=[
            httpx.Response(429, json={"error": {"message": "rate limited"}}),
            httpx.Response(429, json={"error": {"message": "rate limited"}}),
            httpx.Response(200, json=_verbose((0, 1, "Done."))),
        ]
    )

    assert transcribe(chunks[:1]) == [RawSegment(start_ms=0, end_ms=1000, text="Done.")]
    assert route.call_count == 3
    assert len(sleeps) == 2
    assert 0 < sleeps[0] < sleeps[1]  # exponential backoff


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_honours_retry_after(chunks: list[AudioChunk], sleeps: list[float]) -> None:
    respx.post(URL).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, json=_verbose((0, 1, "Ok."))),
        ]
    )
    transcribe(chunks[:1])
    assert sleeps == [7.0]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_gives_up_after_max_attempts(chunks: list[AudioChunk], sleeps: list[float]) -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(429))

    with pytest.raises(RuntimeError, match="429"):
        transcribe(chunks[:1])

    assert route.call_count == tr.MAX_ATTEMPTS
    assert len(sleeps) == tr.MAX_ATTEMPTS - 1
    assert max(sleeps) <= tr.MAX_BACKOFF_S


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_retries_server_and_connection_errors(
    chunks: list[AudioChunk], sleeps: list[float]
) -> None:
    route = respx.post(URL).mock(
        side_effect=[
            httpx.Response(503),
            httpx.ConnectError("connection reset"),
            httpx.Response(200, json=_verbose((0, 1, "Back."))),
        ]
    )
    assert transcribe(chunks[:1])[0].text == "Back."
    assert route.call_count == 3


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_client_error_fails_fast_without_leaking_key(
    chunks: list[AudioChunk], sleeps: list[float]
) -> None:
    route = respx.post(URL).mock(
        return_value=httpx.Response(401, json={"error": {"message": "Invalid API Key"}})
    )

    with pytest.raises(RuntimeError, match="401") as exc_info:
        transcribe(chunks[:1])

    assert route.call_count == 1
    assert sleeps == []
    assert API_KEY not in str(exc_info.value)


@pytest.mark.parametrize("missing", ["inference_api_base", "inference_api_key", "stt_model"])
@respx.mock
def test_cloud_needs_configuration(
    monkeypatch: pytest.MonkeyPatch, chunks: list[AudioChunk], missing: str
) -> None:
    values = {
        "inference_api_base": API_BASE,
        "inference_api_key": API_KEY,
        "stt_model": "whisper-large-v3",
        missing: "",
    }
    _use_settings(monkeypatch, inference_mode="cloud", **values)

    with pytest.raises(RuntimeError, match=missing.upper()):
        transcribe(chunks)
    assert not respx.calls  # nothing was sent


# --------------------------------------------------------------------------- cloud: clean-up
# Issue 51: drop text invented over silence, then merge runs of very short segments.

NORMAL = "This is a normal sentence."  # 5 words: never "short" when it lasts 1 s or more


def _item(start: float, end: float, text: str, **scores: Any) -> dict[str, Any]:
    return {"start": start, "end": end, "text": text, **scores}


def _transcribe_items(chunks: list[AudioChunk], *per_chunk: list[dict[str, Any]]) -> list[Any]:
    """Run cloud mode with one fake response per chunk; returns (start_ms, end_ms, text) rows."""
    respx.post(URL).mock(
        side_effect=[httpx.Response(200, json={"segments": items}) for items in per_chunk]
    )
    segments = transcribe(chunks[: len(per_chunk)])
    assert all(isinstance(s, RawSegment) and s.speaker is None for s in segments)
    return [(s.start_ms, s.end_ms, s.text) for s in segments]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_drops_text_invented_over_silence(chunks: list[AudioChunk]) -> None:
    rows = _transcribe_items(
        chunks,
        [
            _item(0, 30, "Thank you for watching.", no_speech_prob=0.9, avg_logprob=-1.4),
            _item(30, 34, NORMAL, no_speech_prob=0.01, avg_logprob=-0.2),
        ],
    )
    assert rows == [(30_000, 34_000, NORMAL)]


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize(
    ("no_speech_prob", "avg_logprob", "kept"),
    [
        (0.61, -1.01, False),  # just past both thresholds
        (1, -2, False),  # JSON integers are numbers too
        (0.6, -1.01, True),  # exactly on the no-speech threshold
        (0.61, -1.0, True),  # exactly on the log-probability threshold
        (0.6, -1.0, True),  # exactly on both
        (0.95, -0.3, True),  # only "no speech": confident text stays
        (0.1, -1.8, True),  # only "low confidence": unclear speech stays
    ],
)
def test_cloud_silence_thresholds(
    chunks: list[AudioChunk], no_speech_prob: float, avg_logprob: float, kept: bool
) -> None:
    item = _item(0, 4, NORMAL, no_speech_prob=no_speech_prob, avg_logprob=avg_logprob)
    assert _transcribe_items(chunks, [item]) == ([(0, 4000, NORMAL)] if kept else [])


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize(
    "scores",
    [
        {},
        {"no_speech_prob": 0.9},
        {"avg_logprob": -2.0},
        {"no_speech_prob": None, "avg_logprob": -2.0},
        {"no_speech_prob": 0.9, "avg_logprob": None},
        {"no_speech_prob": "0.9", "avg_logprob": -2.0},
        {"no_speech_prob": 0.9, "avg_logprob": "low"},
        {"no_speech_prob": True, "avg_logprob": -2.0},
    ],
)
def test_cloud_keeps_a_segment_without_usable_scores(
    chunks: list[AudioChunk], scores: dict[str, Any]
) -> None:
    assert _transcribe_items(chunks, [_item(0, 4, NORMAL, **scores)]) == [(0, 4000, NORMAL)]


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize(
    "scores",
    [
        {"no_speech_prob": 0.9, "avg_logprob": -0.3},  # confident text over silence
        {"no_speech_prob": 0.02, "avg_logprob": -0.1},  # both scores look like real speech
        {},  # no scores at all
    ],
)
def test_cloud_drops_a_long_segment_with_almost_no_words_whatever_its_scores(
    chunks: list[AudioChunk], scores: dict[str, Any]
) -> None:
    # The case seen on real Groq output: "Thank you." over the silent first 30 s.
    items = [_item(0, 30, "Thank you.", **scores), _item(30, 34, NORMAL)]
    assert _transcribe_items(chunks, items) == [(30_000, 34_000, NORMAL)]


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize(
    ("end", "text", "kept"),
    [
        (10.0, "Thank you.", False),  # exactly the minimum length
        (9.999, "Thank you.", True),  # just under it: a slow or stretched answer
        (30.0, "Okay.", False),
        (30.0, "Ship it Friday.", True),  # three words can carry a task or a decision
    ],
)
def test_cloud_limits_for_a_long_segment_with_almost_no_words(
    chunks: list[AudioChunk], end: float, text: str, kept: bool
) -> None:
    item = _item(0, end, text, no_speech_prob=0.1, avg_logprob=-0.2)
    expected = [(0, round(end * 1000), text)] if kept else []
    assert _transcribe_items(chunks, [item]) == expected


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_run_of_short_segments_is_not_dropped_for_its_merged_length(
    chunks: list[AudioChunk],
) -> None:
    # Two words over 10 s, but only after merging: each segment is short enough to be real.
    rows = _transcribe_items(chunks, [_item(0, 5, "Well,"), _item(5, 10, "yes")])
    assert rows == [(0, 10_000, "Well, yes")]


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize(
    ("no_speech_prob", "text", "kept"),
    [
        (0.95, "you", False),  # real Whisper output for 30 s of silence
        (0.98, "Thank you very much.", False),
        (0.9, "you", True),  # exactly on the threshold
        (0.8, "Yes.", True),  # the highest score measured on real speech
        (0.98, NORMAL, True),  # five words: too much text to drop on one score
    ],
)
def test_cloud_drops_a_few_words_when_whisper_is_almost_sure_nobody_spoke(
    chunks: list[AudioChunk], no_speech_prob: float, text: str, kept: bool
) -> None:
    item = _item(0, 2, text, no_speech_prob=no_speech_prob, avg_logprob=-0.6)
    assert _transcribe_items(chunks, [item]) == ([(0, 2000, text)] if kept else [])


@pytest.fixture
def speech_at(monkeypatch: pytest.MonkeyPatch, chunks: list[AudioChunk]) -> Any:
    """Write real WAV chunks and fix where the speech detector hears speech (in 32 s blocks)."""

    def setup(*per_chunk: str) -> None:
        answers = []
        for chunk, blocks in zip(chunks, per_chunk, strict=False):
            speech.write_wav(chunk.path, array("h", [0]) * (32 * 16_000 * len(blocks)))
            answers.append([0.9 if block == "S" else 0.01 for block in blocks for _ in range(1000)])
        monkeypatch.setattr(speech, "_speech_probs", lambda _samples: answers.pop(0))

    return setup


def _sent_seconds(call: Any) -> float:
    """Length of the uploaded 16 kHz mono 16-bit WAV, without its header and form fields."""
    return round(len(call.request.content) / 32_000)


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_does_not_send_a_gap_where_nobody_speaks(
    chunks: list[AudioChunk], speech_at: Any
) -> None:
    # Speech, 32 s of background noise, speech: Whisper only gets the speech and 1 s of padding
    # on each side, and the times it returns are put back where they were in the recording.
    speech_at("S", "S-S")
    rows = _transcribe_items(
        chunks, [_item(0, 4, NORMAL)], [_item(0, 4, NORMAL), _item(34, 38, NORMAL)]
    )
    assert [_sent_seconds(call) for call in respx.calls] == [32, 66]
    assert rows == [
        (0, 4000, NORMAL),
        (600_000, 604_000, NORMAL),
        (664_000, 668_000, NORMAL),
    ]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_does_not_send_a_chunk_without_any_speech(
    chunks: list[AudioChunk], speech_at: Any
) -> None:
    speech_at("--", "S")
    respx.post(URL).mock(return_value=httpx.Response(200, json=_verbose((0.0, 4.0, NORMAL))))
    assert [(s.start_ms, s.text) for s in transcribe(chunks)] == [(600_000, NORMAL)]
    assert len(respx.calls) == 1


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_logs_a_warning_for_a_chunk_without_any_speech(
    chunks: list[AudioChunk], speech_at: Any, caplog: pytest.LogCaptureFixture
) -> None:
    # A very quiet recording can look like this too: an empty transcript must not be a mystery.
    speech_at("S", "--")
    respx.post(URL).mock(return_value=httpx.Response(200, json=_verbose((0.0, 4.0, NORMAL))))
    with caplog.at_level(logging.WARNING, logger=tr.__name__):
        transcribe(chunks)
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert "600 s" in caplog.text  # where the chunk starts in the recording
    assert NORMAL not in caplog.text


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_keeps_the_cut_audio_in_the_meeting_folder_and_removes_it(
    chunks: list[AudioChunk], speech_at: Any
) -> None:
    # If the worker is killed during the upload, deleting the meeting still removes it (NFR-20).
    folder = chunks[0].path.parent
    speech_at("S", "S")
    before = set(folder.rglob("*"))
    during: list[set[Path]] = []

    def answer(_request: httpx.Request) -> httpx.Response:
        during.append({p for p in folder.rglob("*.wav") if p not in before})
        return httpx.Response(200, json=_verbose((0.0, 4.0, NORMAL)))

    respx.post(URL).mock(side_effect=answer)
    transcribe(chunks)
    assert [len(files) for files in during] == [1, 1]
    assert set(folder.rglob("*")) == before


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_recording_without_any_speech_gives_an_empty_transcript(
    chunks: list[AudioChunk], speech_at: Any
) -> None:
    speech_at("--", "-")
    assert transcribe(chunks) == []
    assert not respx.calls


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_short_answer_next_to_a_gap_is_not_taken_for_invented_text(
    chunks: list[AudioChunk], speech_at: Any
) -> None:
    # 3 s in the sent audio, but with words on both sides of the gap it spans 34 s in the
    # recording: the limit for "almost no words" is about the audio Whisper heard.
    speech_at("S-S")
    rows = _transcribe_items(chunks, [_item(31.5, 35.5, "Okay. Yes.")])
    assert rows == [(31_500, 65_500, "Okay. Yes.")]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_all_segments_dropped_gives_an_empty_transcript(chunks: list[AudioChunk]) -> None:
    invented = _item(0, 30, "Thank you.", no_speech_prob=0.9, avg_logprob=-1.4)
    assert _transcribe_items(chunks, [invented, {**invented, "start": 30, "end": 60}]) == []


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_merges_a_run_of_one_word_segments(chunks: list[AudioChunk]) -> None:
    rows = _transcribe_items(
        chunks,
        [
            _item(0.0, 3.0, NORMAL),
            _item(3.0, 3.4, " We"),
            _item(3.4, 3.9, " should"),
            _item(4.0, 5.5, " ship"),  # longer than 1 s, but fewer than 3 words
            _item(5.5, 6.0, " it on Friday."),  # 3 words, but shorter than 1 s
            _item(6.0, 9.0, NORMAL),
        ],
    )
    assert rows == [
        (0, 3000, NORMAL),
        (3000, 6000, "We should ship it on Friday."),
        (6000, 9000, NORMAL),
    ]


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize(
    ("second", "merged"),
    [
        (_item(0.5, 1.499, "three more words"), True),  # 999 ms
        (_item(0.5, 1.5, "three more words"), False),  # exactly 1 s and 3 words: not short
        (_item(0.5, 2.5, "two words"), True),
        (_item(0.5, 2.5, "now three words"), False),
    ],
)
def test_cloud_what_counts_as_short(
    chunks: list[AudioChunk], second: dict[str, Any], merged: bool
) -> None:
    rows = _transcribe_items(chunks, [_item(0, 0.5, "Well"), second])
    end_ms, text = round(second["end"] * 1000), second["text"]
    if merged:
        assert rows == [(0, end_ms, f"Well {text}")]
    else:
        assert rows == [(0, 500, "Well"), (500, end_ms, text)]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_does_not_merge_across_a_pause(chunks: list[AudioChunk]) -> None:
    limit = tr.MERGE_MAX_PAUSE_MS / 1000
    at_limit = [_item(0, 0.5, "one"), _item(0.5 + limit, 1.5, "two")]
    over_limit = [_item(0, 0.5, "one"), _item(0.501 + limit, 1.5, "two")]

    assert _transcribe_items(chunks, at_limit) == [(0, 1500, "one two")]
    assert [text for _, _, text in _transcribe_items(chunks, over_limit)] == ["one", "two"]


@pytest.mark.usefixtures("cloud")
@respx.mock
@pytest.mark.parametrize("mark", [".", "?", "!"])
def test_cloud_does_not_merge_past_a_sentence_end(chunks: list[AudioChunk], mark: str) -> None:
    items = [
        _item(0.0, 0.5, "Really"),
        _item(0.5, 1.0, f"now{mark}"),
        _item(1.0, 1.5, "Yes,"),  # a comma is not a sentence end
        _item(1.5, 2.0, "please"),
    ]
    assert _transcribe_items(chunks, items) == [
        (0, 1000, f"Really now{mark}"),
        (1000, 2000, "Yes, please"),
    ]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_merged_segment_may_reach_but_not_exceed_the_maximum(
    chunks: list[AudioChunk],
) -> None:
    limit = tr.MERGE_MAX_LENGTH_MS / 1000
    reach = [_item(0, limit - 0.5, "one"), _item(limit - 0.5, limit, "two")]
    exceed = [_item(0, limit - 0.5, "one"), _item(limit - 0.5, limit + 0.001, "two")]

    assert _transcribe_items(chunks, reach) == [(0, tr.MERGE_MAX_LENGTH_MS, "one two")]
    assert [text for _, _, text in _transcribe_items(chunks, exceed)] == ["one", "two"]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_long_run_is_split_without_losing_or_reordering_words(
    chunks: list[AudioChunk],
) -> None:
    # The case from the issue, longer: one word per segment for 35 s, no sentence end.
    words = [f"w{i}" for i in range(50)]
    rows = _transcribe_items(
        chunks, [_item(i * 0.7, (i + 1) * 0.7, word) for i, word in enumerate(words)]
    )

    assert " ".join(text for _, _, text in rows).split() == words
    assert 1 < len(rows) <= 5
    assert all(end - start <= tr.MERGE_MAX_LENGTH_MS for start, end, _ in rows)
    assert rows[0][0] == 0 and rows[-1][1] == 35_000
    assert all(a[1] == b[0] for a, b in pairwise(rows))


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_dropped_segment_is_not_merged_into_its_neighbours(
    chunks: list[AudioChunk],
) -> None:
    rows = _transcribe_items(
        chunks,
        [
            _item(0.0, 0.5, "before"),
            _item(0.5, 5.0, "you", no_speech_prob=0.9, avg_logprob=-1.4),
            _item(5.0, 5.5, "after"),
        ],
    )
    # Dropping comes first, so the silence it covered counts as a pause.
    assert rows == [(0, 500, "before"), (5000, 5500, "after")]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_merges_across_a_chunk_boundary_with_correct_offsets(
    chunks: list[AudioChunk],
) -> None:
    # Chunks are cut at a fixed time, so a phrase can continue in the next one (offset 600 s).
    rows = _transcribe_items(
        chunks,
        [_item(595.0, 599.0, NORMAL), _item(599.5, 600.0, "we")],
        [_item(0.0, 0.4, "agree."), _item(0.4, 0.9, "Next"), _item(2.0, 5.0, NORMAL)],
    )
    assert rows == [
        (595_000, 599_000, NORMAL),
        (599_500, 600_400, "we agree."),
        (600_400, 600_900, "Next"),
        (602_000, 605_000, NORMAL),
    ]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_pause_at_a_chunk_boundary_is_measured_in_recording_time(
    chunks: list[AudioChunk],
) -> None:
    # 400 ms before the cut + 400 ms after it = one 800 ms pause.
    rows = _transcribe_items(chunks, [_item(599, 599.6, "one")], [_item(0.4, 0.9, "two")])
    assert rows == [(599_000, 599_600, "one"), (600_400, 600_900, "two")]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_merges_in_time_order_even_if_chunks_are_not(chunks: list[AudioChunk]) -> None:
    rows = _transcribe_items(
        list(reversed(chunks)), [_item(0.0, 0.4, "agree")], [_item(599.5, 600.0, "we")]
    )
    assert rows == [(599_500, 600_400, "we agree")]


@pytest.mark.usefixtures("cloud")
@respx.mock
def test_cloud_merging_overlapping_segments_keeps_the_later_end(chunks: list[AudioChunk]) -> None:
    rows = _transcribe_items(chunks, [_item(0.0, 2.0, "one two"), _item(0.5, 0.9, "three")])
    assert rows == [(0, 2000, "one two three")]


def test_cloud_maximum_length_uses_the_later_end_of_overlapping_segments() -> None:
    # Called directly: transcribe() drops two words this long before the merging step.
    segments = [
        RawSegment(start_ms=0, end_ms=tr.MERGE_MAX_LENGTH_MS + 1, text="one two"),
        RawSegment(start_ms=500, end_ms=900, text="three"),
    ]
    assert tr.merge_short_segments(segments) == segments


def test_stub_segments_are_not_merged(monkeypatch: pytest.MonkeyPatch) -> None:
    script = ((0, 400, "one"), (400, 800, "two"))
    monkeypatch.setattr(tr, "STUB_SCRIPT", script)
    _use_settings(monkeypatch, inference_mode="stub")
    segments = transcribe([AudioChunk(path=Path("a.wav"), offset_ms=0)])
    assert [(s.start_ms, s.end_ms, s.text) for s in segments] == list(script)


# --- merging after speakers are known (WBS-12.4, remote diarization)


def _spoken(start_ms: int, end_ms: int, text: str, speaker: str | None = None) -> RawSegment:
    return RawSegment(start_ms=start_ms, end_ms=end_ms, text=text, speaker=speaker)


@respx.mock
def test_cloud_with_remote_diarization_leaves_short_segments_apart(
    monkeypatch: pytest.MonkeyPatch, chunks: list[AudioChunk]
) -> None:
    # Two people can be in one run of short segments: merging has to wait for the speakers.
    _use_settings(
        monkeypatch,
        inference_mode="cloud",
        inference_api_base=API_BASE,
        inference_api_key=API_KEY,
        stt_model="whisper-large-v3",
        diarization_url="https://gpu.example.test",
        diarization_token="unit-test-token-not-real",
    )
    invented = _item(1.0, 9.0, "Thank you.", no_speech_prob=0.9, avg_logprob=-1.4)
    rows = _transcribe_items(chunks, [_item(0, 0.4, "Ready"), _item(0.5, 0.9, "yes"), invented])
    assert rows == [(0, 400, "Ready"), (500, 900, "yes")]  # silence is still dropped


def test_merge_short_segments_never_joins_different_speakers() -> None:
    segments = [
        _spoken(0, 400, "we", "Speaker 1"),
        _spoken(400, 800, "agree", "Speaker 1"),
        _spoken(800, 1200, "yes", "Speaker 2"),
        _spoken(1200, 1600, "okay", None),
        _spoken(1600, 2000, "fine", "Speaker 1"),
    ]
    before = [s.model_copy() for s in segments]

    assert tr.merge_short_segments(segments) == [
        _spoken(0, 800, "we agree", "Speaker 1"),
        _spoken(800, 1200, "yes", "Speaker 2"),
        _spoken(1200, 1600, "okay", None),
        _spoken(1600, 2000, "fine", "Speaker 1"),
    ]
    assert segments == before  # pure: the input is not changed


def test_merge_short_segments_without_speakers_merges_as_before() -> None:
    # What is left when the remote service is off: the same transcript as plain cloud mode.
    segments = [_spoken(0, 400, "we"), _spoken(400, 800, "agree")]
    assert tr.merge_short_segments(segments) == [_spoken(0, 800, "we agree")]
    assert tr.merge_short_segments([]) == []


# --------------------------------------------------------------------------- local


class _FakeSegment:
    def __init__(self, start: float, end: float, text: str) -> None:
        self.start, self.end, self.text = start, end, text


class _FakeWhisperModel:
    instances: ClassVar[list["_FakeWhisperModel"]] = []

    def __init__(self, size: str, **kwargs: Any) -> None:
        self.size, self.kwargs = size, kwargs
        self.calls: list[str] = []
        self.options: list[dict[str, Any]] = []
        _FakeWhisperModel.instances.append(self)

    def transcribe(self, audio: str, **kwargs: Any) -> tuple[Any, Any]:
        self.calls.append(audio)
        self.options.append(kwargs)
        segments = (_FakeSegment(*s) for s in [(0.0, 1.5, " Hello "), (1.5, 3.0, "World")])
        return segments, types.SimpleNamespace(language="en")  # faster-whisper yields lazily


@pytest.fixture
def fake_faster_whisper(monkeypatch: pytest.MonkeyPatch) -> type[_FakeWhisperModel]:
    module = types.ModuleType("faster_whisper")
    module.WhisperModel = _FakeWhisperModel  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    _FakeWhisperModel.instances = []
    tr._local_model.cache_clear()
    yield _FakeWhisperModel
    tr._local_model.cache_clear()


def test_local_uses_faster_whisper_on_cpu_int8(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel]
) -> None:
    _use_settings(monkeypatch, inference_mode="local", local_whisper_model="base")
    chunks = [
        AudioChunk(path=Path("audio.wav"), offset_ms=0),
        AudioChunk(path=Path("chunk_001.wav"), offset_ms=10_000),
    ]

    segments = transcribe(chunks)

    assert len(fake_faster_whisper.instances) == 1  # model loaded once, reused per chunk
    model = fake_faster_whisper.instances[0]
    assert model.size == "base"
    assert model.kwargs["device"] == "cpu"
    assert model.kwargs["compute_type"] == "int8"
    assert model.calls == [str(Path("audio.wav")), str(Path("chunk_001.wav"))]
    assert segments == [
        RawSegment(start_ms=0, end_ms=1500, text="Hello"),
        RawSegment(start_ms=1500, end_ms=3000, text="World"),
        RawSegment(start_ms=10_000, end_ms=11_500, text="Hello"),
        RawSegment(start_ms=11_500, end_ms=13_000, text="World"),
    ]


def test_local_transcribes_in_english(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel]
) -> None:
    _use_settings(monkeypatch, inference_mode="local")
    transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=0)])
    assert fake_faster_whisper.instances[0].options[0]["language"] == "en"


def test_local_model_not_downloaded_gives_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel]
) -> None:
    # With HF_HUB_OFFLINE=1 and an empty cache, huggingface_hub raises a FileNotFoundError.
    missing = FileNotFoundError("cannot find the requested files in the local cache")

    def not_cached(*args: Any, **kwargs: Any) -> None:
        raise missing

    monkeypatch.setattr(fake_faster_whisper, "__init__", not_cached)
    _use_settings(monkeypatch, inference_mode="local", local_whisper_model="small")

    with pytest.raises(RuntimeError, match="download") as exc_info:
        transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=0)])
    assert exc_info.value.__cause__ is missing  # the real error is kept


def test_local_without_faster_whisper_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_settings(monkeypatch, inference_mode="local")
    monkeypatch.setitem(sys.modules, "faster_whisper", None)  # makes the import fail
    tr._local_model.cache_clear()

    with pytest.raises(RuntimeError, match=r"\[local\]"):
        transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=0)])


def test_local_segments_are_neither_dropped_nor_merged(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel]
) -> None:
    # Speakers are assigned later (align.py): merging here could join two people's words.
    # Invented text is handled by faster-whisper itself (vad_filter=True).
    words = [_FakeSegment(0.0, 0.4, "yes"), _FakeSegment(0.4, 0.8, "no")]
    for word in words:
        word.no_speech_prob, word.avg_logprob = 0.9, -1.4
    options: list[dict[str, Any]] = []

    def fake_transcribe(self: Any, audio: str, **kwargs: Any) -> tuple[Any, Any]:
        options.append(kwargs)
        return iter(words), types.SimpleNamespace(language="en")

    monkeypatch.setattr(fake_faster_whisper, "transcribe", fake_transcribe)
    _use_settings(monkeypatch, inference_mode="local")

    assert transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=0)]) == [
        RawSegment(start_ms=0, end_ms=400, text="yes"),
        RawSegment(start_ms=400, end_ms=800, text="no"),
    ]
    assert options[0]["vad_filter"] is True


def test_local_on_the_gpu_uses_float16_and_is_tried_once_at_loading(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel]
) -> None:
    _use_settings(monkeypatch, inference_mode="local", local_whisper_device="cuda")
    tr.load_local_model()
    (model,) = fake_faster_whisper.instances
    assert (model.kwargs["device"], model.kwargs["compute_type"]) == ("cuda", "float16")
    assert len(model.calls) == 1  # a missing CUDA library only shows when the model runs
    transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=0)])
    assert len(fake_faster_whisper.instances) == 1


@pytest.mark.parametrize("where", ["__init__", "transcribe"])
def test_local_without_a_usable_gpu_is_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel], where: str
) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")

    monkeypatch.setattr(fake_faster_whisper, where, broken)
    _use_settings(monkeypatch, inference_mode="local", local_whisper_device="cuda")
    with pytest.raises(RuntimeError, match="LOCAL_WHISPER_DEVICE=cuda.*cublas64_12"):
        tr.load_local_model()


def test_local_settings_against_invented_and_lost_words(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel]
) -> None:
    # Measured on three AMI meetings with large-v3: see LOCAL_OPTIONS.
    _use_settings(monkeypatch, inference_mode="local")
    transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=0)])
    options = fake_faster_whisper.instances[0].options[0]
    assert options["condition_on_previous_text"] is False
    assert options["vad_filter"] is True
    assert options["vad_parameters"] == {
        "threshold": 0.35, "min_silence_duration_ms": 2000, "speech_pad_ms": 1000,
    }


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ([(0.0, 0.5, " Hello,"), (0.5, 1.2, " world")], [(5000, 5500, 6), (5500, 6200, 12)]),
        # "world" in two pieces, as in "user-friendly", "1.4" or a key: never split inside a word.
        (
            [(0.0, 0.5, " Hello,"), (0.5, 0.8, " wor"), (0.8, 1.2, "ld")],
            [(5000, 5500, 6), (5500, 6200, 12)],
        ),
        ([(0.0, 0.5, " Hello,")], None),  # does not add up to the text: not used
        ([], None),
        (None, None),
    ],
)
def test_local_word_times(
    monkeypatch: pytest.MonkeyPatch, fake_faster_whisper: type[_FakeWhisperModel],
    words: Any, expected: Any,
) -> None:
    item = _FakeSegment(0.0, 1.2, " Hello, world")
    item.words = words and [types.SimpleNamespace(start=s, end=e, word=w) for s, e, w in words]
    options: list[dict[str, Any]] = []
    monkeypatch.setattr(
        fake_faster_whisper, "transcribe",
        lambda _self, _audio, **kw: (options.append(kw), (iter([item]), None))[1],
    )
    _use_settings(monkeypatch, inference_mode="local")
    (segment,) = transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=5000)])
    words_found = getattr(segment, "words", None)
    found = words_found and [(w.start_ms, w.end_ms, w.end_char) for w in words_found]
    assert found == expected
    assert options[0]["word_timestamps"] is True
