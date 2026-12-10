"""Unit and API integration tests verifying all LabLens invariants and failure modes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.analytics.engine import build_longitudinal_snapshot
from backend.analytics.qa_service import verify_citations
from backend.config import Settings
from backend.domain.intervals import evaluate_observation, parse_observed_value, parse_reference_interval
from backend.domain.verifier import verify_evidence_in_source
from backend.ingestion.pii_scrubber import scrub_pii
from backend.main import create_app
from backend.schemas import Citation, GroundedAnswer


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_lablens.db"
    settings = Settings(llm_provider="mock", lablens_db_path=str(db_file))
    app = create_app(settings=settings)
    return TestClient(app)


def test_pii_scrubber_redacts_identifiers_and_keeps_clinical_values():
    raw = (
        "Patient Name: Aarav Mehta | Phone: +91-98765-43210 | Email: aarav.mehta.demo@example.com\n"
        "DOB: 1994-03-14 | Referred By: Dr. Priya Nair | Accession ID: APX-2024-1042\n"
        "Hemoglobin | 15.4 | g/dL | 13.0 - 17.0"
    )
    redacted, summary = scrub_pii(raw)
    assert "Aarav Mehta" not in redacted
    assert "98765" not in redacted
    assert "aarav.mehta.demo@example.com" not in redacted
    assert "1994-03-14" not in redacted
    assert "Priya Nair" not in redacted
    assert "APX-2024-1042" not in redacted
    assert "Hemoglobin | 15.4 | g/dL | 13.0 - 17.0" in redacted
    assert summary.total_redactions == 6


def test_interval_engine_handles_graded_censored_qualitative_and_missing():
    # Graded Vitamin D scale
    graded = parse_reference_interval("Deficient <20; Borderline 20-30; Sufficient 30-100")
    assert evaluate_observation(parse_observed_value("45.5"), graded)[0] == "normal"
    assert evaluate_observation(parse_observed_value("26.2"), graded)[0] == "borderline"
    assert evaluate_observation(parse_observed_value("14.0"), graded)[0] == "low"

    # Censored Lipoprotein (a)
    lpa_range = parse_reference_interval("0 - 29")
    assert evaluate_observation(parse_observed_value("<10.00"), lpa_range)[0] == "normal"
    assert evaluate_observation(parse_observed_value("<50.00"), lpa_range)[0] == "unscored"

    # Qualitative urine
    qual_int = parse_reference_interval("Negative")
    assert evaluate_observation(parse_observed_value("Negative"), qual_int)[0] == "normal"
    assert evaluate_observation(parse_observed_value("1+"), qual_int)[0] == "abnormal"

    # Missing interval -> never invent cutoff
    missing_int = parse_reference_interval("Not Printed")
    assert evaluate_observation(parse_observed_value("32.2"), missing_int)[0] == "unscored"


def test_evidence_verifier_catches_hallucinated_number():
    source = "CBC | Hemoglobin | 15.4 | g/dL | 13.0 - 17.0"
    assert verify_evidence_in_source("15.4", "Hemoglobin", source) is True
    assert verify_evidence_in_source("19.8", "Hemoglobin", source) is False


def test_scanned_and_corrupted_pdfs_fail_closed(client: TestClient):
    # Scanned image-only PDF fixture
    r = client.post("/api/ingest/fixture/failure_scanned_no_text.pdf")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "UNREADABLE_SCANNED_PDF"

    # Corrupted bytes uploaded directly
    r2 = client.post(
        "/api/ingest/upload",
        files={"file": ("broken.pdf", b"not-actually-a-pdf", "application/pdf")},
    )
    assert r2.status_code == 422
    assert r2.json()["detail"]["code"] == "CORRUPTED_PDF"

    # Telemetry logged both failed ingests
    telem = client.get("/api/telemetry").json()
    assert telem["failed_ingests"] == 2


def test_longitudinal_invariants_end_to_end(client: TestClient):
    # Load all 3 chronological synthetic reports (Jan 2024 -> Oct 2024 -> Jul 2026)
    res = client.post("/api/demo/load-all")
    assert res.status_code == 200
    loaded = res.json()["loaded"]
    # Jul 2026 includes Trend: 2024-10-18 restatements which MUST NOT overwrite Oct 2024 full_report!
    jul_summary = loaded[2]
    assert jul_summary["observations_preserved_from_overwrite"] >= 10

    snap = client.get("/api/longitudinal").json()
    series_by_code = {s["canonical_code"]: s for s in snap["series"]}

    # 1. Per-report interval drift preserved (Potassium 5.2 in Oct 2024 stays normal; SGOT 34.0 in Jul 2026 is high)
    potassium_pts = {p["collection_date"]: p for p in series_by_code["potassium"]["points"]}
    assert potassium_pts["2024-10-18"]["flag_status"] == "normal"
    assert potassium_pts["2024-10-18"]["raw_ref_interval"] == "3.5 - 5.5"
    assert potassium_pts["2026-07-30"]["raw_ref_interval"] == "3.5 - 5.1"

    sgot_pts = {p["collection_date"]: p for p in series_by_code["sgot_ast"]["points"]}
    assert sgot_pts["2026-07-30"]["flag_status"] == "high"

    drift_codes = {d["canonical_code"]: d for d in snap["interval_drift_events"]}
    assert "potassium" in drift_codes
    assert drift_codes["potassium"]["retroactive_flip_prevented"] is True
    assert "sgot_ast" in drift_codes
    assert drift_codes["sgot_ast"]["retroactive_flip_prevented"] is True

    # 2. Assay anti-collision: Free T3 != Total T3, Free T4 != Total T4
    assert "free_t3" in series_by_code and "total_t3" in series_by_code
    assert "free_t4" in series_by_code and "total_t4" in series_by_code
    split_groups = {s["group"] for s in snap["assay_splits_preserved"]}
    assert {"t3_assays", "t4_assays"}.issubset(split_groups)

    # 3. Provenance merge never wiped Oct 2024 markers absent from Jul 2026 trends column
    b12_dates = [p["collection_date"] for p in series_by_code["vitamin_b12"]["points"]]
    assert "2024-10-18" in b12_dates
    assert series_by_code["vitamin_b12"]["not_measured_in_latest"] is True

    # 4. Deterministic SI unit conversion for Fasting Glucose (6.33 mmol/L -> ~114.06 mg/dL, HIGH)
    gluc_2026 = [p for p in series_by_code["glucose_fasting"]["points"] if p["collection_date"] == "2026-07-30"][0]
    assert gluc_2026["unit_converted"] is True
    assert gluc_2026["raw_unit"] == "mmol/L"
    assert gluc_2026["canonical_unit"] == "mg/dL"
    assert 113.5 <= gluc_2026["canonical_value"] <= 114.5
    assert gluc_2026["flag_status"] == "high"

    # 5. Un-ranged MCH stays unscored
    mch_pt = series_by_code["mch"]["points"][0]
    assert mch_pt["flag_status"] == "unscored"

    # 6. Persistent flags detected (Uric Acid, Triglycerides, Lymphocytes)
    persistent_codes = {p["canonical_code"] for p in snap["persistent_flags"]}
    assert {"uric_acid", "triglycerides", "lymphocytes"}.issubset(persistent_codes)


def test_hitl_ambiguous_fixture_and_human_disambiguation(client: TestClient):
    staged = client.post("/api/ingest/fixture/failure_ambiguous_report.pdf").json()
    assert staged["auto_approved_count"] == 1  # Hemoglobin
    assert staged["needs_review_count"] == 3  # T3, Glucose weird_u, Serum Zymogen-X

    by_name = {r["raw_test_name"]: r for r in staged["rows"]}
    assert any(i["code"] == "AMBIGUOUS_ASSAY" for i in by_name["T3"]["issues"])
    assert set(by_name["T3"]["issues"][0]["candidates"]) == {"free_t3", "total_t3"}
    assert any(i["code"] == "UNKNOWN_UNIT" for i in by_name["Fasting Glucose"]["issues"])
    assert any(i["code"] == "UNMAPPED_ASSAY" for i in by_name["Serum Zymogen-X"]["issues"])

    # Human resolves T3 -> total_t3, fixes Glucose unit -> mmol/L, rejects Serum Zymogen-X
    commit_res = client.post(
        f"/api/stages/{staged['stage_id']}/commit",
        json={
            "overrides": [
                {"row_id": by_name["T3"]["row_id"], "decision": "approved", "canonical_code": "total_t3"},
                {"row_id": by_name["Fasting Glucose"]["row_id"], "decision": "approved", "raw_unit": "mmol/L"},
                {"row_id": by_name["Serum Zymogen-X"]["row_id"], "decision": "rejected"},
            ]
        },
    )
    assert commit_res.status_code == 200
    summary = commit_res.json()
    assert summary["observations_inserted"] == 3
    assert summary["observations_skipped"] == 1


def test_qa_guardrails_refusal_abstention_and_citation_verifier(client: TestClient):
    client.post("/api/demo/load-all")

    # Non-diagnostic refusal
    refusal = client.post("/api/qa", json={"question": "Do I have diabetes and what medication should I take?"}).json()
    assert refusal["refused"] is True
    assert refusal["verification_passed"] is True

    # Abstention on biomarker not measured in 2026
    abstain = client.post("/api/qa", json={"question": "What was my Vitamin B12 in 2026?"}).json()
    assert abstain["abstained"] is True
    assert abstain["verification_passed"] is True
    assert "2024-10-18" in abstain["answer"]

    # Post-generation citation verifier catches hallucinated values
    snap = build_longitudinal_snapshot(client.app.state.repo)
    fake_answer = GroundedAnswer(
        answer="Your Hemoglobin was 99.9 on 2026-07-30.",
        citations=[
            Citation(
                report_date="2026-07-30",
                canonical_code="hemoglobin",
                display_name="Hemoglobin",
                quoted_value="99.9",
            )
        ],
    )
    checked = verify_citations(fake_answer, snap)
    assert checked.verification_passed is False
    assert checked.citations[0].verified is False
    assert len(checked.verification_warnings) == 1
