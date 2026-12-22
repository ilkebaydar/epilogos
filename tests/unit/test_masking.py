"""WBS-7.1: PII/secret masking (FR-20, FR-21, NFR-03; AC-14, AC-15, AC-39). Pure, no DB."""

import json
import logging
import random
from collections.abc import Callable
from pathlib import Path

import pytest

from app.pipeline.masking import MaskResult, _resolve_overlaps, _Span, mask_text, mask_texts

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


# --- secrets as speech-to-text writes them (issue #58) ----------------------------------------


@pytest.mark.parametrize(
    ("text", "expected", "kind"),
    [
        # The rows of issue #58.
        ("send it to team-lead@example.com", "send it to [e-mail masked]", "email"),
        ("send it to team-lead at example.com", "send it to [e-mail masked]", "email"),
        ("send it to team lead at example dot com", "send it to [e-mail masked]", "email"),
        ("the password is hunter2", "the password is [password masked]", "password"),
        ("the password is: hunter2", "the password is: [password masked]", "password"),
        (
            "the temporary password is, hunter2",
            "the temporary password is, [password masked]",
            "password",
        ),
        ("password, hunter2", "password, [password masked]", "password"),
        ("the token is, abc123def456ghi", "the token is, [token masked]", "token"),
        ("the API key is sk-demo1234567890abcdef", "the API key is [API key masked]", "api_key"),
        (
            "the API key is s k dash demo1234567890abcdef",
            "the API key is [API key masked]",
            "api_key",
        ),
        # Other light punctuation between the cue and the value.
        ("the password is... hunter2", "the password is... [password masked]", "password"),
        ("the password is… hunter2", "the password is… [password masked]", "password"),
        ("the password — hunter2", "the password — [password masked]", "password"),
        (
            "The password for the staging db, hunter2, is new.",
            "The password for the staging db, [password masked], is new.",
            "password",
        ),
        ("API key, Zx81Lq0pT7mWv3Ny", "API key, [API key masked]", "api_key"),
    ],
)
def test_secret_in_spoken_form_is_masked(text: str, expected: str, kind: str) -> None:
    result = mask_text(text)
    assert result.text == expected
    assert result.counts == _only(kind)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ask alice at example dot com today.", "Ask [e-mail masked] today."),
        ("Mail Alice At Example Dot Com.", "Mail [e-mail masked]."),
        ("it is ayşe dot kaya at example dot com dot tr", "it is [e-mail masked]"),
        ("cc qa underscore team at my-site.co.uk please", "cc [e-mail masked] please"),
        ("My email is john smith at example dot com.", "My email is [e-mail masked]."),
        ("write to alice@example dot com", "write to [e-mail masked]"),
        ("write to alice @ example.com", "write to [e-mail masked]"),
        (
            "send it to alice at example.com and bob at example.org.",
            "send it to [e-mail masked] and [e-mail masked].",
        ),
    ],
)
def test_spoken_email_is_masked_without_the_words_around_it(text: str, expected: str) -> None:
    assert mask_text(text).text == expected


def test_written_email_with_turkish_letters_is_masked_whole() -> None:
    assert mask_text("mail ayşe.çelik@example.com now").text == "mail [e-mail masked] now"


@pytest.mark.parametrize(
    "text",
    [
        "Let's meet at noon.",
        "We start at 10.30 at the office.",
        "Have a look at the dot files.",
        "Take a look at example.com before the call.",
        "The dashboard is hosted at status.example.com for now.",
        "You can find it at example dot com.",
        "Sign up at www.example.com today.",
        "The bug is at models.py line 40.",
        "He works at Example. Come on Friday.",
        "The API at api.example.com is down.",
        "We looked at the docs and at example.ai too.",
    ],
)
def test_ordinary_at_is_not_an_email(text: str) -> None:
    assert mask_text(text).text == text


@pytest.mark.parametrize(
    "text",
    [
        "What was the password, Furkan?",  # a name after a comma is someone being spoken to
        "The password, however, still works.",
        "The form has login, password, 2 buttons and a link.",
        "The token, I think, is expired.",
        "We need a password-protected page.",
    ],
)
def test_comma_after_the_cue_keeps_ordinary_words(text: str) -> None:
    assert mask_text(text).text == text


@pytest.mark.parametrize(
    ("text", "expected", "kind"),
    [
        ("use S.K. dash demo1234567890abcdef", "use [API key masked]", "api_key"),
        ("use g s k underscore demo1234567890abcdef", "use [API key masked]", "api_key"),
        ("use g h p underscore demo1234567890abcdef", "use [token masked]", "token"),
    ],
)
def test_key_with_a_spelled_out_prefix_is_masked(text: str, expected: str, kind: str) -> None:
    result = mask_text(text)
    assert result.text == expected
    assert result.counts == _only(kind)


@pytest.mark.parametrize(
    "text",
    [
        "the API key is s k dash d e m o 1 2 3 4 5 6 7 8",
        "the API key is s k dash demo one two three four",
        "the password is h u n t e r 2",
    ],
)
def test_known_limit_a_value_spelled_letter_by_letter_is_not_masked(text: str) -> None:
    # Documents what is NOT covered (issue #58, Design Spec). If this fails because such a value
    # is masked now, move the case to the tests above.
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


def test_masking_the_seeded_set_twice_changes_nothing_more() -> None:
    for text in [c["text"] for c in DATA["secret_cases"]] + DATA["clean_cases"]:
        once = mask_text(text).text
        assert mask_text(once).text == once


@pytest.mark.parametrize("placeholder", list(PLACEHOLDER.values()))
def test_placeholders_after_a_cue_are_left_alone(placeholder: str) -> None:
    cues = ["password is", "password is,", "password,", "password is -", "password is...",
            "token:", "token is,", "api key =", "Bearer", "send it to"]
    for cue in cues:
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


@pytest.mark.parametrize(
    "text",
    [
        "a dot " * 20_000,
        "to alice " * 20_000,
        "x at " + "a." * 30_000,
        "password" + " " * 20_000 + "x",
        "password , " * 10_000,
        "s . " * 20_000,
    ],
    ids=["dots", "names", "domain", "spaces", "commas", "letters"],
)
def test_repetitive_text_does_not_slow_masking_down(text: str) -> None:
    import time

    start = time.perf_counter()
    mask_text(text)
    assert time.perf_counter() - start < 2.0  # a backtracking regex needs up to a minute here


def test_many_secrets_do_not_slow_the_overlap_check_down() -> None:
    import time

    spans = [_Span(i * 10, i * 10 + 5, "token", 0) for i in range(20_000)]
    start = time.perf_counter()
    kept = _resolve_overlaps(spans)
    assert time.perf_counter() - start < 2.0  # comparing every pair takes far longer
    assert kept == spans


def test_overlaps_are_resolved_as_if_every_pair_was_compared() -> None:
    def compare_all(spans: list[_Span]) -> list[_Span]:
        kept: list[_Span] = []
        for span in sorted(spans, key=lambda s: (s.priority, s.start, s.start - s.end)):
            if all(span.end <= k.start or span.start >= k.end for k in kept):
                kept.append(span)
        return sorted(kept, key=lambda s: s.start)

    rng = random.Random(71)
    for _ in range(3_000):
        spans = []
        for _ in range(rng.randint(0, 12)):
            start = rng.randint(0, 40)
            end = start + rng.randint(1, 12)
            spans.append(_Span(start, end, rng.choice(KINDS), rng.randint(0, 2)))
        assert _resolve_overlaps(spans) == compare_all(spans), spans


# --- secrets split over two transcript segments: mask_texts -------------------------------------


def _alone(texts: list[str]) -> list[str]:
    return [mask_text(t).text for t in texts]


@pytest.mark.parametrize(
    ("texts", "expected", "kind"),
    [
        (["The password is", "hunter2"], ["The password is", "[password masked]"], "password"),
        (["The password", "is hunter2."], ["The password", "is [password masked]."], "password"),
        (["The password is,", "Hunter2, ok?"], ["The password is,", "[password masked], ok?"],
         "password"),
        # Speech-to-text may end the first segment with a full stop only because it ends there.
        (["The password is.", "hunter2"], ["The password is.", "[password masked]"], "password"),
        (["the password was. ", " hunter2"], ["the password was. ", " [password masked]"],
         "password"),
        (["The password is...", "hunter2"], ["The password is...", "[password masked]"],
         "password"),
        (["The password is", "", "hunter2"], ["The password is", "", "[password masked]"],
         "password"),
        (["The password", "for staging", "is hunter2"],
         ["The password", "for staging", "is [password masked]"], "password"),
        (["The token is", "abc123def456ghi"], ["The token is", "[token masked]"], "token"),
        (["The API key is", "s k dash demo1234567890abcdef"],
         ["The API key is", "[API key masked]"], "api_key"),
        (["The API key is s k dash", "demo1234567890abcdef"],
         ["The API key is [API key masked]", "[API key masked]"], "api_key"),
        # A secret that covers both segments: a placeholder in each, counted once.
        (["Send it to team lead at example", "dot com please"],
         ["Send it to [e-mail masked]", "[e-mail masked] please"], "email"),
    ],
)
def test_secret_split_over_segments_is_masked(
    texts: list[str], expected: list[str], kind: str
) -> None:
    masked, counts = mask_texts(texts)
    assert masked == expected
    assert counts == {k: int(k == kind) for k in KINDS}


@pytest.mark.parametrize(
    "texts",
    [
        ["The password is", "Okay, let's move on"],
        ["The password is", " Okay, let's move on"],
        ["The password is", "Friday's build is broken"],
        ["The password was", "Yunus, can you check?"],
        ["I forgot what the password is.", "Winter is coming"],
        ["I know what the password is.", "Then we can start"],
        ["The token is", "stored in the vault"],
        ["See you at", "noon dot"],
        ["Nothing to hide", "", "here"],
    ],
)
def test_ordinary_words_in_the_next_segment_stay_readable(texts: list[str]) -> None:
    assert mask_texts(texts) == (texts, dict.fromkeys(KINDS, 0))


def test_mask_texts_of_nothing() -> None:
    assert mask_texts([]) == ([], dict.fromkeys(KINDS, 0))
    assert mask_texts([""]) == ([""], dict.fromkeys(KINDS, 0))


def test_secrets_inside_one_segment_are_masked_and_counted_as_by_mask_text() -> None:
    texts = [c["text"] for c in DATA["secret_cases"]]
    masked, counts = mask_texts(texts)
    assert masked == _alone(texts)
    assert counts == {k: sum(mask_text(t).counts[k] for t in texts) for k in KINDS}


def test_clean_sentences_next_to_each_other_get_no_new_mask() -> None:
    clean = DATA["clean_cases"]
    for first in clean:
        for second in clean:
            assert mask_texts([first, second])[0] == _alone([first, second])


def _splits(text: str) -> list[list[str]]:
    words = text.split(" ")
    return [[" ".join(words[:i]), " ".join(words[i:])] for i in range(1, len(words))]


def test_no_seeded_secret_is_left_wherever_its_sentence_is_split() -> None:
    before = after = 0
    for case in DATA["secret_cases"]:
        for texts in _splits(case["text"]):
            masked = " ".join(mask_texts(texts)[0])
            for secret in case["secrets"]:
                before += secret["value"] in " ".join(_alone(texts))
                after += secret["value"] in masked
    assert before > 0  # the splits do hide secrets from mask_text
    assert after == 0


def test_masking_split_texts_twice_changes_nothing_more() -> None:
    for text in [c["text"] for c in DATA["secret_cases"]] + DATA["clean_cases"]:
        for texts in _splits(text):
            once = mask_texts(texts)[0]
            assert mask_texts(once) == (once, dict.fromkeys(KINDS, 0))


@pytest.mark.parametrize(
    "texts",
    [
        ["The password is", "uh", "hunter2"],  # a filler between the cue and the value
        ["What's the password?", "hunter2"],  # question and answer
        ["The password is", "Winter"],  # an ordinary word as the password
    ],
)
def test_known_limit_of_split_secrets(texts: list[str]) -> None:
    # Documents what is NOT covered. If this fails because the value is masked now, move the case
    # to the tests above.
    assert mask_texts(texts)[0] == texts


def test_mask_texts_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        mask_texts(["the password is", "hunter22"])
    assert caplog.records == []


def test_a_long_meeting_in_segments_is_masked_quickly() -> None:
    import time

    texts = (DATA["clean_cases"] + [c["text"] for c in DATA["secret_cases"]]) * 20
    assert len(texts) > 2_000  # more than a 90 min meeting, and half of them with a secret
    start = time.perf_counter()
    mask_texts(texts)
    assert time.perf_counter() - start < 4.0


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
