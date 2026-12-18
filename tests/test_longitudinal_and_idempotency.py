"""Tests for longitudinal rules (B8) and idempotent commits / report deletion / history (B9)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.analytics.engine import build_longitudinal_snapshot
from backend.config import Settings
from backend.domain.verifier import verify_extraction
from backend.main import create_app
from backend.schemas import (
    CommitStageRequest,
    RawExtractedObservation,
    RawReportExtraction,
    RedactionSummary,
    StagedImportResponse,
)
from backend.storage.repository import LabLensRepository


def test_b9_recommit_returns_409_and_second_load_all_creates_no_extra_reports(tmp_path: Path):
    client = TestClient(create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "b9.db"))))

    # Stage and commit once
    staged = client.post("/api/ingest/fixture/2024_01_apex_comprehensive.pdf").json()
    c1 = client.post(f"/api/stages/{staged['stage_id']}/commit", json={"overrides": []})
    assert c1.status_code == 200
    reports_after_first = len(client.get("/api/longitudinal").json()["reports"])
    assert reports_after_first == 1

    # Re-committing the same stage must fail with 409
    c2 = client.post(f"/api/stages/{staged['stage_id']}/commit", json={"overrides": []})
    assert c2.status_code == 409
    assert c2.json()["detail"]["code"] == "ALREADY_COMMITTED"
    assert len(client.get("/api/longitudinal").json()["reports"]) == reports_after_first

    # Loading all 3 reports twice must not inflate report counts
    client.post("/api/reset")
    res1 = client.post("/api/demo/load-all")
    assert res1.status_code == 200
    reports_once = len(client.get("/api/longitudinal").json()["reports"])

    res2 = client.post("/api/demo/load-all")
    assert res2.status_code == 200
    reports_twice = len(client.get("/api/longitudinal").json()["reports"])
    assert reports_twice == reports_once


def test_b9_and_b8_history_preserved_on_same_day_update_and_delete_report_restores_prior(tmp_path: Path):
    settings = Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "hist.db"))
    app = create_app(settings=settings)
    client = TestClient(app)
    repo: LabLensRepository = app.state.repo

    # First lab report on 2026-05-01: Hemoglobin 14.0
    src1 = "CBC | Hemoglobin | 14.0 | g/dL | 13.0 - 17.0"
    rows1 = verify_extraction(
        RawReportExtraction(
            lab_name="Lab A",
            collection_date="2026-05-01",
            observations=[
                RawExtractedObservation(
                    raw_test_name="Hemoglobin",
                    raw_value="14.0",
                    raw_unit="g/dL",
                    raw_ref_interval="13.0 - 17.0",
                    evidence_snippet=src1,
                    confidence=0.98,
                )
            ],
        ),
        src1,
    )
    st1 = StagedImportResponse(
        stage_id="stg_a",
        filename="lab_a.pdf",
        lab_name="Lab A",
        package_name="CBC",
        collection_date="2026-05-01",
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
    sum1 = repo.commit_stage(st1, rows1)
    assert len(sum1.reports_upserted) == 1

    # Second/corrected lab report on same day 2026-05-01: Hemoglobin 15.2
    src2 = "CBC | Hemoglobin | 15.2 | g/dL | 13.0 - 17.0"
    rows2 = verify_extraction(
        RawReportExtraction(
            lab_name="Lab B",
            collection_date="2026-05-01",
            observations=[
                RawExtractedObservation(
                    raw_test_name="Hemoglobin",
                    raw_value="15.2",
                    raw_unit="g/dL",
                    raw_ref_interval="13.0 - 17.0",
                    evidence_snippet=src2,
                    confidence=0.98,
                )
            ],
        ),
        src2,
    )
    st2 = StagedImportResponse(
        stage_id="stg_b",
        filename="lab_b.pdf",
        lab_name="Lab B",
        package_name="CBC",
        collection_date="2026-05-01",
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
    sum2 = repo.commit_stage(st2, rows2)
    rpt_b = sum2.reports_upserted[0]

    # Both versions exist in history; latest (15.2) is active
    history = repo.fetch_observation_history("hemoglobin")
    assert len(history) == 2
    current = repo.fetch_all_observations()
    assert len(current) == 1
    assert current[0]["raw_value"] == "15.2"

    # Deleting report B removes 15.2 and automatically falls back to Lab A's 14.0
    del_res = client.delete(f"/api/reports/{rpt_b}")
    assert del_res.status_code == 200
    assert del_res.json()["observations_deleted"] == 1

    current_after_del = repo.fetch_all_observations()
    assert len(current_after_del) == 1
    assert current_after_del[0]["raw_value"] == "14.0"

    # Deleting unknown report returns 404
    assert client.delete("/api/reports/rpt_nonexistent").status_code == 404


def test_b8_unit_change_is_not_interval_drift_and_single_test_printout_preserves_not_in_latest(tmp_path: Path):
    client = TestClient(create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "b8.db"))))
    client.post("/api/demo/load-all")
    snap_before = client.get("/api/longitudinal").json()

    # Glucose 70-99 mg/dL vs 3.89-5.50 mmol/L (~70.09-99.10 mg/dL) must NOT be listed as interval drift
    drift_codes = {d["canonical_code"] for d in snap_before["interval_drift_events"]}
    assert "glucose_fasting" not in drift_codes
    assert {"potassium", "sgot_ast", "vitamin_d_25oh"}.issubset(drift_codes)

    not_in_latest_before = {x["canonical_code"] for x in snap_before["not_measured_in_latest"]}
    assert "vitamin_b12" in not_in_latest_before
    assert "hemoglobin" not in not_in_latest_before

    # Commit the single-test auto-approved row (Hemoglobin on 2026-09-15) from failure_ambiguous_report.pdf
    staged = client.post("/api/ingest/fixture/failure_ambiguous_report.pdf").json()
    res = client.post(f"/api/stages/{staged['stage_id']}/commit", json=CommitStageRequest().model_dump())
    assert res.status_code == 200

    snap_after = client.get("/api/longitudinal").json()
    not_in_latest_after = {x["canonical_code"] for x in snap_after["not_measured_in_latest"]}
    # Committing a 1-test printout must NOT flip 24 other assays to "not in latest"
    assert not_in_latest_after == not_in_latest_before


def test_b8_ancient_highs_followed_by_normals_are_not_persistent(tmp_path: Path):
    repo = LabLensRepository(tmp_path / "persist.db")
    dates_and_vals = [
        ("2019-01-01", "8.5"),  # high
        ("2019-06-01", "8.2"),  # high
        ("2020-01-01", "5.5"),  # normal
        ("2021-01-01", "5.4"),  # normal
        ("2022-01-01", "5.3"),  # normal
        ("2023-01-01", "5.2"),  # normal
    ]
    for idx, (dt, val) in enumerate(dates_and_vals):
        src = f"Kidney | Uric Acid | {val} | mg/dL | 3.5 - 7.2"
        rows = verify_extraction(
            RawReportExtraction(
                lab_name="Lab",
                collection_date=dt,
                observations=[
                    RawExtractedObservation(
                        raw_test_name="Uric Acid",
                        raw_value=val,
                        raw_unit="mg/dL",
                        raw_ref_interval="3.5 - 7.2",
                        evidence_snippet=src,
                        confidence=0.98,
                    )
                ],
            ),
            src,
        )
        st = StagedImportResponse(
            stage_id=f"stg_{idx}",
            filename=f"r{idx}.pdf",
            lab_name="Lab",
            package_name="P",
            collection_date=dt,
            status="pending_review",
            provider="mock",
            model="mock",
            redaction=RedactionSummary(),
            total_rows=1,
            auto_approved_count=1,
            needs_review_count=0,
            rows=rows,
        )
        repo.save_staged_import(st, src)
        repo.commit_stage(st, rows)

    snap = build_longitudinal_snapshot(repo)
    ua = snap.series[0]
    assert ua.out_of_range_count == 2
    assert ua.persistent_out_of_range is False
    assert snap.persistent_flags == []
