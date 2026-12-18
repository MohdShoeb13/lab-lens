"""Pydantic v2 domain, extraction, staging, analytics, and Q&A schemas."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


SourceKind = Literal["full_report", "trend_restatement"]
FlagStatus = Literal["normal", "high", "low", "borderline", "abnormal", "unscored"]
RowDecision = Literal["approved", "needs_review", "rejected"]


# --- Raw LLM Extraction Contract ---

class RawExtractedObservation(BaseModel):
    raw_test_name: str = Field(..., min_length=1)
    raw_value: str = Field(..., min_length=1)
    raw_unit: str = ""
    raw_ref_interval: str | None = None
    observation_date: str | None = Field(
        default=None,
        description="ISO YYYY-MM-DD if this row is from a historical trends column; otherwise report collection_date.",
    )
    source_kind: SourceKind = "full_report"
    source_page: int = Field(default=1, ge=1)
    evidence_snippet: str = Field(..., description="Exact verbatim line or cell slice from the PDF text.")
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)


class RawReportExtraction(BaseModel):
    lab_name: str = Field(..., min_length=1)
    package_name: str = Field(default="Lab Panel")
    collection_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    observations: list[RawExtractedObservation] = Field(default_factory=list)


# --- Verified / Staged Import Models ---

class VerificationIssue(BaseModel):
    code: Literal[
        "AMBIGUOUS_ASSAY",
        "UNMAPPED_ASSAY",
        "UNKNOWN_UNIT",
        "EVIDENCE_NOT_FOUND",
        "LOW_CONFIDENCE",
        "UNPARSABLE_VALUE",
        "IMPLAUSIBLE_VALUE",
        "MISSING_REFERENCE_INTERVAL",
        "UNPARSED_REFERENCE_INTERVAL",
    ]
    severity: Literal["warning", "blocking"]
    message: str
    candidates: list[str] = Field(default_factory=list)


class StagedObservation(BaseModel):
    row_id: str
    observation_date: str
    source_kind: SourceKind
    raw_test_name: str
    canonical_code: str | None = None
    display_name: str | None = None
    category: str | None = None
    raw_value: str
    numeric_value: float | None = None
    value_comparator: Literal["=", "<", "<=", ">", ">="] | None = None
    raw_unit: str = ""
    canonical_value: float | None = None
    canonical_unit: str = ""
    unit_converted: bool = False
    raw_ref_interval: str | None = None
    canonical_ref_low: float | None = None
    canonical_ref_high: float | None = None
    flag_status: FlagStatus = "unscored"
    flag_reason: str = ""
    source_page: int = 1
    evidence_snippet: str = ""
    evidence_verified: bool = False
    confidence: float = 0.0
    issues: list[VerificationIssue] = Field(default_factory=list)
    decision: RowDecision = "approved"


class RedactionSummary(BaseModel):
    total_redactions: int = 0
    fields_redacted: dict[str, int] = Field(default_factory=dict)


class StagedImportResponse(BaseModel):
    stage_id: str
    filename: str
    lab_name: str
    package_name: str
    collection_date: str
    status: Literal["pending_review", "committed"]
    provider: str
    model: str
    redaction: RedactionSummary
    total_rows: int
    auto_approved_count: int
    needs_review_count: int
    rows: list[StagedObservation]


class RowOverride(BaseModel):
    row_id: str
    decision: RowDecision
    canonical_code: str | None = None
    raw_unit: str | None = None
    raw_value: str | None = None
    raw_ref_interval: str | None = None


class CommitStageRequest(BaseModel):
    overrides: list[RowOverride] = Field(default_factory=list)


class CommitSummary(BaseModel):
    stage_id: str
    reports_upserted: list[str]
    observations_inserted: int
    observations_upgraded: int
    observations_preserved_from_overwrite: int
    observations_duplicates_skipped: int = 0
    observations_skipped: int


# --- Longitudinal Analytics & Reporting ---

class LongitudinalPoint(BaseModel):
    report_id: str
    collection_date: str
    lab_name: str
    package_name: str
    source_kind: SourceKind
    raw_value: str
    canonical_value: float | None = None
    raw_unit: str
    canonical_unit: str
    unit_converted: bool
    raw_ref_interval: str | None = None
    canonical_ref_low: float | None = None
    canonical_ref_high: float | None = None
    flag_status: FlagStatus
    flag_reason: str
    evidence_snippet: str
    source_page: int


class AssaySeries(BaseModel):
    canonical_code: str
    display_name: str
    category: str
    canonical_unit: str
    value_kind: Literal["numeric", "qualitative"]
    anti_collision_group: str | None = None
    points: list[LongitudinalPoint]
    latest_flag: FlagStatus
    persistent_out_of_range: bool
    out_of_range_count: int
    measured_count: int
    not_measured_in_latest: bool
    has_interval_drift: bool


class IntervalDriftEvent(BaseModel):
    canonical_code: str
    display_name: str
    earlier_date: str
    earlier_interval: str
    later_date: str
    later_interval: str
    retroactive_flip_prevented: bool
    example_detail: str


class LongitudinalSnapshot(BaseModel):
    report_dates: list[str]
    reports: list[dict]
    series: list[AssaySeries]
    persistent_flags: list[dict]
    interval_drift_events: list[IntervalDriftEvent]
    assay_splits_preserved: list[dict]
    not_measured_in_latest: list[dict]
    unscored_observations: list[dict]


# --- Grounded Q&A & Doctor-Prep Brief ---

class Citation(BaseModel):
    report_date: str
    canonical_code: str
    display_name: str
    quoted_value: str
    verified: bool = True


class GroundedAnswer(BaseModel):
    answer: str
    doctor_questions: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    refused: bool = False
    abstained: bool = False
    verification_passed: bool = True
    verification_warnings: list[str] = Field(default_factory=list)
    provider: str = "mock"
    model: str = "mock"
    latency_ms: int = 0


class QARequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=600)


# --- Telemetry ---

class TelemetrySummary(BaseModel):
    total_events: int
    avg_latency_ms: float
    total_prompt_tokens: int
    total_completion_tokens: int
    total_pii_redactions: int
    failed_ingests: int
    review_flags_count: int = 0
    citation_warnings_count: int = 0
    verification_warnings_count: int
    recent_events: list[dict]
