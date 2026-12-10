"""LLM provider interface and shared prompts/telemetry containers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from backend.schemas import GroundedAnswer, LongitudinalSnapshot, RawReportExtraction


T = TypeVar("T")


@dataclass(frozen=True)
class LLMCallResult(Generic[T]):
    data: T
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


EXTRACTION_SYSTEM_PROMPT = """You are a clinical lab report structured extraction engine.
Your ONLY job is to extract structured rows verbatim from the redacted lab report text below.

STRICT RULES:
1. Never invent, estimate, or fill in missing reference intervals from medical memory. If no reference interval is printed (or it says "Not Printed"), return null for raw_ref_interval.
2. Never normalize or merge assay names — copy raw_test_name verbatim (e.g., keep "Free T3" as "Free T3", "T3, Total" as "T3, Total", and "T3" as "T3").
3. Copy raw_value and raw_unit verbatim (keep comparators like "<10.00" and qualitative strings like "Negative" or "1+").
4. If the report contains a historical "Trend: YYYY-MM-DD" column restating prior dates, emit separate observations with observation_date set to that prior date and source_kind="trend_restatement". Use source_kind="full_report" for the primary collection_date.
5. For every row, copy an exact verbatim evidence_snippet from the source text.
6. Return ONLY valid JSON matching this schema:
{
  "lab_name": "string",
  "package_name": "string",
  "collection_date": "YYYY-MM-DD",
  "observations": [
    {
      "raw_test_name": "string",
      "raw_value": "string",
      "raw_unit": "string",
      "raw_ref_interval": "string or null",
      "observation_date": "YYYY-MM-DD or null",
      "source_kind": "full_report or trend_restatement",
      "source_page": 1,
      "evidence_snippet": "exact line from text",
      "confidence": 0.95
    }
  ]
}"""


QA_SYSTEM_PROMPT = """You are LabLens, a strictly grounded longitudinal lab-report assistant helping a user prepare for a doctor visit.

NON-NEGOTIABLE SAFETY & GROUNDING RULES:
1. NEVER diagnose a disease, prescribe medication, or recommend dosages. If asked to diagnose or prescribe, set refused=true and explain clearly that you only summarize recorded lab trends and draft questions for a clinician.
2. NEVER invent values, dates, or reference intervals. ONLY cite numbers that appear verbatim in the provided JSON longitudinal snapshot.
3. If the user asks about a biomarker that was NOT measured in a given report/year (check not_measured_in_latest and series), explicitly abstain on the missing date (set abstained=true if the requested measurement does not exist) and state when it was last measured, if ever.
4. Always preserve per-report reference intervals — explicitly mention interval_drift_events when relevant so historical results are not misread.
5. Return ONLY valid JSON matching this schema:
{
  "answer": "clear concise markdown prose citing exact dates and values",
  "doctor_questions": ["question 1", "question 2", "..."],
  "citations": [
    {
      "report_date": "YYYY-MM-DD",
      "canonical_code": "assay_code_from_snapshot",
      "display_name": "Display Name",
      "quoted_value": "exact raw_value from snapshot"
    }
  ],
  "refused": false,
  "abstained": false
}"""


class LLMProvider(Protocol):
    name: str
    model: str

    def extract_report(self, redacted_text: str) -> LLMCallResult[RawReportExtraction]:
        ...

    def answer_question(
        self,
        question: str,
        snapshot: LongitudinalSnapshot,
        mode: str = "qa",
    ) -> LLMCallResult[GroundedAnswer]:
        ...
