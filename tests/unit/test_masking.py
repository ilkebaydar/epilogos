"""WBS-7.1: PII/secret masking (FR-20, FR-21, NFR-03; AC-14, AC-15, AC-39). Pure, no DB."""

import json
import logging
from collections.abc import Callable
from pathlib import Path

import pytest

from app.pipeline.masking import MaskResult, mask_text

KINDS = ("email", "api_key", "token", "password")
PLACEHOLDER = {
    "email": "[e-mail masked]",
    "api_key": "[API key masked]",
    "token": "[token masked]",
    "password": "[password masked]",
}
DATA = json.loads((Path(__file__).parent / "data" / "masking_seeded.json").read_text("utf-8"))


def _only(kind: str, n: int = 1) -> dict[str, int]:
    return {k: (n if k == kind else 0) for k in KINDS}


# --- result shape -----------------------------------------------------------------------------


def test_clean_text_is_returned_unchanged_with_zero_counts() -> None:
    result = mask_text("Ali will fix the login bug by Friday.")
    assert isinstance(result, MaskResult)
    assert result.text == "Ali will fix the login bug by Friday."
    assert result.counts == {"email": 0, "api_key": 0, "token": 0, "password": 0}


def test_counts_always_have_exactly_the_four_keys() -> None:
    assert set(mask_text("").counts) == set(KINDS)
    assert set(mask_text("mail a@example.com").counts) == set(KINDS)


# --- standard formats (each must be found: NFR-03 "standard-format values") ------------------


@pytest.mark.parametrize(
    ("secret", "kind"),
    [
        ("alice@example.com", "email"),
        ("ops+alerts@example.co.uk", "email"),
        ("J.Doe@Example.COM", "email"),
        ("sk-FAKEa1b2c3d4e5f6g7h8i9j0", "api_key"),
        ("sk-proj-FAKE9x8w7v6u5t4s3r2q1p0", "api_key"),
        ("sk_test_FAKE4eC39HqLyjWDarjtT1zdp7dc", "api_key"),
        ("gsk_FAKE8hJ2kL9mN3pQ5rS7tU1vW4xY6zA0bC", "api_key"),
        ("AKIAIOSFODNN7EXAMPLE", "api_key"),
        ("AIzaSyFAKE-1234567890abcdefghijKLMNOP", "api_key"),
        ("hf_FAKEabcdEFGHijklMNOPqrstUVWXyz123456", "api_key"),
        ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.FAKEsig_4fwpMeJf36POk6yJV", "token"),
        ("ghp_FAKE1a2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p", "token"),
        ("github_pat_FAKE11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz", "token"),
        ("xox" + "b-FAKE000000-0000000000-abcdefghijkl", "token"),  # split: no Slack-like literal
        ("3f786850e387550fdab836ed7e6dc881de23001b", "token"),  # long hex
        ("Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5MEFCQ0RFRkdISUpL", "token"),  # long base64
    ],
)
def test_standard_format_is_masked_with_its_placeholder(secret: str, kind: str) -> None:
    result = mask_text(f"Please do not share {secret} with anyone.")
    assert secret not in result.text
    assert result.text == f"Please do not share {PLACEHOLDER[kind]} with anyone."
    assert result.counts == _only(kind)


# --- spoken cues ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected", "kind"),
    [
        ("The password is hunter22.", "The password is [password masked].", "password"),
        ("password: S3cure-Pass_99", "password: [password masked]", "password"),
        ('my password is "blueOcean42" ok', 'my password is "[password masked]" ok', "password"),
        (
            "The password for the staging database is Pg_stage_7781 so use that.",
            "The password for the staging database is [password masked] so use that.",
            "password",
        ),
        ("the API key is Zx81Lq0pT7mWv3Ny now", "the API key is [API key masked] now", "api_key"),
        ("api_key=FAKEk3y-9921-alpha-77", "api_key=[API key masked]", "api_key"),
        ("refresh token: rT9kLm2Qx7Vb4Np8", "refresh token: [token masked]", "token"),
        ("Bearer Q2xhdWRlRmFrZVRva2VuMTIz", "Bearer [token masked]", "token"),
        # "is"/"was" followed by ":", "=" or a dash (review of #23: these leaked).
        ("The password is: Winter2026!", "The password is: [password masked]", "password"),
        (
            "the API key is: a8f3k29dk3mf93kd",
            "the API key is: [API key masked]",
            "api_key",
        ),
        ("token was = abcdef123456", "token was = [token masked]", "token"),
        ("password is - Winter2026!", "password is - [password masked]", "password"),
        ("password was – Winter2026!", "password was – [password masked]", "password"),
    ],
)
def test_value_after_a_spoken_cue_is_masked(text: str, expected: str, kind: str) -> None:
    result = mask_text(text)
    assert result.text == expected
    assert result.counts == _only(kind)


@pytest.mark.parametrize(
    "password",
    ["hunter22", "Kedi2024!", "Tr0ub4dor&3", "88214573", "blueOcean", "correcthorsebatterystaple"],
)
def test_password_needs_a_digit_symbol_mixed_case_or_passphrase_length(password: str) -> None:
    # Rule C (Abdul): digit, symbol or MixedCase, or >= 12 characters (passphrases).
    assert mask_text(f"the password is {password} ok").text == "the password is [password masked] ok"


@pytest.mark.parametrize(
    "text",
    [
        "The password is the same as last sprint.",
        "The password is wrong, I tried it twice.",
        "The admin password was changed yesterday.",
        "The password is somewhere in Slack.",
        "The password is pending approval.",
    ],
)
def test_short_ordinary_word_after_password_cue_stays_readable(text: str) -> None:
    assert mask_text(text).text == text


def test_cue_followed_by_an_ordinary_word_is_not_a_token_or_key() -> None:
    for text in [
        "The secret is to write the tests first.",
        "I think the token is expired, check the logs.",
        "The API key is stored in the environment.",
    ]:
        assert mask_text(text).text == text


# --- several secrets, counting, idempotence (FR-21 re-masks text that is already masked) -----


def test_every_secret_in_a_sentence_is_masked_and_counted_once() -> None:
    text = (
        "Send alice@example.com and bob@example.org the key sk-FAKEz9y8x7w6v5u4t3s2r1q0p9o8, "
        "the token eyJhbGciOiJIUzI1NiJ9.payload123.sig456 and the password is Lale1905."
    )
    result = mask_text(text)
    assert result.text == (
        "Send [e-mail masked] and [e-mail masked] the key [API key masked], "
        "the token [token masked] and the password is [password masked]."
    )
    assert result.counts == {"email": 2, "api_key": 1, "token": 1, "password": 1}


def test_masking_twice_changes_nothing_more() -> None:
    once = mask_text("password is SuperSecret99, token: rT9kLm2Qx7Vb4Np8, mail a@example.com")
    twice = mask_text(once.text)
    assert twice.text == once.text
    assert twice.counts == {k: 0 for k in KINDS}


@pytest.mark.parametrize("placeholder", list(PLACEHOLDER.values()))
def test_placeholders_after_a_cue_are_left_alone(placeholder: str) -> None:
    for cue in ["password is", "token:", "api key =", "Bearer"]:
        text = f"the {cue} {placeholder}."
        assert mask_text(text).text == text


# --- teammates' inputs (İlke's extract/export tests run against this module) -----------------


def test_strings_used_by_extract_and_export_tests() -> None:
    desc = mask_text("Use key sk-test1234567890abcdef and password is SuperSecret99")
    assert desc.text == "Use key [API key masked] and password is [password masked]"
    assert mask_text("Rotate token eyJhbGciOiJIUzI1NiJ9.payload123.sig456").text == (
        "Rotate token [token masked]"
    )
    assert mask_text("Rotate key sk-secret1234567890").text == "Rotate key [API key masked]"
    assert mask_text("alice@example.com").text == "[e-mail masked]"


# --- irreversible, never logged ---------------------------------------------------------------


def test_original_value_is_not_kept_anywhere_in_the_result() -> None:
    result = mask_text("the password is hunter22 and mail alice@example.com")
    dumped = result.model_dump_json() + repr(result) + str(result)
    assert "hunter22" not in dumped
    assert "alice@example.com" not in dumped


def test_nothing_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        mask_text("the password is hunter22 and mail alice@example.com")
    assert caplog.records == []


def test_a_long_transcript_is_masked_quickly() -> None:
    import time

    text = " ".join(DATA["clean_cases"] + [c["text"] for c in DATA["secret_cases"]]) * 40
    start = time.perf_counter()
    mask_text(text)
    assert time.perf_counter() - start < 2.0  # ~90 min meeting is far smaller than this


# --- NFR-03: recall >= 90 % on the seeded set, precision reported -----------------------------


def _score() -> tuple[float, float, int, int, int]:
    true_pos = false_pos = total = 0
    for case in DATA["secret_cases"]:
        result = mask_text(case["text"])
        found = sum(1 for s in case["secrets"] if s["value"] not in result.text)
        total += len(case["secrets"])
        true_pos += found
        false_pos += max(0, sum(result.counts.values()) - found)
    for text in DATA["clean_cases"]:
        false_pos += sum(mask_text(text).counts.values())
    recall = true_pos / total
    precision = true_pos / (true_pos + false_pos) if true_pos + false_pos else 1.0
    return recall, precision, true_pos, false_pos, total


def test_seeded_set_recall_is_at_least_90_percent_and_precision_is_reported(
    record_property: Callable[[str, object], None],
) -> None:
    recall, precision, true_pos, false_pos, total = _score()
    record_property("masking_recall", round(recall, 4))
    record_property("masking_precision", round(precision, 4))
    print(  # shown with `pytest -s`; copied into the Test Spec (NFR-03)
        f"\nNFR-03 masking: recall {recall:.1%} ({true_pos}/{total}), "
        f"precision {precision:.1%} ({false_pos} false positives, "
        f"{len(DATA['clean_cases'])} clean sentences)"
    )
    assert recall >= 0.90
