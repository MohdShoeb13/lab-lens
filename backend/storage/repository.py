"""SQLite repository enforcing LabLens longitudinal invariants:

1. Per-report reference intervals stored directly on each observation row.
2. Provenance-aware merge on (collection_date, canonical_code):
     full_report (rank 2) > trend_restatement (rank 1)
   A trend-column restatement NEVER overwrites an existing full_report observation,
   and NEVER deletes other assays already recorded for that date.
3. All staged imports and structured telemetry events persisted locally.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.schemas import (
    CommitSummary,
    RedactionSummary,
    StagedImportResponse,
    StagedObservation,
    TelemetrySummary,
)


PROVENANCE_RANK: dict[str, int] = {
    "trend_restatement": 1,
    "full_report": 2,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LabLensRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS reports (
                    report_id TEXT PRIMARY KEY,
                    collection_date TEXT NOT NULL,
                    lab_name TEXT NOT NULL,
                    package_name TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS observations (
                    collection_date TEXT NOT NULL,
                    canonical_code TEXT NOT NULL,
                    report_id TEXT NOT NULL,
                    lab_name TEXT NOT NULL,
                    package_name TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    raw_test_name TEXT NOT NULL,
                    raw_value TEXT NOT NULL,
                    canonical_value REAL,
                    raw_unit TEXT NOT NULL,
                    canonical_unit TEXT NOT NULL,
                    unit_converted INTEGER NOT NULL DEFAULT 0,
                    raw_ref_interval TEXT,
                    canonical_ref_low REAL,
                    canonical_ref_high REAL,
                    flag_status TEXT NOT NULL,
                    flag_reason TEXT NOT NULL,
                    evidence_snippet TEXT NOT NULL,
                    source_page INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (collection_date, canonical_code),
                    FOREIGN KEY (report_id) REFERENCES reports(report_id)
                );

                CREATE TABLE IF NOT EXISTS staged_imports (
                    stage_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    lab_name TEXT NOT NULL,
                    package_name TEXT NOT NULL,
                    collection_date TEXT NOT NULL,
                    status TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    redaction_json TEXT NOT NULL,
                    redacted_text TEXT NOT NULL,
                    rows_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telemetry_events (
                    event_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    pii_redactions INTEGER NOT NULL DEFAULT 0,
                    warnings_count INTEGER NOT NULL DEFAULT 0,
                    detail_json TEXT NOT NULL
                );
                """
            )

    # --- Staged Imports ---

    def save_staged_import(
        self,
        stage: StagedImportResponse,
        redacted_text: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO staged_imports (
                    stage_id, filename, lab_name, package_name, collection_date,
                    status, provider, model, redaction_json, redacted_text, rows_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stage.stage_id,
                    stage.filename,
                    stage.lab_name,
                    stage.package_name,
                    stage.collection_date,
                    stage.status,
                    stage.provider,
                    stage.model,
                    stage.redaction.model_dump_json(),
                    redacted_text,
                    json.dumps([r.model_dump(mode="json") for r in stage.rows]),
                    _utc_now(),
                ),
            )

    def get_staged_import(self, stage_id: str) -> tuple[StagedImportResponse, str] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM staged_imports WHERE stage_id = ?", (stage_id,)
            ).fetchone()
            if not row:
                return None
            rows = [StagedObservation.model_validate(item) for item in json.loads(row["rows_json"])]
            redaction = RedactionSummary.model_validate_json(row["redaction_json"])
            stage = StagedImportResponse(
                stage_id=row["stage_id"],
                filename=row["filename"],
                lab_name=row["lab_name"],
                package_name=row["package_name"],
                collection_date=row["collection_date"],
                status=row["status"],
                provider=row["provider"],
                model=row["model"],
                redaction=redaction,
                total_rows=len(rows),
                auto_approved_count=sum(1 for r in rows if r.decision == "approved"),
                needs_review_count=sum(1 for r in rows if r.decision == "needs_review"),
                rows=rows,
            )
            return stage, row["redacted_text"]

    def list_staged_imports(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT stage_id, filename, lab_name, package_name, collection_date, status, provider, created_at, rows_json "
                "FROM staged_imports ORDER BY created_at DESC"
            ).fetchall()
            out = []
            for r in rows:
                parsed_rows = json.loads(r["rows_json"])
                out.append(
                    {
                        "stage_id": r["stage_id"],
                        "filename": r["filename"],
                        "lab_name": r["lab_name"],
                        "package_name": r["package_name"],
                        "collection_date": r["collection_date"],
                        "status": r["status"],
                        "provider": r["provider"],
                        "created_at": r["created_at"],
                        "total_rows": len(parsed_rows),
                        "needs_review_count": sum(1 for x in parsed_rows if x.get("decision") == "needs_review"),
                    }
                )
            return out

    # --- Provenance-Aware Commit ---

    def commit_stage(
        self,
        stage: StagedImportResponse,
        updated_rows: list[StagedObservation],
    ) -> CommitSummary:
        inserted = 0
        upgraded = 0
        preserved = 0
        skipped = 0
        reports_upserted: list[str] = []

        # Group approved rows by (observation_date, source_kind) so trend backfills create distinct provenance records
        report_id_map: dict[tuple[str, str], str] = {}

        with self._connect() as conn:
            for obs in updated_rows:
                if obs.decision != "approved" or not obs.canonical_code:
                    skipped += 1
                    continue

                key = (obs.observation_date, obs.source_kind)
                if key not in report_id_map:
                    rid = f"rpt_{obs.observation_date.replace('-', '')}_{obs.source_kind[:4]}_{uuid.uuid4().hex[:6]}"
                    pkg = (
                        stage.package_name
                        if obs.source_kind == "full_report"
                        else f"Trend restatement from {stage.collection_date} ({stage.package_name})"
                    )
                    conn.execute(
                        """
                        INSERT INTO reports (report_id, collection_date, lab_name, package_name, source_kind, filename, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (rid, obs.observation_date, stage.lab_name, pkg, obs.source_kind, stage.filename, _utc_now()),
                    )
                    report_id_map[key] = rid
                    reports_upserted.append(rid)

                report_id = report_id_map[key]
                existing = conn.execute(
                    "SELECT source_kind FROM observations WHERE collection_date = ? AND canonical_code = ?",
                    (obs.observation_date, obs.canonical_code),
                ).fetchone()

                if existing is None:
                    self._upsert_observation(conn, report_id, stage, obs)
                    inserted += 1
                else:
                    existing_rank = PROVENANCE_RANK.get(existing["source_kind"], 0)
                    incoming_rank = PROVENANCE_RANK.get(obs.source_kind, 0)
                    if incoming_rank >= existing_rank:
                        self._upsert_observation(conn, report_id, stage, obs)
                        upgraded += 1
                    else:
                        # INVARIANT: Never let a narrower trend_restatement overwrite a full_report!
                        preserved += 1

            conn.execute(
                "UPDATE staged_imports SET status = 'committed', rows_json = ? WHERE stage_id = ?",
                (json.dumps([r.model_dump(mode="json") for r in updated_rows]), stage.stage_id),
            )

        return CommitSummary(
            stage_id=stage.stage_id,
            reports_upserted=reports_upserted,
            observations_inserted=inserted,
            observations_upgraded=upgraded,
            observations_preserved_from_overwrite=preserved,
            observations_skipped=skipped,
        )

    def _upsert_observation(
        self,
        conn: sqlite3.Connection,
        report_id: str,
        stage: StagedImportResponse,
        obs: StagedObservation,
    ) -> None:
        pkg = (
            stage.package_name
            if obs.source_kind == "full_report"
            else f"Trend column ({stage.collection_date})"
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO observations (
                collection_date, canonical_code, report_id, lab_name, package_name,
                source_kind, display_name, category, raw_test_name, raw_value,
                canonical_value, raw_unit, canonical_unit, unit_converted,
                raw_ref_interval, canonical_ref_low, canonical_ref_high,
                flag_status, flag_reason, evidence_snippet, source_page, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                obs.observation_date,
                obs.canonical_code,
                report_id,
                stage.lab_name,
                pkg,
                obs.source_kind,
                obs.display_name or obs.raw_test_name,
                obs.category or "Uncategorized",
                obs.raw_test_name,
                obs.raw_value,
                obs.canonical_value,
                obs.raw_unit,
                obs.canonical_unit,
                1 if obs.unit_converted else 0,
                obs.raw_ref_interval,
                obs.canonical_ref_low,
                obs.canonical_ref_high,
                obs.flag_status,
                obs.flag_reason,
                obs.evidence_snippet,
                obs.source_page,
                _utc_now(),
            ),
        )

    # --- Queries ---

    def fetch_all_observations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM observations ORDER BY collection_date ASC, category ASC, display_name ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def fetch_all_reports(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reports ORDER BY collection_date ASC, created_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_all_data(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                DELETE FROM observations;
                DELETE FROM reports;
                DELETE FROM staged_imports;
                DELETE FROM telemetry_events;
                """
            )

    # --- Telemetry ---

    def record_telemetry(
        self,
        event_type: str,
        status: str,
        provider: str,
        model: str,
        latency_ms: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        pii_redactions: int = 0,
        warnings_count: int = 0,
        detail: dict[str, Any] | None = None,
    ) -> str:
        eid = f"evt_{uuid.uuid4().hex[:10]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_events (
                    event_id, timestamp, event_type, status, provider, model,
                    latency_ms, prompt_tokens, completion_tokens, pii_redactions,
                    warnings_count, detail_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eid,
                    _utc_now(),
                    event_type,
                    status,
                    provider,
                    model,
                    latency_ms,
                    prompt_tokens,
                    completion_tokens,
                    pii_redactions,
                    warnings_count,
                    json.dumps(detail or {}),
                ),
            )
        return eid

    def get_telemetry_summary(self, limit: int = 30) -> TelemetrySummary:
        with self._connect() as conn:
            agg = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_events,
                    COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                    COALESCE(SUM(prompt_tokens), 0) AS total_prompt_tokens,
                    COALESCE(SUM(completion_tokens), 0) AS total_completion_tokens,
                    COALESCE(SUM(pii_redactions), 0) AS total_pii_redactions,
                    COALESCE(SUM(CASE WHEN event_type = 'ingest' AND status = 'error' THEN 1 ELSE 0 END), 0) AS failed_ingests,
                    COALESCE(SUM(warnings_count), 0) AS verification_warnings_count
                FROM telemetry_events
                """
            ).fetchone()
            recent_rows = conn.execute(
                "SELECT * FROM telemetry_events ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()

        recent = []
        for r in recent_rows:
            item = dict(r)
            item["detail"] = json.loads(item.pop("detail_json"))
            recent.append(item)

        return TelemetrySummary(
            total_events=int(agg["total_events"]),
            avg_latency_ms=round(float(agg["avg_latency_ms"]), 1),
            total_prompt_tokens=int(agg["total_prompt_tokens"]),
            total_completion_tokens=int(agg["total_completion_tokens"]),
            total_pii_redactions=int(agg["total_pii_redactions"]),
            failed_ingests=int(agg["failed_ingests"]),
            verification_warnings_count=int(agg["verification_warnings_count"]),
            recent_events=recent,
        )
