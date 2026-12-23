"""OpenAI-compatible structured LLM client backed by Instructor (WBS-8.0)."""

import logging
import time
import types
from collections.abc import Sequence
from enum import Enum
from typing import Annotated, Any, Literal, TypeVar, Union, get_args, get_origin

import httpx
import instructor
import openai
from pydantic import BaseModel
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

DEFAULT_TEMPERATURE = 0.1
MAX_VALIDATION_RETRIES = 3
MAX_RATE_LIMIT_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 30.0
REQUEST_TIMEOUT_SECONDS = 60.0
# Transient provider answers retried with the same backoff as a 429 (cloud demo robustness).
_TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
# Groq answers 400 with one of these codes when the model's structured output could not be
# parsed ("Failed to generate JSON", "Parsing failed", ...). The same request usually passes on
# the next try, so they are retried like the transient codes above.
_UNPARSABLE_OUTPUT_CODES = frozenset(
    {"json_validate_failed", "tool_use_failed", "output_parse_failed"}
)


def structured_completion(messages: list[dict[str, Any]], response_model: type[T]) -> T:
    """Run a structured chat completion and validate the output into ``response_model``."""
    settings = get_settings()
    if settings.inference_mode == "stub":
        return _build_stub_model(response_model)

    api_key, base_url, model = _resolve_client_config(settings)

    with httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS) as http_client:
        raw_client = openai.OpenAI(
            api_key=api_key,
            base_url=base_url,
            max_retries=0,
            http_client=http_client,
        )
        client = instructor.from_openai(raw_client, mode=_structured_output_mode(settings))
        return _call_with_rate_limit_backoff(
            client=client,
            model=model,
            messages=messages,
            response_model=response_model,
        )


def _structured_output_mode(settings: Settings) -> instructor.Mode:
    """How the model is asked for the structured answer, per inference mode.

    Cloud: a JSON schema. With tool calls, gpt-oss-120b on Groq often skips or misnames the call
    when a chunk has nothing to extract, and Groq answers 400 "Parsing failed".
    Local: tool calls. On Ollama, qwen2.5:7b found fewer items when held to a JSON schema.
    """
    if settings.inference_mode == "cloud":
        return instructor.Mode.JSON_SCHEMA
    return instructor.Mode.TOOLS


def _resolve_client_config(settings: Settings) -> tuple[str, str | None, str]:
    model = settings.llm_model.strip()
    if not model:
        raise ValueError("LLM_MODEL must be configured when inference_mode is not 'stub'")

    api_key = settings.inference_api_key.get_secret_value().strip()
    base_url = settings.inference_api_base.strip() or None

    if settings.inference_mode == "cloud":
        if not api_key:
            raise ValueError("INFERENCE_API_KEY must be configured in cloud mode")
        if not base_url:
            # Without it the OpenAI SDK falls back to api.openai.com and would send the key and
            # the masked transcript to a provider nobody configured.
            raise ValueError("INFERENCE_API_BASE must be configured in cloud mode")
        return api_key, base_url, model

    if not base_url:
        raise ValueError("INFERENCE_API_BASE must be configured in local mode")
    return api_key or "local", base_url, model


def _call_with_rate_limit_backoff(
    *,
    client: Any,
    model: str,
    messages: list[dict[str, Any]],
    response_model: type[T],
) -> T:
    for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
        try:
            result, completion = client.chat.completions.create_with_completion(
                model=model,
                messages=messages,
                response_model=response_model,
                temperature=DEFAULT_TEMPERATURE,
                max_retries=MAX_VALIDATION_RETRIES,
            )
            _log_usage(model, completion)
            return result
        except Exception as exc:
            api_err = _extract_api_error(exc)
            if api_err is None:
                raise  # e.g. InstructorRetryException after the validation retries
            if not _is_transient(api_err):
                raise api_err from exc
            if attempt >= MAX_RATE_LIMIT_RETRIES:
                raise api_err from exc
            delay = _compute_backoff_seconds(attempt, api_err)
            logger.warning(
                "LLM provider error (%s); retrying attempt %d/%d in %.2fs",
                _describe(api_err),
                attempt + 1,
                MAX_RATE_LIMIT_RETRIES,
                delay,
            )
            time.sleep(delay)

    raise AssertionError("Unreachable rate-limit retry loop termination")


def _log_usage(model: str, completion: Any) -> None:
    """Token counts of one structured call, validation retries included (Instructor adds them
    up). Numbers only: never the messages or the answer (AGENTS.md §3)."""
    usage = getattr(completion, "usage", None)
    if usage is None:
        logger.info("LLM call: model=%s, tokens unknown (the provider sent no usage)", model)
        return
    logger.info(
        "LLM call: model=%s, prompt_tokens=%s, completion_tokens=%s, total_tokens=%s",
        model,
        getattr(usage, "prompt_tokens", None),
        getattr(usage, "completion_tokens", None),
        getattr(usage, "total_tokens", None),
    )


def _extract_api_error(exc: BaseException) -> openai.APIError | None:
    """The OpenAI SDK error behind ``exc`` (Instructor may wrap it), or None."""
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (openai.APIStatusError, openai.APIConnectionError)):
            return current
        current = current.__cause__ or current.__context__
    return None


def _is_transient(err: openai.APIError) -> bool:
    if isinstance(err, openai.APIConnectionError):  # includes APITimeoutError
        return True
    if not isinstance(err, openai.APIStatusError):
        return False
    if err.status_code in _TRANSIENT_STATUS_CODES:
        return True
    return err.status_code == 400 and err.code in _UNPARSABLE_OUTPUT_CODES


def _describe(err: openai.APIError) -> str:
    # Status and error code only: the message body may carry the model's output
    # ("failed_generation"), which can quote the transcript.
    if isinstance(err, openai.APIStatusError):
        return f"HTTP {err.status_code} {err.code}" if err.code else f"HTTP {err.status_code}"
    return err.__class__.__name__


def _compute_backoff_seconds(attempt: int, err: openai.APIError) -> float:
    delay = min(INITIAL_BACKOFF_SECONDS * (2**attempt), MAX_BACKOFF_SECONDS)
    response = getattr(err, "response", None)
    if response is not None:
        retry_after = response.headers.get("retry-after")
        if retry_after is not None:
            try:
                parsed = float(retry_after)
            except ValueError:
                parsed = 0.0
            if parsed > 0:
                delay = max(delay, min(parsed, MAX_BACKOFF_SECONDS))
    return delay


def _build_stub_model(
    model_cls: type[T],
    *,
    _seen: frozenset[type[BaseModel]] = frozenset(),
) -> T:
    seen = _seen | {model_cls}
    values: dict[str, Any] = {}
    for field_name, field_info in model_cls.model_fields.items():
        if field_info.default is not PydanticUndefined:
            values[field_name] = field_info.default
        elif field_info.default_factory is not None:
            values[field_name] = field_info.default_factory()
        else:
            values[field_name] = _stub_value_for_type(
                field_info.annotation,
                field_name=field_name,
                field_info=field_info,
                _seen=seen,
            )
    return model_cls(**values)


def _stub_value_for_type(
    annotation: Any,
    *,
    field_name: str,
    field_info: FieldInfo,
    _seen: frozenset[type[BaseModel]],
) -> Any:
    origin = get_origin(annotation)
    if origin is Annotated:
        return _stub_value_for_type(
            get_args(annotation)[0],
            field_name=field_name,
            field_info=field_info,
            _seen=_seen,
        )

    if origin in (Union, types.UnionType):
        args = get_args(annotation)
        if type(None) in args:
            return None
        return _stub_value_for_type(
            args[0],
            field_name=field_name,
            field_info=field_info,
            _seen=_seen,
        )

    if origin is Literal:
        return get_args(annotation)[0]

    if origin in (list, Sequence):
        args = get_args(annotation)
        inner = args[0] if args else str
        if isinstance(inner, type) and issubclass(inner, BaseModel) and inner in _seen:
            return []
        return [
            _stub_value_for_type(
                inner,
                field_name=field_name,
                field_info=field_info,
                _seen=_seen,
            )
        ]

    if origin is dict:
        return {}
    if origin in (set, frozenset):
        return origin()

    if isinstance(annotation, type):
        if issubclass(annotation, BaseModel):
            return _build_stub_model(annotation, _seen=_seen)
        if issubclass(annotation, Enum):
            return next(iter(annotation))
        if issubclass(annotation, bool):
            return False
        if issubclass(annotation, int):
            return _stub_int(field_info)
        if issubclass(annotation, float):
            return _stub_float(field_info)
        if issubclass(annotation, str):
            return f"stub-{field_name}"

    return None


def _stub_int(field_info: FieldInfo) -> int:
    value = 1
    for meta in field_info.metadata:
        ge = getattr(meta, "ge", None)
        gt = getattr(meta, "gt", None)
        if isinstance(ge, (int, float)):
            value = max(value, int(ge))
        if isinstance(gt, (int, float)):
            value = max(value, int(gt) + 1)
    return value


def _stub_float(field_info: FieldInfo) -> float:
    value = 0.5
    for meta in field_info.metadata:
        ge = getattr(meta, "ge", None)
        gt = getattr(meta, "gt", None)
        if isinstance(ge, (int, float)):
            value = max(value, float(ge))
        if isinstance(gt, (int, float)):
            value = max(value, float(gt) + 0.1)
    return value
