"""End-to-end ingestion orchestrator: PDF -> PII Scrub -> LLM Extract -> Deterministic Verify -> Stage."""

from __future__ import annotations

import logging
import time
import uuid

from backend.domain.registry import AssayRegistry, get_registry
from backend.domain.verifier import apply_human_override, verify_extraction
from backend.ingestion.pdf_reader import PDFExtractionError, extract_pdf_bytes
from backend.ingestion.pii_scrubber import scrub_pii
from backend.llm.base import LLMProvider
from backend.schemas import (
    CommitStageRequest,
    CommitSummary,
    StagedImportResponse,
)
from backend.storage.repository import LabLensRepository


logger = logging.getLogger("lablens.pipeline")


class IngestionPipeline:
    def __init__(
        self,
        repo: LabLensRepository,
        llm: LLMProvider,
        registry: AssayRegistry | None = None,
    ) -> None:
        self.repo = repo
        self.llm = llm
        self.registry = registry or get_registry()

    def stage_pdf(self, pdf_bytes: bytes, filename: str) -> StagedImportResponse:
        t0 = time.perf_counter()
        try:
            pdf_doc = extract_pdf_bytes(pdf_bytes, filename)
        except PDFExtractionError as exc:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            self.repo.record_telemetry(
                event_type="ingest",
                status="error",
                provider=self.llm.name,
                model=self.llm.model,
                latency_ms=latency_ms,
                warnings_count=1,
                detail={"filename": filename, "error_code": exc.code, "message": exc.message},
            )
            logger.warning("PDF extraction failed closed: %s (%s)", filename, exc.code)
            raise

        redacted_text, redaction = scrub_pii(pdf_doc.combined_text)
        llm_res = self.llm.extract_report(redacted_text)
        verified_rows = verify_extraction(
            extraction=llm_res.data,
            source_text=redacted_text,
            registry=self.registry,
        )

        auto_approved = sum(1 for r in verified_rows if r.decision == "approved")
        needs_review = sum(1 for r in verified_rows if r.decision == "needs_review")

        stage = StagedImportResponse(
            stage_id=f"stg_{uuid.uuid4().hex[:10]}",
            filename=filename,
            lab_name=llm_res.data.lab_name,
            package_name=llm_res.data.package_name,
            collection_date=llm_res.data.collection_date,
            status="pending_review",
            provider=llm_res.provider,
            model=llm_res.model,
            redaction=redaction,
            total_rows=len(verified_rows),
            auto_approved_count=auto_approved,
            needs_review_count=needs_review,
            rows=verified_rows,
        )
        self.repo.save_staged_import(stage, redacted_text=redacted_text)

        total_latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        self.repo.record_telemetry(
            event_type="ingest",
            status="ok",
            provider=llm_res.provider,
            model=llm_res.model,
            latency_ms=total_latency_ms,
            prompt_tokens=llm_res.prompt_tokens,
            completion_tokens=llm_res.completion_tokens,
            pii_redactions=redaction.total_redactions,
            warnings_count=needs_review,
            detail={
                "stage_id": stage.stage_id,
                "filename": filename,
                "collection_date": stage.collection_date,
                "total_rows": stage.total_rows,
                "auto_approved": auto_approved,
                "needs_review": needs_review,
                "pii_fields": redaction.fields_redacted,
            },
        )
        return stage

    def commit_staged_import(self, stage_id: str, request: CommitStageRequest) -> CommitSummary:
        fetched = self.repo.get_staged_import(stage_id)
        if not fetched:
            raise KeyError(f"Staged import '{stage_id}' not found.")
        stage, redacted_text = fetched

        override_map = {ov.row_id: ov for ov in request.overrides}
        final_rows = []
        for row in stage.rows:
            if row.row_id in override_map:
                final_rows.append(
                    apply_human_override(
                        existing=row,
                        override=override_map[row.row_id],
                        report_collection_date=stage.collection_date,
                        source_text=redacted_text,
                        registry=self.registry,
                    )
                )
            else:
                final_rows.append(row)

        summary = self.repo.commit_stage(stage, final_rows)
        self.repo.record_telemetry(
            event_type="commit",
            status="ok",
            provider=stage.provider,
            model=stage.model,
            detail=summary.model_dump(mode="json"),
        )
        return summary
