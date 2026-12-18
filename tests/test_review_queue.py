"""Rows flagged for review are saved only after a human explicitly approves them."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.domain.registry import get_registry
from backend.ingestion.pipeline import IngestionPipeline
from backend.llm.base import LLMCallResult
from backend.schemas import CommitStageRequest, RawExtractedObservation, RawReportExtraction, RowOverride
from backend.storage.repository import LabLensRepository

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "pdfs" / "failure_ambiguous_report.pdf"


class LowConfidenceLLM:
    """Returns one correct, verifiable row that the model itself marked as low confidence."""

    name = "stub"
    model = "stub-low-confidence"

    def extract_report(self, redacted_text: str) -> LLMCallResult[RawReportExtraction]:
        row = RawExtractedObservation(
            raw_test_name="Hemoglobin",
            raw_value="14.8",
            raw_unit="g/dL",
            raw_ref_interval="13.0 - 17.0",
            evidence_snippet="Hemoglobin | 14.8 | g/dL | 13.0 - 17.0",
            confidence=0.5,
        )
        data = RawReportExtraction(lab_name="Stub Lab", collection_date="2026-09-15", observations=[row])
        return LLMCallResult(data=data, provider=self.name, model=self.model, prompt_tokens=0, completion_tokens=0, latency_ms=1)


@pytest.fixture()
def staged(tmp_path: Path):
    repo = LabLensRepository(tmp_path / "review.db")
    pipeline = IngestionPipeline(repo=repo, llm=LowConfidenceLLM(), registry=get_registry())
    stage = pipeline.stage_pdf(FIXTURE.read_bytes(), FIXTURE.name)
    row = stage.rows[0]
    assert row.decision == "needs_review"
    assert [i.code for i in row.issues] == ["LOW_CONFIDENCE"]
    return pipeline, repo, stage, row


def test_untouched_low_confidence_row_is_not_saved(staged):
    pipeline, repo, stage, row = staged
    # The override an older UI sent for every untouched row: same decision, same fields.
    untouched = RowOverride(
        row_id=row.row_id, decision=row.decision, canonical_code=row.canonical_code, raw_unit=row.raw_unit
    )
    summary = pipeline.commit_staged_import(stage.stage_id, CommitStageRequest(overrides=[untouched]))
    assert summary.observations_inserted == 0
    assert summary.observations_skipped == 1
    assert repo.fetch_all_observations() == []


def test_low_confidence_row_without_overrides_is_not_saved(staged):
    pipeline, repo, stage, _ = staged
    summary = pipeline.commit_staged_import(stage.stage_id, CommitStageRequest())
    assert summary.observations_inserted == 0
    assert summary.observations_skipped == 1


def test_low_confidence_row_is_saved_after_explicit_approval(staged):
    pipeline, repo, stage, row = staged
    approve = RowOverride(row_id=row.row_id, decision="approved")
    summary = pipeline.commit_staged_import(stage.stage_id, CommitStageRequest(overrides=[approve]))
    assert summary.observations_inserted == 1
    saved = repo.fetch_all_observations()
    assert [(o["canonical_code"], o["raw_value"]) for o in saved] == [("hemoglobin", "14.8")]
