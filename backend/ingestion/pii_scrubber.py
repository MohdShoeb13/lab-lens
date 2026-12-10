"""Deterministic pre-LLM PII scrubber.

Strips direct patient identifiers (name, phone, email, DOB, physician name, accession/patient IDs)
*before* any text leaves the local machine to an external LLM API.
"""

from __future__ import annotations

import re

from backend.schemas import RedactionSummary


_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "patient_name",
        re.compile(r"(?i)(Patient\s*Name\s*:\s*)([^\|\n\r]+)"),
        r"\1[REDACTED_NAME]",
    ),
    (
        "referred_by",
        re.compile(r"(?i)(Referred\s*By\s*:\s*)([^\|\n\r]+)"),
        r"\1[REDACTED_DOCTOR]",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "phone",
        re.compile(r"(?<!\d)(?:\+?\d{1,3}[-\s]?)?\d{5}[-\s]?\d{5}(?!\d)"),
        "[REDACTED_PHONE]",
    ),
    (
        "dob",
        re.compile(r"(?i)(DOB\s*:\s*)(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})"),
        r"\1[REDACTED_DOB]",
    ),
    (
        "accession_id",
        re.compile(r"(?i)(Accession\s*(?:ID|No\.?)?\s*:\s*)([A-Za-z0-9-]+)"),
        r"\1[REDACTED_ACCESSION]",
    ),
]


def scrub_pii(text: str) -> tuple[str, RedactionSummary]:
    redacted = text
    counts: dict[str, int] = {}
    total = 0

    for field_name, pattern, replacement in _PATTERNS:
        redacted, n = pattern.subn(replacement, redacted)
        if n > 0:
            counts[field_name] = n
            total += n

    return redacted, RedactionSummary(total_redactions=total, fields_redacted=counts)
