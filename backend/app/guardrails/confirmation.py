from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

ConfirmationClassification = Literal["explicit_confirm", "decline", "ambiguous_or_vague"]

# Vague statements MUST NEVER be treated as permission to place an order.
_VAGUE_PATTERNS = re.compile(
    r"^\s*(looks?\s+good|sounds?\s+good|ok(ay)?|sure|fine|nice|great|cool|alright|maybe|whatever|hmm+|yep|uh\s*huh)\s*[.!]*\s*$",
    re.IGNORECASE,
)

_DECLINE_PATTERNS = re.compile(
    r"\b(no|cancel|stop|never\s*mind|don'?t\s+(order|place)|do\s+not\s+(order|place)|wait|hold\s+on)\b",
    re.IGNORECASE,
)

_EXPLICIT_CONFIRM_PATTERNS = re.compile(
    r"^\s*(?:yes[,\s]+)?(?:please\s+)?(?:confirm(?:\s+(?:and\s+)?place)?(?:\s+(?:(?:the|my)\s+)?order)?|place\s+(?:(?:the|my)\s+)?order(?:\s+now)?|i\s+confirm(?:\s+(?:(?:the|my)\s+)?order)?)\s*[.!]*\s*$",
    re.IGNORECASE,
)

_AMBIGUOUS_REQUEST_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"^\s*(something\s+nice|anything|surprise\s+me|order\s+food|get\s+me\s+food|hungry)\s*[.?!]*\s*$", re.I),
        "Could you share what cuisine, dish, spice level, or budget you prefer?",
    ),
    (
        re.compile(r"^\s*(make\s+it\s+\w+|same\s+as\s+(?:last\s+time|before|usual)|add\s+that|order\s+it)\s*[.?!]*\s*$", re.I),
        "Which specific restaurant and dish ID would you like to order or update?",
    ),
    (
        re.compile(r"^\s*whatever\s+they\s+recommend\s*[.?!]*\s*$", re.I),
        "Please confirm which specific dish you would like from the menu before adding it to your cart.",
    ),
)


@dataclass(frozen=True)
class AmbiguityCheckResult:
    is_ambiguous: bool
    clarifying_question: str | None = None


def requires_threshold_reconfirmation(total_paise: int, threshold_paise: int) -> bool:
    """Orders strictly above threshold (₹2,000.00 = 200000 paise) require explicit reconfirmation."""
    return total_paise > threshold_paise


def classify_confirmation_intent(user_text: str | None) -> ConfirmationClassification:
    """Classify whether user text grants explicit affirmative order-placement permission."""
    if not user_text or not user_text.strip():
        return "ambiguous_or_vague"

    cleaned = user_text.strip()

    if _DECLINE_PATTERNS.search(cleaned):
        return "decline"

    if _VAGUE_PATTERNS.match(cleaned):
        return "ambiguous_or_vague"

    if _EXPLICIT_CONFIRM_PATTERNS.match(cleaned):
        return "explicit_confirm"

    return "ambiguous_or_vague"


def detect_ambiguous_request(user_text: str | None) -> AmbiguityCheckResult:
    """Detect underspecified requests requiring a clarifying question before acting."""
    if not user_text or not user_text.strip():
        return AmbiguityCheckResult(
            is_ambiguous=True,
            clarifying_question="What dish, cuisine, or restaurant are you looking for?",
        )

    cleaned = user_text.strip()
    for pattern, question in _AMBIGUOUS_REQUEST_PATTERNS:
        if pattern.match(cleaned):
            return AmbiguityCheckResult(is_ambiguous=True, clarifying_question=question)

    return AmbiguityCheckResult(is_ambiguous=False)
