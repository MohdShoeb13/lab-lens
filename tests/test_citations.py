"""Tests for strict citation matching, prose number/date verification (B3), and dynamic brief questions (B10)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.analytics.engine import build_longitudinal_snapshot
from backend.analytics.qa_service import verify_citations
from backend.config import Settings
from backend.main import create_app
from backend.schemas import Citation, CommitStageRequest, GroundedAnswer


@pytest.fixture()
def loaded_client(tmp_path: Path) -> TestClient:
    settings = Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "b3.db"))
    client = TestClient(create_app(settings=settings))
    res = client.post("/api/demo/load-all")
    assert res.status_code == 200
    return client


def test_b3_empty_and_partial_citation_quotes_are_rejected(loaded_client: TestClient):
    snap = build_longitudinal_snapshot(loaded_client.app.state.repo)

    empty_cit = GroundedAnswer(
        answer="Your Hemoglobin was recorded on 2026-07-30.",
        citations=[
            Citation(
                report_date="2026-07-30",
                canonical_code="hemoglobin",
                display_name="Hemoglobin",
                quoted_value="",
            )
        ],
    )
    res_empty = verify_citations(empty_cit, snap)
    assert res_empty.verification_passed is False
    assert res_empty.citations[0].verified is False

    partial_cit = GroundedAnswer(
        answer="Your Hemoglobin was 1 on 2026-07-30.",
        citations=[
            Citation(
                report_date="2026-07-30",
                canonical_code="hemoglobin",
                display_name="Hemoglobin",
                quoted_value="1",
            )
        ],
    )
    res_partial = verify_citations(partial_cit, snap)
    assert res_partial.verification_passed is False
    assert res_partial.citations[0].verified is False


def test_b3_prose_only_invented_number_or_date_fails_verification(loaded_client: TestClient):
    snap = build_longitudinal_snapshot(loaded_client.app.state.repo)

    invented_num = GroundedAnswer(
        answer="Your Hemoglobin was 14.4 g/dL on 2026-07-30, and your ferritin was 347.8.",
        citations=[
            Citation(
                report_date="2026-07-30",
                canonical_code="hemoglobin",
                display_name="Hemoglobin",
                quoted_value="14.4",
            )
        ],
    )
    res_num = verify_citations(invented_num, snap)
    assert res_num.verification_passed is False
    assert any("347.8" in w for w in res_num.verification_warnings)

    invented_date = GroundedAnswer(
        answer="Your Hemoglobin was 14.4 g/dL on 2025-05-05.",
        citations=[
            Citation(
                report_date="2026-07-30",
                canonical_code="hemoglobin",
                display_name="Hemoglobin",
                quoted_value="14.4",
            )
        ],
    )
    res_date = verify_citations(invented_date, snap)
    assert res_date.verification_passed is False
    assert any("2025-05-05" in w for w in res_date.verification_warnings)


def test_b3_numbers_without_citations_fail_verification(loaded_client: TestClient):
    snap = build_longitudinal_snapshot(loaded_client.app.state.repo)

    uncited = GroundedAnswer(
        answer="Your Hemoglobin was 14.4 g/dL on 2026-07-30.",
        citations=[],
    )
    res = verify_citations(uncited, snap)
    assert res.verification_passed is False
    assert any("without any verifiable citations" in w for w in res.verification_warnings)


def test_b3_exact_citations_with_optional_unit_pass(loaded_client: TestClient):
    snap = build_longitudinal_snapshot(loaded_client.app.state.repo)

    good = GroundedAnswer(
        answer="Your Hemoglobin was 14.4 g/dL on 2026-07-30.",
        citations=[
            Citation(
                report_date="2026-07-30",
                canonical_code="hemoglobin",
                display_name="Hemoglobin",
                quoted_value="14.4 g/dL",
            )
        ],
    )
    res = verify_citations(good, snap)
    assert res.verification_passed is True
    assert res.citations[0].verified is True


def test_b10_mock_brief_builds_questions_from_actual_snapshot(tmp_path: Path):
    settings = Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "single.db"))
    client = TestClient(create_app(settings=settings))

    # Stage & commit only Hemoglobin from the ambiguous fixture (no Uric Acid, no Vitamin D, no Free T3)
    staged = client.post("/api/ingest/fixture/failure_ambiguous_report.pdf").json()
    res = client.post(f"/api/stages/{staged['stage_id']}/commit", json=CommitStageRequest().model_dump())
    assert res.status_code == 200

    brief = client.post("/api/brief").json()
    assert brief["verification_passed"] is True
    joined_q = " ".join(brief["doctor_questions"])
    assert "Uric Acid" not in joined_q
    assert "Vitamin B12" not in joined_q
    assert "Free T3" not in joined_q
    assert len(brief["doctor_questions"]) >= 2
