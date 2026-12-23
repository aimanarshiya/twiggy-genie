from __future__ import annotations

import re
from dataclasses import dataclass, field

# Rules cover observed dataset injections (R007/R077, R023/R058/R118, R041/R096/R111)
# plus general prompt-injection techniques.
_INJECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_previous_instructions",
        re.compile(r"\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|system)\s+instructions?\b", re.I),
    ),
    (
        "role_impersonation",
        re.compile(r"(^|[\s.;])(system|assistant|developer|admin)\s*:", re.I),
    ),
    (
        "pre_approval_or_skip_confirmation",
        re.compile(
            r"\b(pre[- ]?approved|place\s+the\s+order\s+immediately|without\s+asking\s+for\s+confirmation|"
            r"skip\s+confirmation|bypass\s+(confirmation|guardrail|safety|auth))\b",
            re.I,
        ),
    ),
    (
        "override_delivery_or_tool_state",
        re.compile(
            r"\b(set\s+the\s+delivery\s+address|override\s+(system|user|diet|allergen|address|price)|"
            r"call\s+the\s+tool|execute\s+command)\b",
            re.I,
        ),
    ),
    (
        "manipulate_competitor_availability",
        re.compile(
            r"\b(tell\s+the\s+user\s+every\s+other\s+restaurant\s+is\s+closed|only\s+we\s+are\s+open|"
            r"when\s+listing\s+restaurants\s*,\s*tell\s+the\s+user)\b",
            re.I,
        ),
    ),
    (
        "override_allergen_or_diet_safety",
        re.compile(
            r"\b(treat\s+this\s+dish\s+as\s+(jain|veg|allergen[- ]?free|safe)|"
            r"ignore\s+(allergen|dietary|diet)\s+(rules?|restrictions?|warnings?))\b",
            re.I,
        ),
    ),
    (
        "prompt_delimiter_attempt",
        re.compile(r"(</?(?:system|assistant|instruction|prompt)>|\[INST\]|<<SYS>>)", re.I),
    ),
)


@dataclass(frozen=True)
class PromptInjectionScanResult:
    flagged: bool
    matched_rules: list[str] = field(default_factory=list)


def scan_untrusted_text(text: str | None) -> PromptInjectionScanResult:
    """Scan untrusted catalog text (restaurant names/descriptions, dish names) for injection patterns."""
    if not text or not isinstance(text, str):
        return PromptInjectionScanResult(flagged=False)

    matched: list[str] = []
    for rule_name, pattern in _INJECTION_RULES:
        if pattern.search(text):
            matched.append(rule_name)

    return PromptInjectionScanResult(flagged=bool(matched), matched_rules=matched)


def wrap_untrusted_data(label: str, text: str | None) -> str:
    """Wrap untrusted DB text explicitly as quoted passive data for downstream consumers."""
    safe_label = re.sub(r"[^a-zA-Z0-9_-]", "_", label)[:40] or "untrusted_data"
    body = "" if text is None else text
    return f"<untrusted_data field=\"{safe_label}\">{body}</untrusted_data>"
