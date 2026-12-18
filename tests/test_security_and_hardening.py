"""Tests for security, privacy, reliability, and observability fixes (S1, S2, S3, S4, R1, R2)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.analytics.engine import build_longitudinal_snapshot
from backend.config import Settings
from backend.ingestion.pii_scrubber import scrub_pii
from backend.llm.providers import (
    AnthropicProvider,
    GeminiProvider,
    LLMProviderError,
    OpenAIProvider,
    _build_qa_user_prompt,
)
from backend.main import _JsonLogFormatter, create_app


def test_s1_gemini_sends_key_in_header_never_query_param_and_httpx_is_quiet(monkeypatch: pytest.MonkeyPatch):
    captured: dict = {}

    def fake_post(self, url, headers=None, params=None, json=None, timeout=None, **kwargs):  # noqa: A002
        captured["url"] = url
        captured["headers"] = headers or {}
        captured["params"] = params
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"lab_name":"Apex","package_name":"Basic","collection_date":"2026-01-01","observations":[]}'
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    prov = GeminiProvider(api_key="SECRET_GEMINI_KEY", model="gemini-2.5-flash")
    prov.extract_report("redacted")

    assert "SECRET_GEMINI_KEY" not in captured["url"]
    assert captured["params"] is None
    assert captured["headers"].get("x-goog-api-key") == "SECRET_GEMINI_KEY"
    assert logging.getLogger("httpx").level >= logging.WARNING


def test_s2_cross_origin_simple_post_to_reset_is_blocked(tmp_path: Path):
    client = TestClient(create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "s2.db"))))

    # Hostile site sending no-cors POST /api/reset -> has Origin header, no X-LabLens
    res = client.post("/api/reset", headers={"Origin": "https://evil.example"})
    assert res.status_code == 403
    assert res.json()["detail"]["code"] == "FORBIDDEN_ORIGIN"

    # Even allowed origin without custom X-LabLens header is rejected
    res2 = client.post("/api/reset", headers={"Origin": "http://localhost:5173"})
    assert res2.status_code == 403

    # Allowed origin with X-LabLens: 1 succeeds
    res3 = client.post("/api/reset", headers={"Origin": "http://localhost:5173", "X-LabLens": "1"})
    assert res3.status_code == 200


def test_s3_filenames_do_not_leak_into_telemetry_or_llm_prompt(tmp_path: Path):
    client = TestClient(create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "s3.db"))))
    fixture_bytes = (Path(__file__).resolve().parent.parent / "fixtures" / "pdfs" / "2024_01_apex_comprehensive.pdf").read_bytes()

    patient_filename = "Aarav_Mehta_Secret_CBC.pdf"
    r = client.post(
        "/api/ingest/upload",
        files={"file": (patient_filename, fixture_bytes, "application/pdf")},
    )
    assert r.status_code == 200
    stage_id = r.json()["stage_id"]
    c = client.post(f"/api/stages/{stage_id}/commit", json={"overrides": []})
    assert c.status_code == 200

    # Telemetry must not contain raw patient filename
    telem = client.get("/api/telemetry").json()
    telem_blob = json.dumps(telem)
    assert "Aarav_Mehta" not in telem_blob
    assert patient_filename not in telem_blob

    # QA prompt sent to cloud LLM must not contain filename or evidence snippets
    snap = build_longitudinal_snapshot(client.app.state.repo)
    prompt = _build_qa_user_prompt("How is my Hemoglobin?", snap, mode="qa")
    assert "Aarav_Mehta" not in prompt
    assert patient_filename not in prompt
    assert "evidence_snippet" not in prompt


def test_s4_pii_scrubber_handles_diverse_header_formats_and_international_phones():
    probe = (
        "Name: Aarav Mehta | Pt. Name : Riya Shah | Date of Birth: 14/03/1994 | "
        "UHID: 88231 | Mob: +1 (415) 555-0134 | Address: 12 MG Road, Pune | Age/Sex: 32Y / Male\n"
        "Collection Date: 2026-07-30\n"
        "Category | Test Name | Result | Unit | Reference Interval\n"
        "CBC | Hemoglobin | 15.4 | g/dL | 13.0 - 17.0\n"
    )
    redacted, summary = scrub_pii(probe)
    for leaked in ("Aarav Mehta", "Riya Shah", "14/03/1994", "88231", "415", "555-0134", "12 MG Road, Pune", "32Y / Male"):
        assert leaked not in redacted, f"PII leaked: {leaked}"
    # Clinical content and Collection Date must survive untouched
    assert "Collection Date: 2026-07-30" in redacted
    assert "Hemoglobin | 15.4 | g/dL | 13.0 - 17.0" in redacted
    assert "Test Name" in redacted
    assert summary.total_redactions >= 6


def test_r2_anthropic_detects_max_tokens_truncation_and_uses_higher_extraction_limit(monkeypatch: pytest.MonkeyPatch):
    seen_max_tokens: list[int] = []

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):  # noqa: A002
        seen_max_tokens.append(json["max_tokens"])
        return httpx.Response(
            200,
            json={
                "stop_reason": "max_tokens",
                "content": [{"text": '{"lab_name":"Apex"'}],
                "usage": {"input_tokens": 100, "output_tokens": 8192},
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    prov = AnthropicProvider(api_key="test-key")
    with pytest.raises(LLMProviderError, match="truncated"):
        prov.extract_report("long redacted report")
    assert seen_max_tokens == [8192]


def test_r2_openai_retries_on_429_and_respects_overall_deadline(monkeypatch: pytest.MonkeyPatch):
    calls = {"n": 0}

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):  # noqa: A002
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"lab_name":"Apex","package_name":"Basic","collection_date":"2026-01-01","observations":[]}'
                        }
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    prov = OpenAIProvider(api_key="test-key")
    prov.retry_base_delay = 0.0
    res = prov.extract_report("redacted")
    assert calls["n"] == 2
    assert res.data.lab_name == "Apex"

    # Zero deadline immediately fails before making requests
    prov_expired = OpenAIProvider(api_key="test-key", overall_timeout_seconds=0.0)
    with pytest.raises(LLMProviderError, match="deadline"):
        prov_expired.extract_report("redacted")


def test_observability_json_formatter_escapes_quotes_and_commit_latency_nonzero(tmp_path: Path):
    fmt = _JsonLogFormatter()
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='HTTP Request: GET "http://example" "200 OK"',
        args=(),
        exc_info=None,
    )
    parsed = json.loads(fmt.format(rec))
    assert '"200 OK"' in parsed["msg"]

    client = TestClient(create_app(Settings(llm_provider="mock", lablens_db_path=str(tmp_path / "obs.db"))))
    client.post("/api/demo/load-all")
    telem = client.get("/api/telemetry").json()
    commit_events = [e for e in telem["recent_events"] if e["event_type"] == "commit"]
    assert len(commit_events) == 3
    assert all(e["latency_ms"] >= 1 for e in commit_events)
