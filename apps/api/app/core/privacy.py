"""Privacy guardrails: protected-attribute blocking and k-anonymity (min group size 5)."""

from __future__ import annotations

from typing import Any

from app.config import get_settings

PROTECTED_ATTRIBUTE_KEYS: frozenset[str] = frozenset(
    {
        "age",
        "age_band",
        "age_group",
        "birth_year",
        "date_of_birth",
        "dob",
        "gender",
        "sex",
        "pronouns",
        "race",
        "ethnicity",
        "religion",
        "creed",
        "national_origin",
        "nationality",
        "citizenship",
        "sexual_orientation",
        "marital_status",
        "pregnancy",
        "disability",
        "veteran_status",
        "genetic_info",
        "national_id",
        "ssn",
    }
)


class PrivacyViolationError(ValueError):
    """Raised when protected attributes or PII leak into an AI/scoring payload."""


def assert_no_protected_attributes(payload: Any, path: str = "root") -> None:
    """Recursively verify that no forbidden protected attribute keys appear in AI/scoring inputs."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            normalized = str(key).strip().lower()
            if normalized in PROTECTED_ATTRIBUTE_KEYS:
                raise PrivacyViolationError(
                    f"Protected attribute '{key}' at '{path}.{key}' is strictly prohibited in AI/scoring inputs."
                )
            assert_no_protected_attributes(value, f"{path}.{key}")
    elif isinstance(payload, (list, tuple, set)):
        for idx, item in enumerate(payload):
            assert_no_protected_attributes(item, f"{path}[{idx}]")


def is_group_privacy_eligible(count: int, min_size: int | None = None) -> bool:
    threshold = min_size if min_size is not None else get_settings().min_anonymity_group_size
    effective_min = max(threshold, 5)
    return count >= effective_min


def apply_complement_suppression(group_counts: dict[str, int], min_size: int = 5) -> set[str]:
    """Return group IDs that must be suppressed to preserve k-anonymity and prevent differencing."""
    effective_min = max(min_size, 5)
    suppressed = {gid for gid, cnt in group_counts.items() if cnt < effective_min}
    if len(suppressed) == 1:
        # Prevent subtracting visible siblings from the parent total to infer the single small group
        eligible = sorted(
            ((gid, cnt) for gid, cnt in group_counts.items() if gid not in suppressed),
            key=lambda pair: pair[1],
        )
        if eligible:
            suppressed.add(eligible[0][0])
    return suppressed
