"""FastAPI application for LabLens."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.analytics.engine import build_longitudinal_snapshot
from backend.analytics.qa_service import GroundedQAService
from backend.config import Settings, get_settings
from backend.domain.registry import get_registry
from backend.ingestion.pdf_reader import PDFExtractionError
from backend.ingestion.pipeline import CommitValidationError, IngestionPipeline
from backend.llm.providers import LLMProviderError, get_llm_provider
from backend.schemas import (
    CommitStageRequest,
    CommitSummary,
    GroundedAnswer,
    LongitudinalSnapshot,
    QARequest,
    StagedImportResponse,
    TelemetrySummary,
)
from backend.storage.repository import LabLensRepository


FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "pdfs"
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 64 * 1024
ALLOWED_ORIGINS = {
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
}


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        return json.dumps(payload, ensure_ascii=False)


def _configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_JsonLogFormatter())
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.setFormatter(_JsonLogFormatter())
    root.setLevel(logging.INFO)
    # Never log full outbound HTTP URLs at INFO (defense-in-depth against credential leaks)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


_configure_logging()


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    repo = LabLensRepository(cfg.db_path)
    llm = get_llm_provider(cfg)
    registry = get_registry()
    pipeline = IngestionPipeline(repo=repo, llm=llm, registry=registry)
    qa_service = GroundedQAService(repo=repo, llm=llm)

    app = FastAPI(
        title="LabLens API",
        version="1.0.0",
        description="Longitudinal Medical Lab Report Intelligence with Deterministic Invariants & Grounded AI Q&A",
    )

    allowed_origins = cfg.allowed_origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-LabLens"],
    )

    @app.middleware("http")
    async def guard_cross_origin_mutations(request: Request, call_next):
        """Block cross-origin simple requests (e.g. fetch(..., {mode: 'no-cors'})) to mutating/costly routes."""
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin is not None:
                if origin not in allowed_origins or request.headers.get("x-lablens") != "1":
                    return JSONResponse(
                        status_code=403,
                        content={
                            "detail": {
                                "code": "FORBIDDEN_ORIGIN",
                                "message": "Cross-origin state-changing request rejected.",
                            }
                        },
                    )
        return await call_next(request)

    # Attach services on app.state for easy test inspection
    app.state.repo = repo
    app.state.pipeline = pipeline
    app.state.qa_service = qa_service

    @app.get("/api/health")
    def health() -> dict:
        reports = repo.fetch_all_reports()
        obs = repo.fetch_all_observations()
        return {
            "status": "ok",
            "provider": llm.name,
            "model": llm.model,
            "registry_version": registry.version,
            "reports_count": len(reports),
            "observations_count": len(obs),
        }

    @app.get("/api/registry")
    def list_registry() -> list[dict]:
        return [
            {
                "code": a.code,
                "display_name": a.display_name,
                "category": a.category,
                "canonical_unit": a.canonical_unit,
                "value_kind": a.value_kind,
                "anti_collision_group": a.anti_collision_group,
                "supported_units": sorted(a.unit_conversions.keys()),
            }
            for a in registry.all_assays()
        ]

    @app.get("/api/fixtures")
    def list_fixtures() -> list[dict]:
        if not FIXTURES_DIR.exists():
            return []
        descriptions = {
            "2024_01_apex_comprehensive.pdf": "Jan 2024 — Layout A, Free T3/T4, graded Vit D, un-ranged MCH, <10.00 Lp(a)",
            "2024_10_apex_smart.pdf": "Oct 2024 — Layout A, Potassium 5.2 (normal on 3.5-5.5), flat Vit D 20-100, Urine Blood 1+",
            "2026_07_metrolab_gold.pdf": "Jul 2026 — Layout B redesign, Total T3/T4, revised intervals, Glucose mmol/L, Trends column",
            "failure_ambiguous_report.pdf": "Failure Demo (HITL) — Ambiguous 'T3', unknown unit 'weird_u', unmapped 'Serum Zymogen-X'",
            "failure_scanned_no_text.pdf": "Failure Demo (Fail Closed) — Image-only scanned PDF with 0 extractable characters",
        }
        items = []
        for p in sorted(FIXTURES_DIR.glob("*.pdf")):
            items.append(
                {
                    "filename": p.name,
                    "size_bytes": p.stat().st_size,
                    "description": descriptions.get(p.name, "Synthetic lab report fixture"),
                    "is_failure_fixture": p.name.startswith("failure_"),
                }
            )
        return items

    @app.post("/api/ingest/upload", response_model=StagedImportResponse)
    async def upload_pdf(request: Request, file: UploadFile = File(...)) -> StagedImportResponse:
        filename = file.filename or "uploaded_report.pdf"
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=400,
                detail={"code": "INVALID_FILE_TYPE", "message": "Only .pdf lab reports are accepted."},
            )
        content_len_hdr = request.headers.get("content-length")
        if content_len_hdr and content_len_hdr.isdigit() and int(content_len_hdr) > MAX_UPLOAD_BYTES + 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail={"code": "FILE_TOO_LARGE", "message": "PDF exceeds 15 MB limit."},
            )
        chunks: list[bytes] = []
        total_size = 0
        while True:
            chunk = await file.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail={"code": "FILE_TOO_LARGE", "message": "PDF exceeds 15 MB limit."},
                )
            chunks.append(chunk)
        content = b"".join(chunks)
        try:
            return await run_in_threadpool(pipeline.stage_pdf, content, filename)
        except PDFExtractionError as exc:
            raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message}) from exc
        except LLMProviderError as exc:
            raise HTTPException(status_code=502, detail={"code": "LLM_PROVIDER_ERROR", "message": str(exc)}) from exc

    @app.post("/api/ingest/fixture/{filename}", response_model=StagedImportResponse)
    def stage_fixture(filename: str) -> StagedImportResponse:
        # Strict single-segment path guard against path traversal
        safe_name = Path(filename).name
        if safe_name != filename or not safe_name.endswith(".pdf"):
            raise HTTPException(status_code=400, detail={"code": "INVALID_FILENAME", "message": "Invalid fixture name."})
        target = FIXTURES_DIR / safe_name
        if not target.exists():
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Fixture '{safe_name}' not found."})
        try:
            return pipeline.stage_pdf(target.read_bytes(), filename=safe_name)
        except PDFExtractionError as exc:
            raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message}) from exc
        except LLMProviderError as exc:
            raise HTTPException(status_code=502, detail={"code": "LLM_PROVIDER_ERROR", "message": str(exc)}) from exc

    @app.post("/api/demo/load-all")
    def load_all_demo_reports() -> dict:
        """Stage and commit the 3 chronological synthetic reports cleanly for instant exploration."""
        ordered = [
            "2024_01_apex_comprehensive.pdf",
            "2024_10_apex_smart.pdf",
            "2026_07_metrolab_gold.pdf",
        ]
        summaries = []
        for fname in ordered:
            target = FIXTURES_DIR / fname
            if not target.exists():
                raise HTTPException(status_code=404, detail={"code": "MISSING_FIXTURE", "message": f"Run fixture generator for {fname}"})
            staged = pipeline.stage_pdf(target.read_bytes(), filename=fname)
            committed = pipeline.commit_staged_import(staged.stage_id, CommitStageRequest())
            summaries.append({"filename": fname, **committed.model_dump(mode="json")})
        return {"loaded": summaries}

    @app.get("/api/stages")
    def list_stages() -> list[dict]:
        return repo.list_staged_imports()

    @app.get("/api/stages/{stage_id}", response_model=StagedImportResponse)
    def get_stage(stage_id: str) -> StagedImportResponse:
        fetched = repo.get_staged_import(stage_id)
        if not fetched:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Staged import not found."})
        return fetched[0]

    @app.post("/api/stages/{stage_id}/commit", response_model=CommitSummary)
    def commit_stage(stage_id: str, request: CommitStageRequest) -> CommitSummary:
        try:
            return pipeline.commit_staged_import(stage_id, request)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": str(exc)}) from exc
        except CommitValidationError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc

    @app.get("/api/longitudinal", response_model=LongitudinalSnapshot)
    def get_longitudinal() -> LongitudinalSnapshot:
        return build_longitudinal_snapshot(repo, registry=registry)

    @app.post("/api/brief", response_model=GroundedAnswer)
    def get_doctor_brief() -> GroundedAnswer:
        try:
            return qa_service.generate_doctor_brief()
        except LLMProviderError as exc:
            raise HTTPException(status_code=502, detail={"code": "LLM_PROVIDER_ERROR", "message": str(exc)}) from exc

    @app.post("/api/qa", response_model=GroundedAnswer)
    def ask_qa(req: QARequest) -> GroundedAnswer:
        try:
            return qa_service.ask(req.question)
        except LLMProviderError as exc:
            raise HTTPException(status_code=502, detail={"code": "LLM_PROVIDER_ERROR", "message": str(exc)}) from exc

    @app.get("/api/telemetry", response_model=TelemetrySummary)
    def get_telemetry() -> TelemetrySummary:
        return repo.get_telemetry_summary()

    @app.delete("/api/reports/{report_id}")
    def delete_report(report_id: str) -> dict:
        deleted_obs = repo.delete_report(report_id)
        if deleted_obs is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": f"Report '{report_id}' not found."},
            )
        return {"status": "deleted", "report_id": report_id, "observations_deleted": deleted_obs}

    @app.post("/api/reset")
    def reset_database() -> dict:
        repo.clear_all_data()
        return {"status": "reset"}

    return app


app = create_app()
