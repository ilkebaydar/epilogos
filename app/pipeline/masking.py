"""PII and secret masking (WBS-7.1, FR-20, FR-21, NFR-03). Pure: no DB, no network, no logging.

``mask_text`` replaces e-mail addresses, API keys, tokens and passwords with fixed placeholders.
Masking is irreversible: the original value is never returned, stored or logged.

How it works: every detector runs on the *original* text and proposes spans. Overlaps are
resolved by priority (a known format beats a spoken cue, which beats the generic
long-random-string rule), then all spans are replaced in one pass. So each secret is counted
once, and a placeholder is never matched again: ``mask_text`` is idempotent, which FR-21 needs
(LLM output and user edits are masked again although they may already contain placeholders).

Known limits (Design Spec): values that speech-to-text splits or spells out ("alice at example dot
com", "s k dash ...") are not detected; a spoken password is only found after a cue such as
"the password is".
"""

import re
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

_FORMATS: list[tuple[str, re.Pattern[str]]] = [
    (
        "email",
        re.compile(
            r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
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
]

# --- 2. Spoken cues: "<cue> [for the x] is|was|:|= <value>" --------------------------------------

_QUALIFIER = r"(?:\s+(?:for|of|on|to)(?:\s+[\w.-]+){1,4}?)?"  # "password for the staging db"
# "is", "was", ":" or "=" - and "is"/"was" may be followed by ":", "=" or a dash ("is: x",
# "was = x", "is - x"), which speech-to-text and chat often produce.
_LINK = r"\s*(?:(?:\bis\b|\bwas\b)\s*[:=\-–—]?|[:=])\s*[\"']?"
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


_VALUE_CHECKS = {"api_key": _looks_like_secret, "token": _looks_like_secret,
                 "password": _looks_like_password}


def _find_spans(text: str) -> list[_Span]:
    spans: list[_Span] = []
    for kind, pattern in _FORMATS:
        spans += [_Span(m.start(), m.end(), kind, _P_FORMAT) for m in pattern.finditer(text)]
    for kind, pattern in _GENERIC_PATTERNS:
        spans += [_Span(m.start(), m.end(), kind, _P_GENERIC) for m in pattern.finditer(text)]
    for kind, pattern in _CUES:
        for m in pattern.finditer(text):
            value = _TRAILING_PUNCTUATION.sub("", m.group("value"))
            if value and _VALUE_CHECKS[kind](value):
                start = m.start("value")
                spans.append(_Span(start, start + len(value), kind, _P_CUE))
    return spans


def _resolve_overlaps(spans: list[_Span]) -> list[_Span]:
    kept: list[_Span] = []
    for span in sorted(spans, key=lambda s: (s.priority, s.start, s.start - s.end)):
        if all(span.end <= k.start or span.start >= k.end for k in kept):
            kept.append(span)
    return sorted(kept, key=lambda s: s.start)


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
