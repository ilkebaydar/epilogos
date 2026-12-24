"""PII and secret masking (WBS-7.1, FR-20, FR-21, NFR-03). Pure: no DB, no network, no logging.

``mask_text`` replaces e-mail addresses, API keys, tokens and passwords with fixed placeholders.
Masking is irreversible: the original value is never returned, stored or logged.

How it works: every detector runs on the *original* text and proposes spans. Overlaps are
resolved by priority (a known format beats a spoken cue, which beats the generic
long-random-string rule), then all spans are replaced in one pass. So each secret is counted
once, and a placeholder is never matched again: ``mask_text`` is idempotent, which FR-21 needs
(LLM output and user edits are masked again although they may already contain placeholders).

Speech-to-text writes secrets as they are spoken (issue #58), so these forms are covered too:
"alice at example dot com", "the password is, hunter2", "s k dash <rest of the key>".

A transcript comes in segments, often cut at a pause: "The password is" / "hunter2". ``mask_texts``
masks a list of texts together, so a cue and its value may be in different ones.

Known limits (Design Spec): a value that is itself spelled out or split into words ("h u n t e r 2",
"s k dash demo one two three") is not detected; a spoken password is only found after a cue such
as "the password is", not after a question ("What's the password?" / "hunter2") or a filler ("the
password is" / "uh" / "hunter2"); "<word> at <domain>" is read as an e-mail address unless the word
is in ``_NOT_A_MAILBOX``.
"""

import re
from bisect import bisect_left, bisect_right
from typing import NamedTuple

from pydantic import BaseModel

KINDS = ("email", "api_key", "token", "password")
PLACEHOLDERS = {
    "email": "[e-mail masked]",
    "api_key": "[API key masked]",
    "token": "[token masked]",
    "password": "[password masked]",
}

# Priorities: lower wins when two detections overlap.
_P_FORMAT, _P_CUE, _P_GENERIC = 0, 1, 2


class MaskResult(BaseModel):
    text: str
    counts: dict[str, int]  # always exactly: "email", "api_key", "token", "password"


class _Span(NamedTuple):
    start: int
    end: int
    kind: str
    priority: int


# --- 1. Known formats -------------------------------------------------------------------------

_L = r"(?<![A-Za-z0-9_-])"  # left edge: not inside a longer word/token
_R = r"(?![A-Za-z0-9_-])"  # right edge

_SPOKEN_DASH = r"[\s.]+(?:dash|hyphen|minus|underscore)\s+"
_SPOKEN_REST = r"(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{12,}"

_FORMATS: list[tuple[str, re.Pattern[str]]] = [
    (
        "email",
        re.compile(
            r"(?<![\w.%+-])[\w.%+-]+@[\w-]+(?:\.[\w-]+)*"  # \w: Turkish letters too
            r"\.[A-Za-z]{2,}(?![A-Za-z0-9-])"
        ),
    ),
    # OpenAI-style (sk-, sk-proj-...): at least one digit so "sk-learn"-like words stay.
    ("api_key", re.compile(_L + r"sk-(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{16,}" + _R)),
    ("api_key", re.compile(_L + r"(?:sk|rk|pk)_(?:test|live)_[A-Za-z0-9]{10,}" + _R)),  # Stripe
    ("api_key", re.compile(_L + r"gsk_[A-Za-z0-9]{20,}" + _R)),  # Groq
    ("api_key", re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])")),  # AWS
    ("api_key", re.compile(_L + r"AIza[0-9A-Za-z_-]{30,}" + _R)),  # Google
    ("api_key", re.compile(_L + r"hf_[A-Za-z0-9]{20,}" + _R)),  # Hugging Face
    ("token", re.compile(_L + r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}" + _R)),
    ("token", re.compile(_L + r"gh[pousr]_[A-Za-z0-9]{20,}" + _R)),  # GitHub
    ("token", re.compile(_L + r"github_pat_[A-Za-z0-9_]{20,}" + _R)),
    ("token", re.compile(_L + r"xox[abeprs]-[A-Za-z0-9-]{10,}" + _R)),  # Slack
    ("token", re.compile(_L + r"whsec_[A-Za-z0-9+/=]{20,}" + _R)),  # webhook signing secrets
    # The prefix spelled out by speech-to-text: "s k dash <rest>", "g h p underscore <rest>".
    (
        "api_key",
        re.compile(
            _L + r"(?:(?:g[\s.]*)?s[\s.]*k|h[\s.]*f)" + _SPOKEN_DASH + _SPOKEN_REST + _R,
            re.IGNORECASE,
        ),
    ),
    (
        "token",
        re.compile(
            _L + r"g[\s.]*h[\s.]*[pousr]" + _SPOKEN_DASH + _SPOKEN_REST + _R, re.IGNORECASE
        ),
    ),
]

# E-mail addresses as they are spoken: "team lead at example dot com", "alice at example.com".
# The top-level domain must be a known one, so "at 10.30" and "at models.py" are not addresses.
# Country codes that are also common file extensions (py, sh, rs, md, pl) are left out on purpose.
_TLD = (
    r"(?:com|org|net|edu|gov|mil|int|info|biz|io|dev|app|ai|co|me|tech|cloud|online|site|xyz|eu|"
    r"tr|az|uk|us|ca|au|nz|de|at|ch|fr|it|es|pt|nl|be|lu|ie|dk|se|no|fi|is|ee|lv|lt|cz|sk|hu|ro|"
    r"bg|gr|cy|ua|ru|ge|kz|uz|il|ae|sa|qa|eg|za|in|cn|jp|kr|sg|hk|br|ar|mx|cl)"
)
_DOT = r"(?:\.|\s+dot\s+)"
# Repetition is bounded: an unbounded one takes quadratic time on "a dot a dot a dot ...".
_MAILBOX = r"[\w.%+-]+(?:\s+(?:dot|dash|hyphen|minus|underscore|plus)\s+[\w.%+-]+){0,6}"
# A mailbox of several words ("team lead") has no visible start. Only after one of these words is
# it known where it starts; elsewhere just the last word before "at" is taken.
_BEFORE_MAILBOX = r"\b(?:to|is|cc|e-?mail|mail|address|contact|from|with)\b[:,]?\s+"
_NOT_IN_MAILBOX = (
    r"(?!(?:the|an?|and|or|my|our|your|his|her|their|it|me|us|you|him|them|for|of|in|on|at|by|"
    r"to|not|now|also|please|is|was|cc|e-?mail|mail|address|contact|from|with)\b)"
)
_SPOKEN_EMAIL = re.compile(
    r"(?<![\w.%+-])"
    r"(?:" + _BEFORE_MAILBOX + r"(?P<words>(?:" + _NOT_IN_MAILBOX + r"[\w-]+\s+){1,2}))?"
    r"(?P<last>" + _MAILBOX + r")"
    r"(?:\s+at\s+|\s*@\s*)"
    r"(?!www\b)[\w-]+(?:" + _DOT + r"[\w-]+)*" + _DOT + _TLD + r"(?![\w-])",
    re.IGNORECASE,
)
# "<word> at example.com" is about a web site, not a mailbox. Any other word is masked: a missed
# address leaks, an extra mask only costs readability.
_NOT_A_MAILBOX = {
    "look", "looks", "looking", "looked", "find", "found", "see", "seen", "check", "visit", "it",
    "is", "are", "was", "were", "be", "up", "me", "us", "you", "them", "him", "here", "there",
    "live", "hosted", "running", "available", "deployed", "located", "published", "page", "site",
    "website", "dashboard", "documentation", "work", "works", "working", "worked", "meet",
    "start", "starts", "server", "api", "app", "service", "endpoint", "instance", "and", "or",
    "but", "so", "then", "now", "also", "again", "this", "that", "not",
}

# --- 2. Spoken cues: "<cue> [for the x] is|was|:|= <value>" --------------------------------------

_QUALIFIER = r"(?:\s+(?:for|of|on|to)(?:\s+[\w.-]+){1,4}?)?"  # "password for the staging db"
# Strong link: "is", "was", ":" or "=" - and "is"/"was" may be followed by light punctuation
# ("is: x", "was = x", "is, x", "is... x"), which speech-to-text and chat often produce.
# Weak link: only a comma, semicolon or dash ("password, x"). What follows is often an ordinary
# word ("the password, Furkan?"), so the value has to look more like a secret.
_LINK = (
    r"(?:(?:\s*,)?\s*(?:(?:\bis\b|\bwas\b)\s*(?:[,;:=…\-–—]|\.{2,})?|[:=])"
    r"|(?P<weak>\s*[,;–—]|\s+-(?=\s)))\s*[\"']?"
)
_VALUE = r"(?P<value>[^\s\"'\[\]]+)"  # never starts at "[": placeholders stay untouched

_CUES: list[tuple[str, re.Pattern[str]]] = [
    (
        "api_key",
        re.compile(
            r"\b(?:api|secret|access|private|client)[ _-]?key\b" + _QUALIFIER + _LINK + _VALUE,
            re.IGNORECASE,
        ),
    ),
    (
        "token",
        re.compile(
            r"\b(?:(?:access|refresh|auth|session|api|webhook)[ _-]?)?(?:token|secret)\b"
            + _QUALIFIER + _LINK + _VALUE,
            re.IGNORECASE,
        ),
    ),
    ("token", re.compile(r"\bBearer\s+" + _VALUE, re.IGNORECASE)),
    (
        "password",
        re.compile(
            r"\b(?:password|passcode|passphrase|passwd|pwd|pin)\b" + _QUALIFIER + _LINK + _VALUE,
            re.IGNORECASE,
        ),
    ),
]

_TRAILING_PUNCTUATION = re.compile(r"[.,;:?)]+$")  # sentence end, not part of the value

# --- 3. Generic long random strings (no known prefix) -----------------------------------------

_GENERIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (  # >= 32 hex characters with letters and digits (keys, hashes used as secrets)
        "token",
        re.compile(
            r"(?<![A-Za-z0-9])(?=[0-9a-fA-F]*[a-fA-F])(?=[0-9a-fA-F]*\d)[0-9a-fA-F]{32,}"
            r"(?![A-Za-z0-9])"
        ),
    ),
    (  # >= 32 base64 characters mixing upper case, lower case and digits
        "token",
        re.compile(
            r"(?<![A-Za-z0-9+/_])(?=[A-Za-z0-9+/_]*\d)(?=[A-Za-z0-9+/_]*[a-z])"
            r"(?=[A-Za-z0-9+/_]*[A-Z])[A-Za-z0-9+/_]{32,}={0,2}(?![A-Za-z0-9+/_=])"
        ),
    ),
]


def _looks_like_secret(value: str) -> bool:
    """A key or token said after a cue: random-looking, not an ordinary word ("stored")."""
    has_digit = any(c.isdigit() for c in value)
    has_alpha = any(c.isalpha() for c in value)
    return (len(value) >= 8 and has_digit and has_alpha) or len(value) >= 24


def _looks_like_password(value: str) -> bool:
    """Decide whether the word after "the password is" is a password.

    ``value`` is one whitespace-free word with sentence punctuation already removed, e.g.
    "hunter22", "Kedi2024!", "correcthorsebatterystaple" - or "the", "wrong", "changed".

    Rule (Abdul): a password has a digit, a symbol or MixedCase, or is a passphrase of at least
    12 characters. Short ordinary words ("wrong", "pending") stay readable; no word list to
    maintain.

    Recall comes first on purpose: a missed password leaks, an extra mask only costs readability.
    So long or hyphenated words that merely describe a password are masked too ("the password is
    automatically rotated", "... is case-sensitive"). Seeded set: recall 100 %, precision 85.7 %;
    a refinement skipping describing endings (-ly, -able, -ed, ...) was measured and not taken.
    """
    has_digit = any(c.isdigit() for c in value)
    has_symbol = not value.isalnum()
    mixed_case = value != value.lower() and value != value.upper()
    return has_digit or has_symbol or mixed_case or len(value) >= 12


_ORDINARY_WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")  # "Furkan", "e-mail", "don’t"


def _looks_like_password_strict(value: str) -> bool:
    """``_looks_like_password`` with more conditions, for places where an ordinary word is likely:

    - after the weak cue "password, <value>": often a name ("What was the password, Furkan?") or
      the next entry of a list ("login, password, 2 buttons");
    - at the start of a transcript segment ("The password is" / "Okay, let's move on").

    So a capital first letter or a hyphen is not enough, and a value has at least 4 characters.
    Passphrases and inner capitals ("blueOcean") still count.
    """
    word = value.rstrip("!")
    if len(word) < 4:
        return False
    if _ORDINARY_WORD.fullmatch(word):
        parts = re.split(r"[-'’]", word)
        return any(len(p) >= 12 or (p[1:] != p[1:].lower() and p != p.upper()) for p in parts)
    return _looks_like_password(value)


_VALUE_CHECKS = {"api_key": _looks_like_secret, "token": _looks_like_secret,
                 "password": _looks_like_password}


def _find_spans(text: str) -> list[_Span]:
    spans: list[_Span] = []
    for kind, pattern in _FORMATS:
        spans += [_Span(m.start(), m.end(), kind, _P_FORMAT) for m in pattern.finditer(text)]
    for kind, pattern in _GENERIC_PATTERNS:
        spans += [_Span(m.start(), m.end(), kind, _P_GENERIC) for m in pattern.finditer(text)]
    for m in _SPOKEN_EMAIL.finditer(text):
        if m.group("last").lower() not in _NOT_A_MAILBOX:
            start = m.start("words") if m.group("words") else m.start("last")
            spans.append(_Span(start, m.end(), "email", _P_CUE))
    for kind, pattern in _CUES:
        for m in pattern.finditer(text):
            value = _TRAILING_PUNCTUATION.sub("", m.group("value"))
            if not any(c.isalnum() for c in value):
                continue  # punctuation only, e.g. the dash in "password is - [password masked]"
            check = _VALUE_CHECKS[kind]
            if kind == "password" and m.groupdict().get("weak"):
                check = _looks_like_password_strict
            if check(value):
                start = m.start("value")
                spans.append(_Span(start, start + len(value), kind, _P_CUE))
    return spans


def _resolve_overlaps(spans: list[_Span]) -> list[_Span]:
    # Kept in text order, so a new span only has to be checked against its two neighbours.
    kept: list[_Span] = []
    for span in sorted(spans, key=lambda s: (s.priority, s.start, s.start - s.end)):
        i = bisect_left(kept, span.start, key=lambda k: k.start)
        fits_before = i == 0 or kept[i - 1].end <= span.start
        fits_after = i == len(kept) or span.end <= kept[i].start
        if fits_before and fits_after:
            kept.insert(i, span)
    return kept


def mask_text(text: str) -> MaskResult:
    counts = dict.fromkeys(KINDS, 0)
    parts: list[str] = []
    cursor = 0
    for span in _resolve_overlaps(_find_spans(text)):
        parts += [text[cursor : span.start], PLACEHOLDERS[span.kind]]
        counts[span.kind] += 1
        cursor = span.end
    parts.append(text[cursor:])
    return MaskResult(text="".join(parts), counts=counts)


# "The password is." / "hunter2": speech-to-text may write a full stop only because the segment ends.
_STOP_AFTER_LINK = re.compile(r"(?:(?<=\bis)|(?<=\bwas))\.(?=\s*$)", re.IGNORECASE)


def _starts_its_text(text: str, position: int) -> bool:
    return not any(c.isalnum() for c in text[:position])


def mask_texts(texts: list[str]) -> tuple[list[str], dict[str, int]]:
    """``mask_text`` for consecutive texts (transcript segments) that may share a secret.

    Returns the masked texts, one for each input text and in the same order, and the counts.
    Every text is searched alone, as ``mask_text`` does, and then all of them joined, for secrets
    that only show together. A secret that covers two texts leaves a placeholder in both and is
    counted once. The joined text is only searched, never returned.
    """
    starts: list[int] = []  # where each text begins in the joined text
    spans: list[_Span] = []
    length = 0
    for text in texts:
        starts.append(length)
        spans += [s._replace(start=s.start + length, end=s.end + length) for s in _find_spans(text)]
        length += len(text) + 1  # the space between two texts

    found_alone = {(s.start, s.end) for s in spans}
    # Same length as the texts themselves, so that the positions stay valid.
    joined = " ".join(_STOP_AFTER_LINK.sub(" ", text) for text in texts)
    for span in _find_spans(joined):
        if (span.start, span.end) in found_alone:
            continue
        if span.kind == "password":
            index = bisect_right(starts, span.start) - 1
            # A segment often starts with a capital letter, which alone does not make a password:
            # "The password is" / "Okay, let's move on".
            if _starts_its_text(texts[index], span.start - starts[index]) and (
                not _looks_like_password_strict(joined[span.start : span.end])
            ):
                continue
        spans.append(span)

    spans = _resolve_overlaps(spans)
    counts = dict.fromkeys(KINDS, 0)
    parts: list[list[str]] = [[] for _ in texts]
    cursors = [0] * len(texts)
    for span in spans:
        counts[span.kind] += 1
        index = bisect_right(starts, span.start) - 1
        while index < len(texts) and starts[index] < span.end:
            start = max(span.start - starts[index], 0)
            end = min(span.end - starts[index], len(texts[index]))
            if start < end:
                parts[index] += [texts[index][cursors[index] : start], PLACEHOLDERS[span.kind]]
                cursors[index] = end
            index += 1
    masked = [
        "".join(done) + text[cursor:]
        for done, text, cursor in zip(parts, texts, cursors, strict=True)
    ]
    return masked, counts
