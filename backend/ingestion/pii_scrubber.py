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
        re.compile(
            r"(?i)((?:Patient\s*Name|Pt\.?\s*Name|(?<!Test\s)(?<!Lab\s)(?<!Package\s)\bName)\s*:\s*)([^\|\n\r]+)"
        ),
        r"\1[REDACTED_NAME]",
    ),
    (
        "referred_by",
        re.compile(r"(?i)((?:Referred\s*By|Ref\.?\s*By|Physician|Doctor|Consultant)\s*:\s*)([^\|\n\r]+)"),
        r"\1[REDACTED_DOCTOR]",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "dob",
        re.compile(
            r"(?i)((?:Date\s*of\s*Birth|D\.?O\.?B\.?)\s*:\s*)"
            r"(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})"
        ),
        r"\1[REDACTED_DOB]",
    ),
    (
        "identifier",
        re.compile(
            r"(?i)((?:Accession\s*(?:ID|No\.?)?|UHID|MRN|Patient\s*ID|Lab\s*No\.?|Sample\s*ID|Order\s*ID|Reg\.?\s*No\.?)\s*:\s*)"
            r"([A-Za-z0-9/_-]+)"
        ),
        r"\1[REDACTED_ID]",
    ),
    (
        "address",
        re.compile(r"(?i)((?:Address|Addr\.?)\s*:\s*)([^\|\n\r]+)"),
        r"\1[REDACTED_ADDRESS]",
    ),
    (
        "demographics",
        re.compile(r"(?i)((?:Age\s*/\s*(?:Sex|Gender)|Gender|Sex)\s*:\s*)([^\|\n\r]+)"),
        r"\1[REDACTED_DEMOGRAPHICS]",
    ),
    (
        "phone",
        re.compile(
            r"(?i)(?:(?:\b(?:Mob(?:ile)?|Phone|Tel(?:ephone)?|Contact)\s*\.?\s*:\s*)?"
            r"(?:(?<!\d)\+\d{1,3}[\s.-]?(?:\(\d{2,4}\)[\s.-]?)?\d{2,5}[\s.-]?\d{3,5}(?:[\s.-]?\d{2,4})?(?!\d)"
            r"|(?<!\d)\(\d{3}\)[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)"
            r"|(?<!\d)\d{5}[-\s]\d{5}(?!\d)"
            r"|(?<!\d)\d{3}[-\s]\d{3}[-\s]\d{4}(?!\d)))"
        ),
        "[REDACTED_PHONE]",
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
