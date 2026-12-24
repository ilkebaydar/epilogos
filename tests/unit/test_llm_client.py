"""WBS-8.0: unit tests for app/services/llm_client.py."""

import json
import logging
from collections.abc import Iterator
from enum import Enum
from typing import Annotated, Any, Literal

import httpx
import openai
import pytest
import respx
from instructor.core.exceptions import InstructorRetryException
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.services.llm_client import (
    MAX_RATE_LIMIT_RETRIES,
    _compute_backoff_seconds,
    structured_completion,
)


class _NestedItem(BaseModel):
    title: str
    priority: Literal["High", "Medium", "Low"] = "Medium"
    assignee: str | None = None


class _SampleResult(BaseModel):
    summary: str
    count: int = Field(ge=1)
    confidence: float
    approved: bool
    items: list[_NestedItem]


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _json_answer(model_name: str, arguments: dict[str, object]) -> dict[str, object]:
    """A chat completion whose message is the JSON object (JSON-schema structured output)."""
    return {
        "id": "chatcmpl-test-1",
        "object": "chat.completion",
        "created": 1700000000,
        "model": model_name,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(arguments)},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
    }


def _tool_call_answer(model_name: str, arguments: dict[str, object]) -> dict[str, object]:
    """A chat completion that answers with a call of the response model's tool (local mode)."""
    answer = _json_answer(model_name, arguments)
    answer["choices"][0]["message"] = {  # type: ignore[index]
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_test_1",
                "type": "function",
                "function": {"name": "_SampleResult", "arguments": json.dumps(arguments)},
            }
        ],
    }
    answer["choices"][0]["finish_reason"] = "tool_calls"  # type: ignore[index]
    return answer


def test_stub_mode_returns_deterministic_valid_model_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "stub")
    monkeypatch.delenv("INFERENCE_API_BASE", raising=False)
    monkeypatch.delenv("INFERENCE_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    get_settings.cache_clear()

    def _fail_if_called(*args: object, **kwargs: object) -> object:
        raise AssertionError("OpenAI client must not be constructed in stub mode")

    monkeypatch.setattr(openai, "OpenAI", _fail_if_called)

    messages = [{"role": "user", "content": "Extract items from meeting."}]
    first = structured_completion(messages, _SampleResult)
    second = structured_completion(messages, _SampleResult)

    assert isinstance(first, _SampleResult)
    assert first == second
    assert first.count >= 1
    assert len(first.items) >= 1
    assert first.items[0].priority == "Medium"
    assert first.items[0].assignee is None


def test_cloud_mode_calls_configured_endpoint_with_low_temperature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret-test-key")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()

    expected = {
        "summary": "Sprint planning completed",
        "count": 2,
        "confidence": 0.95,
        "approved": True,
        "items": [{"title": "Set up CI", "priority": "High", "assignee": "Alice"}],
    }

    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json=_json_answer("llama-3.3-70b-versatile", expected),
            )
        )

        result = structured_completion(
            [{"role": "user", "content": "Hello"}],
            _SampleResult,
        )

    assert route.called
    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer gsk-secret-test-key"
    body = json.loads(request.content)
    assert body["model"] == "llama-3.3-70b-versatile"
    assert body["temperature"] <= 0.2
    assert isinstance(result, _SampleResult)
    assert result.summary == "Sprint planning completed"
    assert result.items[0].priority == "High"


def test_local_mode_works_without_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "local")
    monkeypatch.setenv("INFERENCE_API_BASE", "http://localhost:11434/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "")
    monkeypatch.setenv("LLM_MODEL", "qwen2.5:7b")
    get_settings.cache_clear()

    expected = {
        "summary": "Local summary",
        "count": 1,
        "confidence": 0.8,
        "approved": False,
        "items": [{"title": "Review PR", "priority": "Medium", "assignee": None}],
    }

    with respx.mock() as mock:
        route = mock.post("http://localhost:11434/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=_tool_call_answer("qwen2.5:7b", expected))
        )

        result = structured_completion(
            [{"role": "user", "content": "Local test"}],
            _SampleResult,
        )

    assert route.called
    body = json.loads(route.calls.last.request.content)
    assert body["model"] == "qwen2.5:7b"
    assert body["temperature"] <= 0.2
    assert result.summary == "Local summary"


_EMPTY_RESULT = {"summary": "Nothing", "count": 1, "confidence": 0.5, "approved": False, "items": []}


def test_cloud_mode_asks_for_a_json_schema_answer_not_a_tool_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # With tool calls, gpt-oss-120b on Groq often skips or misnames the call when a chunk has
    # nothing to extract, and Groq answers 400 "Parsing failed"; the whole stage then fails.
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret-test-key")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    get_settings.cache_clear()

    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                200, json=_json_answer("openai/gpt-oss-120b", _EMPTY_RESULT)
            )
        )
        result = structured_completion([{"role": "user", "content": "Nothing here"}], _SampleResult)

    body = json.loads(route.calls.last.request.content)
    assert "tools" not in body and "tool_choice" not in body
    assert body["response_format"]["type"] == "json_schema"
    schema = body["response_format"]["json_schema"]["schema"]
    assert set(schema["properties"]) == set(_SampleResult.model_fields)
    assert result.items == []


def test_local_mode_keeps_tool_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    # On Ollama, qwen2.5:7b found fewer items when held to a JSON schema than with a tool call.
    monkeypatch.setenv("INFERENCE_MODE", "local")
    monkeypatch.setenv("INFERENCE_API_BASE", "http://localhost:11434/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "")
    monkeypatch.setenv("LLM_MODEL", "qwen2.5:7b")
    get_settings.cache_clear()

    with respx.mock() as mock:
        route = mock.post("http://localhost:11434/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=_tool_call_answer("qwen2.5:7b", _EMPTY_RESULT))
        )
        result = structured_completion([{"role": "user", "content": "Nothing here"}], _SampleResult)

    body = json.loads(route.calls.last.request.content)
    assert body["tools"][0]["function"]["name"] == "_SampleResult"
    assert "response_format" not in body
    assert result.items == []


def test_cloud_mode_requires_api_key_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()

    with pytest.raises(ValueError, match="INFERENCE_API_KEY"):
        structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-valid")
    monkeypatch.setenv("LLM_MODEL", "")
    get_settings.cache_clear()

    with pytest.raises(ValueError, match="LLM_MODEL"):
        structured_completion([{"role": "user", "content": "hi"}], _SampleResult)


@pytest.mark.parametrize("api_base", ["", "   "])
def test_cloud_mode_requires_api_base_and_never_falls_back_to_openai(
    monkeypatch: pytest.MonkeyPatch, api_base: str
) -> None:
    # Without an address the OpenAI SDK would use its own default (api.openai.com) and send the
    # Groq key and the masked transcript to a provider nobody configured (NFR-05).
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", api_base)
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret-test-key")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    get_settings.cache_clear()

    with respx.mock(assert_all_called=False) as mock:
        openai_route = mock.route(host="api.openai.com").mock(return_value=httpx.Response(401))
        with pytest.raises(ValueError, match="INFERENCE_API_BASE") as excinfo:
            structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert not openai_route.called
    assert not mock.calls
    assert "gsk-secret-test-key" not in str(excinfo.value)


def test_local_mode_requires_api_base_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "local")
    monkeypatch.setenv("INFERENCE_API_BASE", "")
    monkeypatch.setenv("LLM_MODEL", "qwen2.5:7b")
    get_settings.cache_clear()

    with pytest.raises(ValueError, match="INFERENCE_API_BASE"):
        structured_completion([{"role": "user", "content": "hi"}], _SampleResult)


def test_instructor_retries_on_validation_error_up_to_3_times(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()

    invalid_args = {
        "summary": "Bad count",
        "count": 0,  # violates Field(ge=1)
        "confidence": 0.5,
        "approved": True,
        "items": [],
    }
    valid_args = {
        "summary": "Recovered",
        "count": 1,
        "confidence": 0.9,
        "approved": True,
        "items": [{"title": "Done", "priority": "Low", "assignee": None}],
    }

    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            side_effect=[
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", invalid_args)),
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", invalid_args)),
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", invalid_args)),
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", valid_args)),
            ]
        )

        result = structured_completion(
            [{"role": "user", "content": "hi"}],
            _SampleResult,
        )

    assert route.call_count == 4  # 1 initial + 3 retries
    assert result.summary == "Recovered"


def test_instructor_raises_after_exceeding_3_validation_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()

    invalid_args = {
        "summary": "Always invalid",
        "count": 0,
        "confidence": 0.5,
        "approved": True,
        "items": [],
    }

    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                200, json=_json_answer("llama-3.3-70b-versatile", invalid_args)
            )
        )

        with pytest.raises(InstructorRetryException):
            structured_completion(
                [{"role": "user", "content": "hi"}],
                _SampleResult,
            )

    assert route.call_count == 4


def test_rate_limit_429_triggers_exponential_backoff_and_recovers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()

    sleeps: list[float] = []
    monkeypatch.setattr("app.services.llm_client.time.sleep", sleeps.append)

    valid_args = {
        "summary": "After backoff",
        "count": 1,
        "confidence": 0.9,
        "approved": True,
        "items": [{"title": "Task", "priority": "Medium", "assignee": None}],
    }

    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            side_effect=[
                httpx.Response(429, json={"error": {"message": "rate limit"}}),
                httpx.Response(
                    429,
                    json={"error": {"message": "rate limit"}},
                    headers={"Retry-After": "3"},
                ),
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", valid_args)),
            ]
        )

        result = structured_completion(
            [{"role": "user", "content": "hi"}],
            _SampleResult,
        )

    assert route.call_count == 3
    assert len(sleeps) == 2
    assert sleeps[0] > 0
    assert sleeps[1] >= 3.0
    assert result.summary == "After backoff"


def test_rate_limit_429_raises_when_retries_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()

    sleeps: list[float] = []
    monkeypatch.setattr("app.services.llm_client.time.sleep", sleeps.append)

    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(429, json={"error": {"message": "rate limit"}})
        )

        with pytest.raises(openai.RateLimitError):
            structured_completion(
                [{"role": "user", "content": "hi"}],
                _SampleResult,
            )

    assert route.call_count == 4
    assert len(sleeps) == 3
    assert sleeps == sorted(sleeps)


def test_secrets_and_messages_are_not_logged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-super-secret-api-key")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()

    valid_args = {
        "summary": "Ok",
        "count": 1,
        "confidence": 0.9,
        "approved": True,
        "items": [{"title": "Task", "priority": "Medium", "assignee": None}],
    }

    with caplog.at_level(logging.DEBUG), respx.mock() as mock:
        mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", valid_args))
        )
        structured_completion(
            [{"role": "user", "content": "TOP_SECRET_TRANSCRIPT_TEXT"}],
            _SampleResult,
        )

    assert "gsk-super-secret-api-key" not in caplog.text
    assert "TOP_SECRET_TRANSCRIPT_TEXT" not in caplog.text


# --- WBS-12.4 audit fixes -------------------------------------------------------------------

_VALID_ARGS = {
    "summary": "Recovered",
    "count": 1,
    "confidence": 0.9,
    "approved": True,
    "items": [{"title": "Task", "priority": "Medium", "assignee": None}],
}


def _cloud_env(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("INFERENCE_API_BASE", "https://api.example.com/v1")
    monkeypatch.setenv("INFERENCE_API_KEY", "gsk-secret")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()
    sleeps: list[float] = []
    monkeypatch.setattr("app.services.llm_client.time.sleep", sleeps.append)
    return sleeps


@pytest.mark.parametrize(
    "first_failure",
    [
        httpx.Response(503, json={"error": {"message": "over capacity"}}),
        httpx.ConnectError("connection reset"),
    ],
    ids=["http-503", "connect-error"],
)
def test_transient_provider_errors_are_retried_with_backoff(
    monkeypatch: pytest.MonkeyPatch, first_failure: object
) -> None:
    sleeps = _cloud_env(monkeypatch)
    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            side_effect=[
                first_failure,
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", _VALID_ARGS)),
            ]
        )
        result = structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert route.call_count == 2
    assert len(sleeps) == 1
    assert result.summary == "Recovered"


def _groq_unparsable_output(code: str, message: str) -> httpx.Response:
    return httpx.Response(
        400,
        json={
            "error": {
                "message": message,
                "type": "invalid_request_error",
                "code": code,
                "failed_generation": "MODEL_OUTPUT_THAT_MUST_NOT_BE_LOGGED",
            }
        },
    )


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("json_validate_failed", "Failed to generate JSON. Please adjust your prompt."),
        ("json_validate_failed", "Failed to validate JSON. Please adjust your prompt."),
        ("tool_use_failed", "Failed to call a function. Please adjust your prompt."),
        (
            "output_parse_failed",
            "Parsing failed. The model generated output that could not be parsed.",
        ),
    ],
    ids=["generate-json", "validate-json", "tool-use", "output-parse"],
)
def test_groq_unparsable_structured_output_is_retried(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, code: str, message: str
) -> None:
    sleeps = _cloud_env(monkeypatch)
    with caplog.at_level(logging.DEBUG), respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            side_effect=[
                _groq_unparsable_output(code, message),
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", _VALID_ARGS)),
            ]
        )
        result = structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert route.call_count == 2
    assert len(sleeps) == 1
    assert result.summary == "Recovered"
    assert "MODEL_OUTPUT_THAT_MUST_NOT_BE_LOGGED" not in caplog.text


def test_groq_unparsable_structured_output_gives_up_after_the_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _cloud_env(monkeypatch)
    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=_groq_unparsable_output(
                "json_validate_failed", "Failed to generate JSON. Please adjust your prompt."
            )
        )
        with pytest.raises(openai.BadRequestError):
            structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert route.call_count == MAX_RATE_LIMIT_RETRIES + 1


def test_other_400_codes_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = _cloud_env(monkeypatch)
    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                400,
                json={
                    "error": {
                        "message": "The model does not exist.",
                        "type": "invalid_request_error",
                        "code": "model_not_found",
                    }
                },
            )
        )
        with pytest.raises(openai.BadRequestError):
            structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert route.call_count == 1
    assert sleeps == []


def test_client_errors_other_than_429_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = _cloud_env(monkeypatch)
    with respx.mock() as mock:
        route = mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(400, json={"error": {"message": "bad request"}})
        )
        with pytest.raises(openai.BadRequestError):
            structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert route.call_count == 1
    assert sleeps == []


# --- Token usage in the log (D4 in docs/test-runs/2026-12-19-e2e-cloud.md) -----------------


def _usage_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "app.services.llm_client" and "tokens" in r.msg]


def test_each_call_logs_its_token_usage_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _cloud_env(monkeypatch)

    with caplog.at_level(logging.INFO), respx.mock() as mock:
        mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", _VALID_ARGS))
        )
        structured_completion(
            [{"role": "user", "content": "TOP_SECRET_TRANSCRIPT_TEXT"}],
            _SampleResult,
        )

    (record,) = _usage_records(caplog)
    assert record.levelno == logging.INFO
    message = record.getMessage()
    assert "llama-3.3-70b-versatile" in message
    assert "prompt_tokens=10" in message
    assert "completion_tokens=8" in message
    assert "total_tokens=18" in message
    assert "TOP_SECRET_TRANSCRIPT_TEXT" not in caplog.text
    assert "Recovered" not in caplog.text  # nor the model's answer
    assert "gsk-secret" not in caplog.text


def test_token_usage_counts_the_validation_retries_too(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _cloud_env(monkeypatch)
    invalid_args = {**_VALID_ARGS, "count": 0}  # violates Field(ge=1)

    with caplog.at_level(logging.INFO), respx.mock() as mock:
        mock.post("https://api.example.com/v1/chat/completions").mock(
            side_effect=[
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", invalid_args)),
                httpx.Response(200, json=_json_answer("llama-3.3-70b-versatile", _VALID_ARGS)),
            ]
        )
        structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    (record,) = _usage_records(caplog)  # one line per call, not per request
    assert "prompt_tokens=20" in record.getMessage()  # both requests were paid for
    assert "completion_tokens=16" in record.getMessage()


def test_a_provider_without_usage_does_not_break_the_call(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _cloud_env(monkeypatch)
    answer = _json_answer("llama-3.3-70b-versatile", _VALID_ARGS)
    del answer["usage"]

    with caplog.at_level(logging.INFO), respx.mock() as mock:
        mock.post("https://api.example.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=answer)
        )
        result = structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert result.summary == "Recovered"
    (record,) = _usage_records(caplog)
    assert "unknown" in record.getMessage()


def test_stub_mode_logs_no_token_usage(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "stub")
    get_settings.cache_clear()

    with caplog.at_level(logging.INFO):
        structured_completion([{"role": "user", "content": "hi"}], _SampleResult)

    assert _usage_records(caplog) == []


# --- Stub values for every field type, and Retry-After parsing (WBS-12.4: coverage) ---


class _Colour(Enum):
    RED = "red"
    BLUE = "blue"


class _TreeNode(BaseModel):
    name: str
    children: list["_TreeNode"]


class _AllFieldTypes(BaseModel):
    either: int | str
    maybe: int | None
    colour: _Colour
    stage: Literal["todo", "done"]
    mapping: dict[str, int]
    tags: set[str]
    frozen: frozenset[str]
    notes: list[Annotated[str, "note"]]
    created: list[str] = Field(default_factory=lambda: ["from-factory"])
    count_gt: int = Field(gt=5)
    ratio_ge: float = Field(ge=0.7)
    ratio_gt: float = Field(gt=1.0)
    plain_ratio: float
    anything: Any
    tree: _TreeNode


def test_stub_mode_builds_a_valid_value_for_every_field_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "stub")
    get_settings.cache_clear()

    result = structured_completion([{"role": "user", "content": "x"}], _AllFieldTypes)

    assert result.either == 1
    assert result.maybe is None
    assert result.colour is _Colour.RED
    assert result.stage == "todo"
    assert result.mapping == {}
    assert result.tags == set()
    assert result.frozen == frozenset()
    assert result.notes == ["stub-notes"]
    assert result.created == ["from-factory"]
    assert result.count_gt == 6
    assert result.ratio_ge == 0.7
    assert result.ratio_gt == pytest.approx(1.1)
    assert result.plain_ratio == 0.5
    assert result.anything is None
    assert result.tree.name == "stub-name"
    assert result.tree.children == []  # a recursive model stops instead of looping


def test_llm_backoff_ignores_a_retry_after_header_that_is_not_a_number() -> None:
    def _error(headers: dict[str, str]) -> openai.RateLimitError:
        request = httpx.Request("POST", "https://llm.example.test/v1/chat/completions")
        response = httpx.Response(429, headers=headers, request=request)
        return openai.RateLimitError("rate limited", response=response, body=None)

    not_a_number = _error({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
    no_header = _error({})
    assert _compute_backoff_seconds(0, not_a_number) == _compute_backoff_seconds(0, no_header)
