"""Deterministic resume anonymizer executed strictly BEFORE any LLM resume-to-role matching."""

from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}\b")
URL_HANDLE_RE = re.compile(
    r"(?:https?://\S+|(?:www\.)?(?:linkedin|github|twitter|x)\.com/\S+|@[A-Za-z0-9_]{2,})",
    re.IGNORECASE,
)
ADDRESS_RE = re.compile(
    r"\b\d{1,5}\s+[A-Z][a-zA-Z0-9.\s]{2,35}\s+(?:St|Street|Ave|Avenue|Blvd|Boulevard|Rd|Road|Dr|Drive|Ln|Lane|Way|Ct|Court)\b\.?(?:,\s*[A-Za-z\s]+(?:,\s*[A-Z]{2})?(?:\s+\d{5})?)?",
    re.IGNORECASE,
)
AGE_DOB_RE = re.compile(
    r"(?:\b(?:DOB|Date of Birth|Born|Age)\s*[:\-]?\s*[^\n,;]+|\b(?:19[4-9]\d|20[0-2]\d)\b)",
    re.IGNORECASE,
)
PRONOUN_TITLE_RE = re.compile(
    r"\b(?:Mr\.?|Mrs\.?|Ms\.?|Miss|Sir|Madam|he/him|she/her|they/them|he|him|his|himself|she|her|hers|herself|male|female)\b",
    re.IGNORECASE,
)


def anonymize_resume(
    raw_text: str,
    *,
    first_name: str | None = None,
    last_name: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Strip candidate PII, age/year proxies, and gendered markers before LLM evaluation."""
    text = raw_text or ""
    counts: dict[str, int] = {
        "names": 0,
        "emails": 0,
        "phones": 0,
        "urls_handles": 0,
        "addresses": 0,
        "years_ages": 0,
        "pronouns_titles": 0,
    }

    # 1. Redact emails, URLs/handles, phones, and addresses FIRST (so emails containing candidate names redact cleanly)
    text, counts["emails"] = EMAIL_RE.subn("[EMAIL_REDACTED]", text)
    text, counts["phones"] = PHONE_RE.subn("[PHONE_REDACTED]", text)
    text, counts["urls_handles"] = URL_HANDLE_RE.subn("[LINK_REDACTED]", text)
    text, counts["addresses"] = ADDRESS_RE.subn("[ADDRESS_REDACTED]", text)

    # 2. Strip candidate full name, first name, and last name
    name_parts = [p.strip() for p in (first_name, last_name) if p and len(p.strip()) >= 2]
    if first_name and last_name:
        full_re = re.compile(rf"\b{re.escape(first_name.strip())}\s+{re.escape(last_name.strip())}\b", re.IGNORECASE)
        text, n = full_re.subn("[CANDIDATE]", text)
        counts["names"] += n
    for part in name_parts:
        part_re = re.compile(rf"\b{re.escape(part)}\b", re.IGNORECASE)
        text, n = part_re.subn("[CANDIDATE]", text)
        counts["names"] += n

    # 3. Age / DOB / graduation & employment years (prevents age proxy inference)
    text, counts["years_ages"] = AGE_DOB_RE.subn("[DATE_REDACTED]", text)

    # 4. Gendered pronouns / honorifics
    text, counts["pronouns_titles"] = PRONOUN_TITLE_RE.subn("[NEUTRAL]", text)

    report = {
        "redactions": counts,
        "total_redactions": sum(counts.values()),
        "pii_stripped_before_llm": True,
        "protected_attributes_stripped": True,
    }
    return text.strip(), report
