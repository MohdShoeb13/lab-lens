"""End-to-end golden assertions after loading all 3 demo reports (B5)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.analytics.engine import build_longitudinal_snapshot
from backend.config import Settings
from backend.main import create_app
from backend.schemas import CommitStageRequest, RawExtractedObservation, RawReportExtraction
from backend.storage.repository import LabLensRepository


def test_b5_jan_2024_vitamin_d_is_unclipped_and_normal_end_to_end(tmp_path: Path):
    settings = Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "golden.db"))
    client = TestClient(create_app(settings=settings))

    res = client.post("/api/demo/load-all")
    assert res.status_code == 200
    snap = client.get("/api/longitudinal").json()
    by_code = {s["canonical_code"]: s for s in snap["series"]}

    # Jan 2024 Vitamin D must retain the full graded scale including "Sufficient 30-100" and score normal
    vit_d_pts = {p["collection_date"]: p for p in by_code["vitamin_d_25oh"]["points"]}
    jan_vit_d = vit_d_pts["2024-01-17"]
    assert jan_vit_d["raw_ref_interval"] == "Deficient <20; Borderline 20-30; Sufficient 30-100"
    assert jan_vit_d["flag_status"] == "normal"
    assert jan_vit_d["canonical_ref_low"] == 30.0
    assert jan_vit_d["canonical_ref_high"] == 100.0

    # Oct 2024 Vitamin D 26.2 is normal under 20-100 (and would be borderline under Jan 2024's graded scale)
    oct_vit_d = vit_d_pts["2024-10-18"]
    assert oct_vit_d["raw_ref_interval"] == "20 - 100"
    assert oct_vit_d["flag_status"] == "normal"

    # Only MCH should be unscored — Vitamin D must not be in unscored_observations
    unscored_codes = {u["canonical_code"] for u in snap["unscored_observations"]}
    assert unscored_codes == {"mch"}

    # Vitamin D drift event reflects the real Oct 2024 normal->borderline prevention, not unscored->normal
    vit_d_drift = [d for d in snap["interval_drift_events"] if d["canonical_code"] == "vitamin_d_25oh"][0]
    assert vit_d_drift["retroactive_flip_prevented"] is True
    assert "unscored" not in vit_d_drift["example_detail"]
    assert "borderline" in vit_d_drift["example_detail"]

    # Golden spot-checks across all key demo rows
    expected_flags = {
        ("hemoglobin", "2024-01-17"): "normal",
        ("hemoglobin", "2024-10-18"): "normal",
        ("hemoglobin", "2026-07-30"): "normal",
        ("mch", "2024-01-17"): "unscored",
        ("lymphocytes", "2024-01-17"): "high",
        ("lymphocytes", "2024-10-18"): "high",
        ("lymphocytes", "2026-07-30"): "high",
        ("glucose_fasting", "2024-01-17"): "normal",
        ("glucose_fasting", "2024-10-18"): "normal",
        ("glucose_fasting", "2026-07-30"): "high",
        ("potassium", "2024-01-17"): "normal",
        ("potassium", "2024-10-18"): "normal",
        ("potassium", "2026-07-30"): "normal",
        ("uric_acid", "2024-01-17"): "high",
        ("uric_acid", "2024-10-18"): "high",
        ("uric_acid", "2026-07-30"): "high",
        ("triglycerides", "2024-01-17"): "high",
        ("triglycerides", "2024-10-18"): "high",
        ("triglycerides", "2026-07-30"): "high",
        ("lipoprotein_a", "2024-01-17"): "normal",
        ("sgot_ast", "2024-01-17"): "normal",
        ("sgot_ast", "2024-10-18"): "normal",
        ("sgot_ast", "2026-07-30"): "high",
        ("urine_glucose", "2024-01-17"): "normal",
        ("urine_blood", "2024-10-18"): "abnormal",
    }
    for (code, dt), expected in expected_flags.items():
        pts = {p["collection_date"]: p for p in by_code[code]["points"]}
        assert pts[dt]["flag_status"] == expected, f"Mismatch for {code} on {dt}"


def test_b5_unscored_on_either_side_never_counts_as_prevented_flip(tmp_path: Path):
    from backend.domain.verifier import verify_extraction
    from backend.schemas import RedactionSummary, StagedImportResponse

    repo = LabLensRepository(tmp_path / "unscored_flip.db")

    # Report 1: censored value <50 against 0-29 -> unscored
    src1 = "Cardiac | Lipoprotein (a) | <50.00 | mg/dL | 0 - 29"
    ext1 = RawReportExtraction(
        lab_name="Lab A",
        collection_date="2024-01-01",
        observations=[
            RawExtractedObservation(
                raw_test_name="Lipoprotein (a)",
                raw_value="<50.00",
                raw_unit="mg/dL",
                raw_ref_interval="0 - 29",
                evidence_snippet=src1,
                confidence=0.98,
            )
        ],
    )
    rows1 = verify_extraction(ext1, src1)
    assert rows1[0].flag_status == "unscored"
    st1 = StagedImportResponse(
        stage_id="stg_1",
        filename="r1.pdf",
        lab_name="Lab A",
        package_name="P1",
        collection_date="2024-01-01",
        status="pending_review",
        provider="mock",
        model="mock",
        redaction=RedactionSummary(),
        total_rows=1,
        auto_approved_count=1,
        needs_review_count=0,
        rows=rows1,
    )
    repo.save_staged_import(st1, src1)
    repo.commit_stage(st1, rows1)

    # Report 2: range widened to 0 - 60, value <50.00 -> normal (under r1 it was unscored)
    src2 = "Cardiac | Lipoprotein (a) | <50.00 | mg/dL | 0 - 60"
    ext2 = RawReportExtraction(
        lab_name="Lab B",
        collection_date="2025-01-01",
        observations=[
            RawExtractedObservation(
                raw_test_name="Lipoprotein (a)",
                raw_value="<50.00",
                raw_unit="mg/dL",
                raw_ref_interval="0 - 60",
                evidence_snippet=src2,
                confidence=0.98,
            )
        ],
    )
    rows2 = verify_extraction(ext2, src2)
    assert rows2[0].flag_status == "normal"
    st2 = StagedImportResponse(
        stage_id="stg_2",
        filename="r2.pdf",
        lab_name="Lab B",
        package_name="P2",
        collection_date="2025-01-01",
        status="pending_review",
        provider="mock",
        model="mock",
        redaction=RedactionSummary(),
        total_rows=1,
        auto_approved_count=1,
        needs_review_count=0,
        rows=rows2,
    )
    repo.save_staged_import(st2, src2)
    repo.commit_stage(st2, rows2)

    snap = build_longitudinal_snapshot(repo)
    assert len(snap.interval_drift_events) == 1
    assert snap.interval_drift_events[0].retroactive_flip_prevented is False
