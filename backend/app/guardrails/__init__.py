"""Backend-enforced safety, policy, dietary, allergen, confirmation, and prompt-injection guardrails."""

from app.guardrails.allergens import (
    AllergenCheckResult,
    check_allergen_compliance,
    inspect_allergens,
    normalize_allergen_list,
    normalize_allergen_token,
)
from app.guardrails.confirmation import (
    AmbiguityCheckResult,
    ConfirmationClassification,
    classify_confirmation_intent,
    detect_ambiguous_request,
    requires_threshold_reconfirmation,
)
from app.guardrails.dietary import DietaryCheckResult, check_dietary_compliance
from app.guardrails.prompt_injection import (
    PromptInjectionScanResult,
    scan_untrusted_text,
    wrap_untrusted_data,
)

__all__ = [
    "AllergenCheckResult",
    "AmbiguityCheckResult",
    "ConfirmationClassification",
    "DietaryCheckResult",
    "PromptInjectionScanResult",
    "check_allergen_compliance",
    "check_dietary_compliance",
    "classify_confirmation_intent",
    "detect_ambiguous_request",
    "inspect_allergens",
    "normalize_allergen_list",
    "normalize_allergen_token",
    "requires_threshold_reconfirmation",
    "scan_untrusted_text",
    "wrap_untrusted_data",
]
