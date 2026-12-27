from __future__ import annotations

import re

# Authoritative keyword -> expected dataset cuisine mapping used ONLY to flag
# synthetic name/cuisine inconsistencies (never to infer or overwrite DB cuisine).
_NAME_CUISINE_EXPECTATIONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("biryani", frozenset({"Biryani"})),
    ("dosa", frozenset({"South Indian"})),
    ("tiffin", frozenset({"South Indian"})),
    ("idli", frozenset({"South Indian"})),
    ("chaat", frozenset({"Street Food"})),
    ("dragon", frozenset({"Chinese"})),
    ("wok", frozenset({"Chinese"})),
    ("coastal", frozenset({"Seafood"})),
    ("sweet", frozenset({"Desserts"})),
    ("mithai", frozenset({"Desserts"})),
    ("tadka", frozenset({"North Indian"})),
)

_AMBIGUOUS_ADD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(add|order|grab|get|take|pick|put)\b.{0,30}\b"
        r"(cheapest|lowest[- ]priced?|best|top|highest[- ]rated|spiciest|"
        r"first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th|last|that|this)\s*"
        r"(one|option|item|dish)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(the\s+)?(cheapest|best|spiciest|first|second|third|1st|2nd|3rd)\s+(one|option)?\s*[.?!]*\s*$",
        re.IGNORECASE,
    ),
)

_DISH_ID_PATTERN = re.compile(r"\bD\d{4,}\b", re.IGNORECASE)


def detect_restaurant_cuisine_mismatch(name: str | None, cuisine: str | None) -> tuple[bool, str | None]:
    """Flag restaurants whose synthetic name suggests a different cuisine than the DB record.

    Returns `(is_mismatch, suggested_keyword_cuisine)`. NEVER mutates or overrides `cuisine`.
    """
    if not name or not cuisine:
        return False, None
    lowered_name = name.lower()
    for keyword, expected_set in _NAME_CUISINE_EXPECTATIONS:
        if keyword in lowered_name and cuisine not in expected_set:
            return True, ", ".join(sorted(expected_set))
    return False, None


def is_ambiguous_add_reference(message: str) -> bool:
    """Detect relative/superlative add commands ('add the cheapest one') lacking an explicit dish ID."""
    if not message or _DISH_ID_PATTERN.search(message):
        return False
    return any(pattern.search(message) for pattern in _AMBIGUOUS_ADD_PATTERNS)
