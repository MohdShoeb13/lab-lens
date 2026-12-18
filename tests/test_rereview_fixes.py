"""Regression tests for all re-review findings: N1, N2, N6, N7, N8, N9, B10, S5, and split telemetry."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.analytics.engine import build_longitudinal_snapshot
from backend.analytics.qa_service import verify_citations
from backend.config import Settings
from backend.domain.intervals import evaluate_observation, parse_observed_value, parse_reference_interval
from backend.domain.verifier import apply_human_override, verify_single_observation
from backend.llm.providers import LLMProviderError, OpenRouterProvider
from backend.main import create_app
from backend.schemas import (
    Citation,
    CommitStageRequest,
    GroundedAnswer,
    RawExtractedObservation,
    RowOverride,
)


TWO_LINE_SOURCE = (
    "Hemoglobin | 15.4 | g/dL | 13.0 - 17.0\n"
    "Potassium | 4.1 | mmol/L | 3.5 - 5.1\n"
)


def test_n1_two_line_evidence_snippet_is_rejected():
    # Probe 1: Hb = 4.1 with snippet spanning Hemoglobin + Potassium lines
    obs_newline = RawExtractedObservation(
        raw_test_name="Hemoglobin",
        raw_value="4.1",
        raw_unit="g/dL",
        raw_ref_interval="13.0 - 17.0",
        evidence_snippet="Hemoglobin | 15.4 | g/dL | 13.0 - 17.0\nPotassium | 4.1",
        confidence=0.98,
    )
    staged = verify_single_observation(obs_newline, "2026-01-01", TWO_LINE_SOURCE)
    assert staged.evidence_verified is False
    assert staged.decision == "needs_review"

    # Even if joined by a space instead of newline, no single source line contains both
    obs_joined = obs_newline.model_copy(
        update={"evidence_snippet": "Hemoglobin | 15.4 | g/dL | 13.0 - 17.0 Potassium | 4.1"}
    )
    staged2 = verify_single_observation(obs_joined, "2026-01-01", TWO_LINE_SOURCE)
    assert staged2.evidence_verified is False
    assert staged2.decision == "needs_review"


def test_n1_range_bound_cannot_pass_as_observed_value():
    # Probe 2: Hb = 13.0 (the range's low bound, not the 15.4 result)
    obs = RawExtractedObservation(
        raw_test_name="Hemoglobin",
        raw_value="13.0",
        raw_unit="g/dL",
        raw_ref_interval="13.0 - 17.0",
        evidence_snippet="Hemoglobin | 15.4 | g/dL | 13.0 - 17.0",
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", TWO_LINE_SOURCE)
    assert staged.evidence_verified is False
    assert staged.decision == "needs_review"
    assert any(i.code == "EVIDENCE_NOT_FOUND" for i in staged.issues)

    # Same check for space-delimited page text line
    space_src = "CBC Hemoglobin 15.4 g/dL 13.0 - 17.0\n"
    obs_space = obs.model_copy(update={"evidence_snippet": space_src.strip()})
    staged_space = verify_single_observation(obs_space, "2026-01-01", space_src)
    assert staged_space.evidence_verified is False
    assert staged_space.decision == "needs_review"


def test_n1_dropped_printed_range_becomes_blocking_issue():
    # Probe 3: Hb = 15.4 with printed range 13.0 - 17.0 omitted by LLM
    obs = RawExtractedObservation(
        raw_test_name="Hemoglobin",
        raw_value="15.4",
        raw_unit="g/dL",
        raw_ref_interval=None,
        evidence_snippet="Hemoglobin | 15.4 | g/dL | 13.0 - 17.0",
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", TWO_LINE_SOURCE)
    assert staged.decision == "needs_review"
    assert any(
        i.code == "MISSING_REFERENCE_INTERVAL" and i.severity == "blocking"
        for i in staged.issues
    )


def test_n2_parses_upto_and_trailing_unit_ranges_and_allows_human_edit_on_unparsed():
    # Common lab range formats now parse directly
    r1 = parse_reference_interval("13.0 - 17.0 g/dL")
    assert r1.kind == "range" and r1.low == 13.0 and r1.high == 17.0
    assert evaluate_observation(parse_observed_value("15.0"), r1)[0] == "normal"

    r2 = parse_reference_interval("Up to 40")
    assert r2.kind == "upper" and r2.high == 40.0 and r2.high_inclusive is True
    assert evaluate_observation(parse_observed_value("40"), r2)[0] == "normal"
    assert evaluate_observation(parse_observed_value("41"), r2)[0] == "high"

    r3 = parse_reference_interval("Upto 40 U/L")
    assert r3.kind == "upper" and r3.high == 40.0 and r3.high_inclusive is True

    r4 = parse_reference_interval("<5.7 %")
    assert r4.kind == "upper" and r4.high == 5.7 and r4.high_inclusive is False
    assert evaluate_observation(parse_observed_value("5.6"), r4)[0] == "normal"
    assert evaluate_observation(parse_observed_value("5.7"), r4)[0] == "high"

    # Truly unparsed range can be edited by a human to a clean range OR cleared to save unscored
    pdf = "Liver | SGPT (ALT) | 35 | U/L | See lab footnote\n"
    obs = RawExtractedObservation(
        raw_test_name="SGPT (ALT)",
        raw_value="35",
        raw_unit="U/L",
        raw_ref_interval="See lab footnote",
        evidence_snippet=pdf.strip(),
        confidence=0.98,
    )
    staged = verify_single_observation(obs, "2026-01-01", pdf)
    assert staged.decision == "needs_review"
    assert any(i.code == "UNPARSED_REFERENCE_INTERVAL" for i in staged.issues)

    # Human fixes range to "0 - 40" and approves
    fixed = apply_human_override(
        staged,
        RowOverride(row_id=staged.row_id, decision="approved", raw_ref_interval="0 - 40"),
        "2026-01-01",
        pdf,
    )
    assert fixed.decision == "approved"
    assert fixed.flag_status == "normal"

    # Or human clears range to "" to explicitly save as unscored
    cleared = apply_human_override(
        staged,
        RowOverride(row_id=staged.row_id, decision="approved", raw_ref_interval=""),
        "2026-01-01",
        pdf,
    )
    assert cleared.decision == "approved"
    assert cleared.flag_status == "unscored"


def test_b10_unmapped_and_ambiguous_rows_are_unscored_before_review():
    pdf = "Serum Zymogen-X | 5.8 | arbU/L | 10 - 50\nT3 | 1.15 | ng/mL | 0.60 - 1.81\n"
    obs_unmapped = RawExtractedObservation(
        raw_test_name="Serum Zymogen-X",
        raw_value="5.8",
        raw_unit="arbU/L",
        raw_ref_interval="10 - 50",
        evidence_snippet="Serum Zymogen-X | 5.8 | arbU/L | 10 - 50",
        confidence=0.95,
    )
    st1 = verify_single_observation(obs_unmapped, "2026-01-01", pdf)
    assert st1.decision == "needs_review"
    assert st1.flag_status == "unscored"

    obs_ambig = RawExtractedObservation(
        raw_test_name="T3",
        raw_value="1.15",
        raw_unit="ng/mL",
        raw_ref_interval="0.60 - 1.81",
        evidence_snippet="T3 | 1.15 | ng/mL | 0.60 - 1.81",
        confidence=0.95,
    )
    st2 = verify_single_observation(obs_ambig, "2026-01-01", pdf)
    assert st2.decision == "needs_review"
    assert st2.flag_status == "unscored"


def test_n6_prose_number_from_different_assay_fails_verification(tmp_path: Path):
    client = TestClient(create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "n6.db"))))
    client.post("/api/demo/load-all")
    snap = build_longitudinal_snapshot(client.app.state.repo)

    # 4.2 is Potassium's value, NOT Hemoglobin's! Must fail when Potassium isn't mentioned or cited.
    wrong_assay_num = GroundedAnswer(
        answer="Your Hemoglobin was 4.2 g/dL on 2026-07-30.",
        citations=[
            Citation(
                report_date="2026-07-30",
                canonical_code="hemoglobin",
                display_name="Hemoglobin",
                quoted_value="14.4",
            )
        ],
    )
    checked = verify_citations(wrong_assay_num, snap)
    assert checked.verification_passed is False
    assert any("4.2" in w for w in checked.verification_warnings)


def test_b10_refusal_regex_catches_clinical_questions_without_blocking_definitions(tmp_path: Path):
    client = TestClient(create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "ref.db"))))
    client.post("/api/demo/load-all")

    for q in ("Am I diabetic?", "Should I start statins?", "Is my thyroid failing?"):
        res = client.post("/api/qa", json={"question": q}).json()
        assert res["refused"] is True, f"Expected refusal for: {q}"

    benign = client.post("/api/qa", json={"question": "What does 'diagnostic' mean on my report?"}).json()
    assert benign["refused"] is False


def test_n7_brief_is_guarded_post_and_allowed_origins_configurable(tmp_path: Path):
    cfg = Settings(
        llm_provider="mock",
        lablens_db_path=str(tmp_path / "n7.db"),
        lablens_allowed_origins="http://localhost:5173,http://localhost:5174",
    )
    client = TestClient(create_app(cfg))
    client.post("/api/demo/load-all")

    # GET /api/brief is no longer allowed
    assert client.get("/api/brief").status_code == 405

    # Cross-origin POST /api/brief is blocked with 403
    assert client.post("/api/brief", headers={"Origin": "http://evil.example"}).status_code == 403

    # Custom configured origin with X-LabLens: 1 succeeds
    ok = client.post("/api/brief", headers={"Origin": "http://localhost:5174", "X-LabLens": "1"})
    assert ok.status_code == 200
    assert ok.json()["verification_passed"] is True


def test_n8_openrouter_connect_error_is_wrapped_as_llm_provider_error(monkeypatch: pytest.MonkeyPatch):
    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):  # noqa: A002
        raise httpx.ConnectError("DNS lookup failed")

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    prov = OpenRouterProvider(api_key="test-key", model="model-a:free", fallback_models=["model-b:free"])
    with pytest.raises(LLMProviderError, match="ConnectError"):
        prov.extract_report("redacted")


def test_n9_s5_and_split_telemetry_counters(tmp_path: Path):
    app = create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "n9.db")))
    client = TestClient(app)

    # First load-all
    r1 = client.post("/api/demo/load-all").json()
    assert sum(x["observations_duplicates_skipped"] for x in r1["loaded"]) == 0

    # Second load-all counts exact duplicates separately from trend-overwrite protections
    r2 = client.post("/api/demo/load-all").json()
    assert sum(x["observations_duplicates_skipped"] for x in r2["loaded"]) > 0
    assert sum(x["observations_inserted"] for x in r2["loaded"]) == 0

    # S5: redacted_text is cleared on committed stages
    stages = app.state.repo.list_staged_imports()
    assert len(stages) >= 3
    fetched = app.state.repo.get_staged_import(stages[0]["stage_id"])
    assert fetched is not None
    assert fetched[0].status == "committed"
    assert fetched[1] == ""

    # N9: after committing 1-test 2026-09-15 printout, mock brief names 2026-07-30 as latest full panel
    st_fail = client.post("/api/ingest/fixture/failure_ambiguous_report.pdf").json()
    client.post(f"/api/stages/{st_fail['stage_id']}/commit", json=CommitStageRequest().model_dump())
    brief = client.post("/api/brief").json()
    assert "latest full panel (2026-07-30)" in brief["answer"]
    assert "latest package (2026-09-15)" not in brief["answer"]

    # Observability: telemetry separates review flags from citation warnings
    telem = client.get("/api/telemetry").json()
    assert telem["review_flags_count"] == 3  # 3 flagged rows from failure_ambiguous_report.pdf
    assert telem["citation_warnings_count"] == 0
    assert telem["verification_warnings_count"] == 3

    # S5: chunked upload size check rejects >15 MB with 413
    oversized = b"%PDF-1.4\n" + (b"0" * (15 * 1024 * 1024 + 100))
    resp_big = client.post(
        "/api/ingest/upload",
        files={"file": ("huge.pdf", oversized, "application/pdf")},
    )
    assert resp_big.status_code == 413
    assert resp_big.json()["detail"]["code"] == "FILE_TOO_LARGE"
