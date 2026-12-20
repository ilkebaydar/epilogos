"""WBS-8.2: extraction quality on AMI meetings (scripts/eval_extraction.py).

No network and no model: AMI files are written as tiny fixtures, and the extraction and the judge
are replaced by fakes.
"""

import json
from pathlib import Path

import httpx
import openai
import pytest

from app.pipeline import extract as extract_module
from app.pipeline import prompts as prompt_package
from app.pipeline.prompts import extraction as prompt_module
from app.schemas.extraction import ActionItemDraft, DecisionDraft, ExtractionResult
from scripts import eval_extraction as ev

NITE = 'xmlns:nite="http://nite.sourceforge.net/"'


def _write_words(folder: Path, meeting: str, speaker: str, words: list[tuple]) -> None:
    rows = []
    for index, (start, end, text, *flags) in enumerate(words):
        word_id = f"{meeting}.{speaker}.words{index}"
        if text is None:  # a non-word element, e.g. a laugh
            rows.append(f'<vocalsound nite:id="{word_id}" starttime="{start}" type="laugh"/>')
            continue
        punc = ' punc="true"' if "punc" in flags else ""
        rows.append(
            f'<w nite:id="{word_id}" starttime="{start}" endtime="{end}"{punc}>{text}</w>'
        )
    (folder / "words").mkdir(parents=True, exist_ok=True)
    (folder / "words" / f"{meeting}.{speaker}.words.xml").write_text(
        f'<?xml version="1.0" encoding="ISO-8859-1"?>\n<nite:root {NITE}>\n'
        + "\n".join(rows)
        + "\n</nite:root>\n",
        encoding="latin-1",
    )


def _write_segments(
    folder: Path, meeting: str, speaker: str, spans: list[tuple[float, float, int, int]]
) -> None:
    rows = []
    for start, end, first, last in spans:
        ref = f"{meeting}.{speaker}.words.xml#id({meeting}.{speaker}.words{first})"
        if last != first:
            ref += f"..id({meeting}.{speaker}.words{last})"
        rows.append(
            f'<segment nite:id="s" transcriber_start="{start}" transcriber_end="{end}">'
            f'<nite:child href="{ref}"/></segment>'
        )
    (folder / "segments").mkdir(parents=True, exist_ok=True)
    (folder / "segments" / f"{meeting}.{speaker}.segments.xml").write_text(
        f'<?xml version="1.0" encoding="ISO-8859-1"?>\n<nite:root {NITE}>\n'
        + "\n".join(rows)
        + "\n</nite:root>\n",
        encoding="latin-1",
    )


def _write_summary(folder: Path, meeting: str, actions: list[str], decisions: list[str]) -> None:
    def block(tag: str, sentences: list[str]) -> str:
        inner = "".join(f'<sentence nite:id="x">{s}</sentence>' for s in sentences)
        return f'<{tag} nite:id="{tag}">{inner}</{tag}>'

    (folder / "abstractive").mkdir(parents=True, exist_ok=True)
    (folder / "abstractive" / f"{meeting}.abssumm.xml").write_text(
        f'<?xml version="1.0" encoding="ISO-8859-1"?>\n<nite:root {NITE}>'
        + block("abstract", ["The team met."])
        + block("actions", actions)
        + block("decisions", decisions)
        + block("problems", ["NA."])
        + "</nite:root>\n",
        encoding="latin-1",
    )


@pytest.fixture
def ami(tmp_path: Path) -> Path:
    meeting = "XX1000a"
    # Speaker B talks first, so B becomes "Speaker 1".
    _write_words(
        tmp_path,
        meeting,
        "A",
        [(5.0, 5.4, "Okay"), (5.4, 5.4, ",", "punc"), (5.5, 6.0, "thanks"), (6.0, 6.0, ".", "punc")],
    )
    _write_segments(tmp_path, meeting, "A", [(4.9, 6.1, 0, 3)])
    _write_words(
        tmp_path,
        meeting,
        "B",
        [
            (1.0, 1.3, "Hello"),
            (1.3, 1.3, ".", "punc"),
            (2.0, 2.5, None),  # laugh only: no text
            (3.0, 3.4, "I'll"),
            (3.4, 3.9, "draw"),
            (3.9, 4.2, "it"),
            (4.2, 4.2, ".", "punc"),
        ],
    )
    _write_segments(tmp_path, meeting, "B", [(0.9, 1.4, 0, 1), (2.0, 2.5, 2, 2), (2.9, 4.3, 3, 6)])
    _write_summary(
        tmp_path,
        meeting,
        actions=["Speaker B will draw the design.", "The group will meet again."],
        decisions=["NA."],
    )
    return tmp_path


# --------------------------------------------------------------------------- AMI readers


def test_read_transcript_builds_time_ordered_segments_with_speaker_labels(ami: Path) -> None:
    segments = ev.read_transcript(ami, "XX1000a")

    assert [(s.start_ms, s.end_ms, s.speaker, s.text) for s in segments] == [
        (1000, 1300, "Speaker 1", "Hello."),
        (3000, 4200, "Speaker 1", "I'll draw it."),
        (5000, 6000, "Speaker 2", "Okay, thanks."),
    ]


def test_read_transcript_fails_clearly_for_an_unknown_meeting(ami: Path) -> None:
    with pytest.raises(FileNotFoundError, match="NOPE"):
        ev.read_transcript(ami, "NOPE")


def test_read_gold_takes_actions_and_decisions_and_skips_na(ami: Path) -> None:
    gold = ev.read_gold(ami, "XX1000a")

    assert gold.actions == ["Speaker B will draw the design.", "The group will meet again."]
    assert gold.decisions == []


# --------------------------------------------------------------------------- prompts


def test_use_prompts_swaps_the_extraction_prompt_and_restores_it(tmp_path: Path) -> None:
    original = (prompt_module.EXTRACTION_SYSTEM_PROMPT, prompt_module.FEW_SHOT_EXAMPLES)
    variant = tmp_path / "variant.py"
    variant.write_text(
        "EXTRACTION_SYSTEM_PROMPT = 'Only test rules.'\nFEW_SHOT_EXAMPLES = ()\n",
        encoding="utf-8",
    )

    with ev.use_prompts(variant):
        messages = prompt_package.build_extraction_messages("Speaker 1: hello")
        assert messages[0]["content"] == "Only test rules."
        assert len(messages) == 2  # no few-shot examples

    assert (prompt_module.EXTRACTION_SYSTEM_PROMPT, prompt_module.FEW_SHOT_EXAMPLES) == original


# --------------------------------------------------------------------------- judge and scores


def _result(actions: list[str], decisions: list[str]) -> ExtractionResult:
    return ExtractionResult(
        action_items=[ActionItemDraft(title=t, description=f"{t}.") for t in actions],
        decisions=[DecisionDraft(statement=s) for s in decisions],
    )


def test_judge_messages_number_both_lists_and_never_contain_the_transcript() -> None:
    gold = ev.Gold(actions=["The designer will draw the remote."], decisions=["Use a battery."])
    result = _result(["Draw the remote"], ["Remote uses a battery", "Make it yellow"])

    messages = ev.build_judge_messages(gold, result)
    text = "\n".join(m["content"] for m in messages)

    assert "G1. The designer will draw the remote." in text
    assert "E1. Draw the remote" in text
    assert "E2. Make it yellow" in text
    assert "Speaker 1:" not in text


def test_clean_matches_drops_out_of_range_and_repeated_pairs() -> None:
    raw = [
        ev.JudgeMatch(gold=1, extracted=2),
        ev.JudgeMatch(gold=1, extracted=1),  # gold 1 already matched
        ev.JudgeMatch(gold=2, extracted=2),  # extracted 2 already matched
        ev.JudgeMatch(gold=3, extracted=1),  # no gold 3
        ev.JudgeMatch(gold=2, extracted=0),  # numbering starts at 1
    ]

    assert ev.clean_matches(raw, n_gold=2, n_extracted=2) == [(1, 2)]


def test_score_gives_recall_and_precision_and_none_without_items() -> None:
    score = ev.Score(gold=4, extracted=2, matched=1)
    assert score.recall == pytest.approx(0.25)
    assert score.precision == pytest.approx(0.5)

    assert ev.Score(gold=0, extracted=0, matched=0).recall is None
    assert ev.Score(gold=0, extracted=0, matched=0).precision is None


def test_report_totals_count_items_not_meetings() -> None:
    rows = [
        ev.Row("old", "M1", actions=ev.Score(1, 1, 1), decisions=ev.Score(4, 0, 0)),
        ev.Row("old", "M2", actions=ev.Score(3, 5, 1), decisions=ev.Score(2, 2, 2)),
    ]

    report = ev.format_report(rows)

    # actions: 2 of 4 gold found, 2 of 6 extracted matched; decisions: 2 of 6, 2 of 2.
    assert "| old | all | 4 | 6 | 2 | 50% | 33% | 6 | 2 | 2 | 33% | 100% |" in report
    assert "| old | M1 | 1 | 1 | 1 | 100% | 100% | 4 | 0 | 0 | 0% | – |" in report


# --------------------------------------------------------------------------- runs


def test_extract_step_saves_each_meeting_and_skips_finished_ones(
    ami: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []

    def fake_extract(segments: list) -> ExtractionResult:
        calls.append(len(segments))
        return _result(["Draw the design"], [])

    monkeypatch.setattr(ev, "extract", fake_extract)
    out = tmp_path / "out"

    ev.run_extract(ami, out, "new", ["XX1000a"])
    ev.run_extract(ami, out, "new", ["XX1000a"])  # finished: not sent again

    assert calls == [3]
    saved = json.loads((out / "new" / "XX1000a.extraction.json").read_text(encoding="utf-8"))
    assert saved["action_items"][0]["title"] == "Draw the design"


def _api_error(cls: type, status: int, message: str) -> Exception:
    request = httpx.Request("POST", "https://llm.test/v1/chat/completions")
    return cls(message, response=httpx.Response(status, request=request), body=None)


@pytest.mark.parametrize(
    "first_error",
    [
        # Groq: the model's structured output could not be parsed (happens now and then)
        (openai.BadRequestError, 400, "Error code: 400 - Parsing failed. tool_use_failed"),
        # Groq, JSON-schema mode: the output did not match the schema (also now and then)
        (openai.BadRequestError, 400, "Error code: 400 - Failed to generate JSON."),
        (openai.BadRequestError, 400, "Error code: 400 - Failed to validate JSON."),
        (openai.RateLimitError, 429, "Error code: 429 - rate limit"),
    ],
)
def test_extract_step_retries_only_the_failed_chunk(
    ami: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first_error: tuple
) -> None:
    calls: list[str] = []
    waits: list[float] = []

    def flaky(messages: list, response_model: type) -> ExtractionResult:
        calls.append(messages[-1]["content"])
        if len(calls) == 1:
            raise _api_error(*first_error)
        return _result(["Draw the design"], [])

    monkeypatch.setattr(extract_module, "structured_completion", flaky)
    monkeypatch.setattr(ev, "_sleep", waits.append)

    ev.run_extract(ami, tmp_path / "out", "new", ["XX1000a"])

    assert len(calls) == 2 and calls[0] == calls[1]  # the same chunk again, nothing else
    assert waits == ([ev.RATE_LIMIT_WAIT_S] if first_error[1] == 429 else [])
    assert (tmp_path / "out" / "new" / "XX1000a.extraction.json").is_file()


def test_extract_step_gives_up_on_other_errors_without_saving(
    ami: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(messages: list, response_model: type) -> ExtractionResult:
        raise _api_error(openai.BadRequestError, 400, "Error code: 400 - model not found")

    monkeypatch.setattr(extract_module, "structured_completion", broken)

    with pytest.raises(openai.BadRequestError):
        ev.run_extract(ami, tmp_path / "out", "new", ["XX1000a"])
    assert not (tmp_path / "out" / "new" / "XX1000a.extraction.json").exists()


def test_judge_step_scores_saved_extractions(
    ami: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    (out / "new").mkdir(parents=True)
    (out / "new" / "XX1000a.extraction.json").write_text(
        _result(["Draw the design", "Buy coffee"], ["Use blue"]).model_dump_json(),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        ev,
        "structured_completion",
        lambda messages, model: ev.JudgeResult(
            action_matches=[ev.JudgeMatch(gold=1, extracted=1)], decision_matches=[]
        ),
    )

    rows = ev.run_judge(ami, out, ["XX1000a"])

    assert rows == [
        ev.Row("new", "XX1000a", actions=ev.Score(2, 2, 1), decisions=ev.Score(0, 1, 0))
    ]
    assert (out / "new" / "XX1000a.judge.json").is_file()


@pytest.mark.parametrize(
    "args",
    [["extract", "--variant", "x"], ["judge"], ["faithfulness"]],
    ids=["extract", "judge", "faithfulness"],
)
def test_main_refuses_stub_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, args: list[str]
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "stub")
    ev.get_settings.cache_clear()
    try:
        code = ev.main([*args, "--ami", str(tmp_path), "--out", str(tmp_path)])
    finally:
        ev.get_settings.cache_clear()
    assert code == 2


# --------------------------------------------------------------------------- faithfulness


def test_faithfulness_messages_send_the_excerpt_and_the_numbered_items() -> None:
    messages = ev.build_faithfulness_messages(
        "Speaker 1: I'll draw it.",
        actions={1: "Draw the design — Draw it. (assignee: Speaker 1)"},
        decisions={2: "Use blue"},
    )
    text = "\n".join(m["content"] for m in messages)

    assert messages[0]["role"] == "system"
    assert "Speaker 1: I'll draw it." in messages[-1]["content"]
    assert "A1. Draw the design — Draw it. (assignee: Speaker 1)" in text
    assert "D2. Use blue" in text


def test_faithfulness_item_text_includes_assignee_and_rationale() -> None:
    result = ExtractionResult(
        action_items=[
            ActionItemDraft(title="Draw", description="Draw it.", assignee_name="Speaker 1")
        ],
        decisions=[DecisionDraft(statement="Use blue", rationale="It is cheap.")],
    )

    actions, decisions = ev.faithfulness_items(result)

    assert actions == {1: "Draw — Draw it. (assignee: Speaker 1)"}
    assert decisions == {1: "Use blue (rationale: It is cheap.)"}


def _save_extraction(out: Path, variant: str, result: ExtractionResult) -> None:
    (out / variant).mkdir(parents=True, exist_ok=True)
    (out / variant / "XX1000a.extraction.json").write_text(
        result.model_dump_json(), encoding="utf-8"
    )


def test_faithfulness_step_checks_chunk_by_chunk_and_stops_asking_about_supported_items(
    ami: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    _save_extraction(out, "new", _result(["Draw the design", "Buy coffee"], ["Use blue"]))
    monkeypatch.setattr(ev, "FAITHFULNESS_CHUNK_CHARS", 30)  # one transcript line per chunk
    asked: list[tuple[str, list[int], list[int]]] = []
    answers = [
        ev.FaithfulnessVerdict(supported_actions=[1], supported_decisions=[]),
        ev.FaithfulnessVerdict(supported_actions=[1, 9], supported_decisions=[1]),
        ev.FaithfulnessVerdict(supported_actions=[], supported_decisions=[]),
    ]

    def fake_judge(messages: list, model: type) -> ev.FaithfulnessVerdict:
        body = messages[-1]["content"]
        actions = [n for n in (1, 2) if f"A{n}." in body]
        decisions = [n for n in (1,) if f"D{n}." in body]
        asked.append((body.split("</transcript>")[0], actions, decisions))
        return answers[len(asked) - 1]

    monkeypatch.setattr(ev, "structured_completion", fake_judge)

    rows = ev.run_faithfulness(ami, out, ["XX1000a"])

    assert [(a, d) for _excerpt, a, d in asked] == [([1, 2], [1]), ([2], [1]), ([2], [])]
    assert "Speaker 1: Hello." in asked[0][0]
    assert "Speaker 2: Okay, thanks." in asked[2][0]
    # A1 found in chunk 1, D1 in chunk 2; the 9 is not an item and A1 was not asked again.
    assert rows == [ev.FaithRow("new", "XX1000a", actions=(1, 2), decisions=(1, 1))]
    saved = json.loads((out / "new" / "XX1000a.faithfulness.json").read_text(encoding="utf-8"))
    assert saved["supported_actions"] == [1]
    assert saved["supported_decisions"] == [1]

    asked.clear()
    assert ev.run_faithfulness(ami, out, ["XX1000a"]) == rows  # saved: not asked again
    assert asked == []


def test_faithfulness_step_stops_when_every_item_is_supported(
    ami: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    _save_extraction(out, "new", _result(["Draw the design"], []))
    monkeypatch.setattr(ev, "FAITHFULNESS_CHUNK_CHARS", 30)
    calls: list[int] = []

    def fake_judge(messages: list, model: type) -> ev.FaithfulnessVerdict:
        calls.append(1)
        return ev.FaithfulnessVerdict(supported_actions=[1], supported_decisions=[])

    monkeypatch.setattr(ev, "structured_completion", fake_judge)

    rows = ev.run_faithfulness(ami, out, ["XX1000a"])

    assert len(calls) == 1
    assert rows == [ev.FaithRow("new", "XX1000a", actions=(1, 1), decisions=(0, 0))]


def test_faithfulness_step_can_be_limited_to_one_prompt_version(
    ami: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    _save_extraction(out, "old", _result(["Draw the design"], []))
    _save_extraction(out, "new", _result(["Draw the design"], []))
    monkeypatch.setattr(
        ev,
        "structured_completion",
        lambda messages, model: ev.FaithfulnessVerdict(supported_actions=[1]),
    )

    rows = ev.run_faithfulness(ami, out, ["XX1000a"], variant="new")

    assert [row.variant for row in rows] == ["new"]
    assert not (out / "old" / "XX1000a.faithfulness.json").exists()


def test_faithfulness_report_counts_items_not_meetings() -> None:
    rows = [
        ev.FaithRow("new", "M1", actions=(1, 1), decisions=(0, 4)),
        ev.FaithRow("new", "M2", actions=(3, 5), decisions=(2, 2)),
    ]

    report = ev.format_faithfulness_report(rows)

    # all items: 6 of 12 supported.
    assert "| new | all | 4/6 | 2/6 | 6/12 | 0.50 |" in report
    assert "| new | M1 | 1/1 | 0/4 | 1/5 | 0.20 |" in report
