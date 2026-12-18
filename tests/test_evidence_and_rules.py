"""Tests for row-anchored evidence checks (B2), unapprovable rows (B6), unparsed intervals (B7), and registry rules (B10)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.domain.intervals import parse_reference_interval
from backend.domain.registry import AssayRegistry, get_registry
from backend.domain.verifier import verify_evidence_in_source, verify_single_observation
from backend.main import create_app
from backend.schemas import RawExtractedObservation


SOURCE_PDF_TEXT = (
    "CBC | Hemoglobin | 15.4 | g/dL | 13.0 - 17.0\n"
    "Kidney | Potassium | 4.1 | mmol/L | 3.5 - 5.5\n"
    "Diabetes | Glucose - Fasting | 110 | mg/dL | 70 - 99\n"
)


def test_b2_swapped_value_across_lines_is_rejected():
    # Potassium's value 4.1 must not verify against Hemoglobin
    assert verify_evidence_in_source("4.1", "Hemoglobin", SOURCE_PDF_TEXT) is False
    obs = RawExtractedObservation(
        raw_test_name="Hemoglobin",
        raw_value="4.1",
        raw_unit="g/dL",
        raw_ref_interval="13.0 - 17.0",
        evidence_snippet="CBC | Hemoglobin | 15.4 | g/dL | 13.0 - 17.0",
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", SOURCE_PDF_TEXT)
    assert staged.evidence_verified is False
    assert staged.decision == "needs_review"
    assert any(i.code == "EVIDENCE_NOT_FOUND" for i in staged.issues)


def test_b2_invented_reference_interval_is_rejected():
    obs = RawExtractedObservation(
        raw_test_name="Potassium",
        raw_value="4.1",
        raw_unit="mmol/L",
        raw_ref_interval="4.5 - 9.0",
        evidence_snippet="Kidney | Potassium | 4.1 | mmol/L | 3.5 - 5.5",
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", SOURCE_PDF_TEXT)
    assert staged.evidence_verified is False
    assert staged.decision == "needs_review"
    assert any(i.code == "EVIDENCE_NOT_FOUND" for i in staged.issues)


def test_b2_fabricated_evidence_snippet_is_rejected():
    obs = RawExtractedObservation(
        raw_test_name="Potassium",
        raw_value="4.1",
        raw_unit="mmol/L",
        raw_ref_interval="4.5 - 9.0",
        evidence_snippet="Kidney | Potassium | 4.1 | mmol/L | 4.5 - 9.0",
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", SOURCE_PDF_TEXT)
    assert staged.evidence_verified is False
    assert staged.decision == "needs_review"


def test_b2_wrong_unit_and_implausible_value_blocked_and_unscored():
    # Even if a crafted/corrupted PDF literally printed "110 mmol/L", plausibility bounds catch 1982 mg/dL
    crafted_pdf = "Diabetes | Glucose - Fasting | 110 | mmol/L | 3.89 - 5.50\n"
    obs = RawExtractedObservation(
        raw_test_name="Glucose - Fasting",
        raw_value="110",
        raw_unit="mmol/L",
        raw_ref_interval="3.89 - 5.50",
        evidence_snippet="Diabetes | Glucose - Fasting | 110 | mmol/L | 3.89 - 5.50",
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", crafted_pdf)
    assert staged.decision == "needs_review"
    assert any(i.code == "IMPLAUSIBLE_VALUE" for i in staged.issues)
    assert staged.flag_status == "unscored"

    # When PDF printed mg/dL and LLM misread mmol/L, BOTH evidence and plausibility catch it
    obs_wrong_unit = RawExtractedObservation(
        raw_test_name="Glucose - Fasting",
        raw_value="110",
        raw_unit="mmol/L",
        raw_ref_interval="70 - 99",
        evidence_snippet="Diabetes | Glucose - Fasting | 110 | mg/dL | 70 - 99",
        confidence=0.98,
    )
    staged2 = verify_single_observation(obs_wrong_unit, "2026-01-01", SOURCE_PDF_TEXT)
    codes = {i.code for i in staged2.issues}
    assert {"EVIDENCE_NOT_FOUND", "IMPLAUSIBLE_VALUE"}.issubset(codes)
    assert staged2.decision == "needs_review"
    assert staged2.flag_status == "unscored"


@pytest.mark.parametrize("raw_range", ["See lab footnote", "Varies by trimester", "10 / 20 / 30"])
def test_b7_printed_but_unparsed_interval_is_blocking_not_missing(raw_range: str):
    parsed = parse_reference_interval(raw_range)
    assert parsed.kind == "unparsed"

    pdf = f"CBC | Hemoglobin | 15.0 | g/dL | {raw_range}\n"
    obs = RawExtractedObservation(
        raw_test_name="Hemoglobin",
        raw_value="15.0",
        raw_unit="g/dL",
        raw_ref_interval=raw_range,
        evidence_snippet=pdf.strip(),
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", pdf)
    assert staged.decision == "needs_review"
    assert staged.flag_status == "unscored"
    assert any(i.code == "UNPARSED_REFERENCE_INTERVAL" and i.severity == "blocking" for i in staged.issues)
    assert not any(i.code == "MISSING_REFERENCE_INTERVAL" for i in staged.issues)


def test_b10_unknown_unit_row_is_unscored_not_flagged():
    pdf = "Fasting Glucose | 5.8 | weird_u | 3.89 - 5.50\n"
    obs = RawExtractedObservation(
        raw_test_name="Fasting Glucose",
        raw_value="5.8",
        raw_unit="weird_u",
        raw_ref_interval="3.89 - 5.50",
        evidence_snippet=pdf.strip(),
        confidence=0.95,
    )
    staged = verify_single_observation(obs, "2026-01-01", pdf)
    assert any(i.code == "UNKNOWN_UNIT" for i in staged.issues)
    assert staged.flag_status == "unscored"


def test_b6_approving_row_with_unresolved_blocking_issue_returns_422(tmp_path: Path):
    settings = Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "b6.db"))
    client = TestClient(create_app(settings=settings))

    staged = client.post("/api/ingest/fixture/failure_ambiguous_report.pdf").json()
    by_name = {r["raw_test_name"]: r for r in staged["rows"]}

    # Try to approve unmapped "Serum Zymogen-X" without selecting a canonical_code
    res = client.post(
        f"/api/stages/{staged['stage_id']}/commit",
        json={
            "overrides": [
                {"row_id": by_name["Serum Zymogen-X"]["row_id"], "decision": "approved"},
            ]
        },
    )
    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail["code"] == "UNAPPROVABLE_ROWS"
    assert "Serum Zymogen-X" in detail["message"]


def test_b10_registry_rejects_duplicate_aliases_at_load(tmp_path: Path):
    bad_registry = {
        "version": "1.0.0",
        "ambiguous_names": {},
        "assays": [
            {
                "code": "assay_a",
                "display_name": "Assay A",
                "category": "Test",
                "canonical_unit": "mg/dL",
                "value_kind": "numeric",
                "aliases": ["shared alias"],
                "unit_conversions": {"mg/dl": 1.0},
            },
            {
                "code": "assay_b",
                "display_name": "Assay B",
                "category": "Test",
                "canonical_unit": "mg/dL",
                "value_kind": "numeric",
                "aliases": ["Shared Alias"],
                "unit_conversions": {"mg/dl": 1.0},
            },
        ],
    }
    p = tmp_path / "bad_registry.json"
    p.write_text(json.dumps(bad_registry), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate alias"):
        AssayRegistry(path=p)
