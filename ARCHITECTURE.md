# LabLens Architecture & Design Decisions

## 1. Core Design Principle: Narrow the LLM Blast Radius

In clinical data tracking, LLMs are excellent at **handling layout drift** across heterogeneous lab PDFs and **synthesizing readable doctor-visit summaries**, and dangerously unreliable at **numeric math, unit conversion, reference-interval comparison, and silent synonym merging**.

LabLens therefore enforces a strict split:

| Responsibility | Owner | Why |
|---|---|---|
| PDF text/table extraction & fail-closed validation | Deterministic (`pdfplumber`) | Never send 0-char scanned PDFs to an LLM. |
| Patient PII scrubbing | Deterministic (`pii_scrubber.py`) | Zero raw identifiers leave the machine. |
| Layout-agnostic row extraction + verbatim evidence | LLM (`providers.py` / `mock_provider.py`) | Survives lab template redesigns without brittle regex per vendor. |
| Assay mapping & anti-collision (`Free T3 ≠ Total T3`) | Deterministic (`assay_registry.json`) | Prevents silent cross-assay corruption. |
| Value-in-PDF verification | Deterministic (`verifier.py`) | Catches LLM digit hallucinations before staging. |
| Unit conversion & per-report interval evaluation | Deterministic (`intervals.py`) | Exact reproducible math; missing interval stays `unscored`. |
| Provenance merge (`full_report > trend_restatement`) | Deterministic (`repository.py`) | Partial trend columns never overwrite fuller historical reports. |
| Counterfactual interval-drift audit | Deterministic (`engine.py`) | Proves which historical flags *would* have falsely flipped under naive scoring. |
| Doctor-Prep Brief & Q&A prose | LLM (fed *only* verified JSON snapshot) | Produces concise clinician-ready summaries & questions. |
| Non-diagnostic refusal & citation verification | Deterministic (`qa_service.py`) | Defense-in-depth policy gate + post-gen check that every cited value exists in SQLite. |

---

## 2. Data Model (`backend/storage/repository.py`)

Four SQLite tables keep the system transparent and auditable:

1. **`reports`**: `(report_id, collection_date, lab_name, package_name, source_kind, filename, created_at)`
2. **`observations`**: Primary key `(collection_date, canonical_code)`
   - Stores **both** raw values (`raw_value`, `raw_unit`, `raw_ref_interval`) and canonical values (`canonical_value`, `canonical_unit`, `canonical_ref_low`, `canonical_ref_high`).
   - Stores `source_kind` (`full_report` rank 2 vs `trend_restatement` rank 1) so merges strictly preserve higher provenance.
   - Stores `evidence_snippet` and `source_page` for end-to-end auditability.
3. **`staged_imports`**: Persists every upload in `pending_review` before commit along with the redacted source text so human overrides in the HITL UI are **re-verified deterministically** prior to commit.
4. **`telemetry_events`**: Local structured observability log (`event_type`, `status`, `provider`, `model`, `latency_ms`, `prompt_tokens`, `completion_tokens`, `pii_redactions`, `warnings_count`, `detail_json`). Never stores raw PII.

---

## 3. Failure Modes & Behavior

| Failure Scenario | System Behavior | Verified By |
|---|---|---|
| Scanned image-only PDF (0 extractable chars) | Fails closed (`HTTP 422 UNREADABLE_SCANNED_PDF`), logs `failed_ingests` telemetry, 0 LLM tokens spent. | `E01`, `test_scanned_and_corrupted_pdfs_fail_closed` |
| Corrupted / non-PDF file | Fails closed (`HTTP 422 CORRUPTED_PDF`), logs telemetry. | `test_scanned_and_corrupted_pdfs_fail_closed` |
| Ambiguous assay name (`"T3"`) | Blocked from auto-approve (`AMBIGUOUS_ASSAY`), surfaces candidates `["free_t3", "total_t3"]` in HITL UI. | `E08`, `test_hitl_ambiguous_fixture_and_human_disambiguation` |
| Unrecognized unit (`"weird_u"`) or novel assay | Routed to HITL review (`UNKNOWN_UNIT` / `UNMAPPED_ASSAY`) with inline override or reject controls. | `E08` |
| LLM hallucinates a numeric value not in PDF | `verify_evidence_in_source` fails (`EVIDENCE_NOT_FOUND`), blocks auto-approve. | `test_evidence_verifier_catches_hallucinated_number` |
| Missing reference interval (`MCH: Not Printed`) | Marked `unscored` with explicit explanation; never invents cutoff from LLM memory. | `E07` |
| LLM returns invalid JSON | Adapter retries once with the Pydantic validation error appended, then fails explicitly (`HTTP 502 LLM_PROVIDER_ERROR`). | `providers.py` |
| User asks for medical diagnosis / dosage | Deterministic pre-check refuses (`refused=True`) before calling the LLM; provides clinician questions instead. | `E10` |
| User asks about biomarker omitted in latest package | Explicitly abstains (`abstained=True`) and cites the last measured date instead of confusing absence with zero. | `E11` |
| LLM cites a value or date not in SQLite | Post-generation `verify_citations()` marks citation `verified=False` and surfaces a `verification_warnings` banner. | `E12` |

---

## 4. Easy Live-Extension Seams (Module Map)

- **Add a biomarker or unit conversion:** `backend/domain/assay_registry.json`
- **Add a PII pattern (e.g., Aadhaar/SSN/MRN):** `backend/ingestion/pii_scrubber.py`
- **Add a new export endpoint (e.g., CSV / JSON doctor bundle):** `backend/main.py`
- **Adjust persistent-flag threshold or add delta/velocity alerts:** `backend/analytics/engine.py`
- **Swap SQLite for Postgres:** `backend/storage/repository.py`
