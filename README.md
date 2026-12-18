# LabLens — Longitudinal Medical Lab Report Intelligence

> **Build at Damco Challenge — Track A (Engineers)**
> A privacy-first, deterministic-core + grounded-AI system for tracking multi-year medical lab reports without silently corrupting clinical history.

---

## The Real Problem

Tracking blood panels across multiple years and diagnostic labs sounds like a weekend script (*"extract PDF → call LLM → plot chart"*). In practice, naive pipelines silently corrupt personal health records on **five real-world invariants** I repeatedly hit maintaining multi-year panels:

1. **Reference intervals belong to a *report*, not globally to a test.** Even the same lab quietly revises reference ranges across years (e.g., Potassium `3.5–5.5` in 2024 → `3.5–5.1` in 2026; SGOT `0–34` → `0–33.9`). Judging 2024's Potassium of `5.2 mmol/L` against 2026's band retroactively flips a normal result to `HIGH`.
2. **Assay collisions corrupt trends.** `Free T3 / Free T4` and `Total T3 / Total T4` are completely different clinical assays with incompatible units and scales. Naive synonym merging collapses them into one broken chart.
3. **Partial trend-column restatements destroy full history.** Modern "Smart Reports" include a *Trends (Last 3 Tests)* column restating prior dates with a narrower biomarker subset. Overwriting an earlier full report on import silently deletes biomarkers like Vitamin D or B12.
4. **Censored, qualitative & un-ranged results.** Real reports contain `<10.00`, `1+`, `Negative`, SI-vs-conventional unit differences (`mmol/L` vs `mg/dL`), and tests printed *without* a reference interval (e.g., `MCH`). An LLM must never invent clinical cutoffs from pretraining memory.
5. **Layout drift + PII sensitivity.** Pure regex parsers break whenever a lab redesigns its PDF template, while dumping raw lab PDFs into cloud LLMs leaks patient names, phone numbers, DOBs, and accession IDs.

---

## Architecture Overview

LabLens draws a strict boundary between **probabilistic LLM tasks** (layout-agnostic extraction & grounded narrative synthesis) and **deterministic code** (PII scrubbing, assay resolution, unit conversion, interval scoring, provenance merging, citation verification, and safety guardrails).

```text
PDF Upload ──► pdfplumber (fails closed on scanned/corrupt PDF -> HTTP 422)
           ──► Deterministic Pre-LLM PII Scrubber (strips Name, Phone, Email, DOB, Doctor, Accession)
           ──► Thin LLM Adapter (OpenRouter | OpenAI | Gemini | Anthropic | zero-key Mock)
                 └─ Strict Pydantic v2 schema + verbatim PDF evidence_snippet + confidence
           ──► Deterministic Verifier & Normalizer (ZERO LLM)
                 ├─ Canonical Assay Registry + Anti-Collision Rules (Free T3 != Total T3; "T3" -> HITL)
                 ├─ Verbatim Value-in-PDF Check (catches hallucinated numbers)
                 ├─ Explicit Unit Converter (e.g., Glucose mmol/L -> mg/dL, scaling report interval identically)
                 └─ Per-Report Reference Interval Evaluator (range, <=, >=, graded scales, qualitative, missing -> unscored)
           ──► Staged Import + HITL Review Queue
                 ├─ Clean verified rows pre-approved; flagged rows surfaced with PDF snippet & inline fix controls
                 └─ 1-Click Provenance-Aware Merge Commit (full_report > trend_restatement) ──► SQLite
           ──► Deterministic Longitudinal Analytics Engine
                 └─ Persistent flags, counterfactual interval-drift audit, assay splits, "not measured in latest"
           ──► React/TS UI + Grounded Doctor-Prep Brief & Q&A
                 ├─ Post-generation citation verifier + first-layer keyword refusal guardrail
                 └─ Local SQLite System Health & Telemetry Tab (latency, tokens, PII redactions, fail-closed errors)
```

See [ARCHITECTURE.md](./ARCHITECTURE.md) for detailed design decisions, tradeoffs, failure modes, and what was deliberately **not** built.

---

## Quick Start (Zero API Keys Required)

LabLens defaults to `LLM_PROVIDER=mock`, a deterministic table-parsing & grounded-synthesis adapter so reviewers can run the entire app, tests, and golden eval suite immediately with **zero external credentials**.

### 1. Backend (Python 3.11+)
```powershell
git clone https://github.com/MohdShoeb13/lab-lens.git
cd lab-lens
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# Generate the 5 synthetic lab report PDFs (0% real PII)
.\.venv\Scripts\python fixtures/generate_synthetic_pdfs.py

# Start FastAPI on http://127.0.0.1:8000
.\.venv\Scripts\uvicorn backend.main:app --reload
```

### 2. Frontend (Node 20+)
```powershell
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173**:
1. Click **1-Click Load All 3 Reports** to ingest and commit Jan 2024 → Oct 2024 → Jul 2026 synthetic reports.
2. Explore **Longitudinal Trends** (see Potassium & SGOT *False Flip Prevented* interval-drift audits, `Free T3 ≠ Total T3` split, SI `mmol/L → mg/dL` conversion, and `Not Measured in Latest`).
3. Return to **Ingest & HITL Review** and click the two **Failure Demo** fixtures:
   - `failure_ambiguous_report.pdf` → triggers HITL disambiguation (`T3`, `weird_u`, `Serum Zymogen-X`).
   - `failure_scanned_no_text.pdf` → fails closed (`UNREADABLE_SCANNED_PDF`) with zero wasted tokens.
4. Open **Doctor-Prep & Q&A** to run the 1-Click Brief and the 3 guardrail demo prompts (interval drift, 2026 B12 abstention, non-diagnostic refusal).
5. Inspect **System Health** for live latencies, token usage, PII redaction counts, and fail-closed telemetry.

### Using a Live LLM Provider (OpenRouter Free Tier / OpenAI / Gemini / Anthropic)
Copy `.env.example` to `.env` and set your preferred provider. LabLens includes an **OpenRouter** adapter with ordered free-model fallback on `429`/`5xx`/timeouts:
```env
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_MODEL=nvidia/nemotron-3.5-super-vl:free
OPENROUTER_FALLBACK_MODELS=google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free,recursive/flint-v1.1:free,openrouter/free
```
*(Also supports `LLM_PROVIDER=openai` with `OPENAI_API_KEY`, `LLM_PROVIDER=gemini` with `GEMINI_API_KEY`, and `LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY`.)*

---

## Verification: Unit Tests & Golden Eval Harness

```powershell
# Run fast unit + verifier + security + API integration suite (105 tests, ~6s, zero API keys)
.\.venv\Scripts\python -m pytest -v

# Run 12-case Golden Evaluation Harness and regenerate evals/latest_report.md
.\.venv\Scripts\python -m evals.run_evals
```

Latest golden eval results are recorded in [evals/latest_report.md](./evals/latest_report.md) (**12/12 passing** across fail-closed PDFs, PII scrubbing, provenance-aware merge, interval drift, assay anti-collision, unit conversion, HITL routing, citation verification, refusal, and abstention).

---

## Tradeoffs & What I Deliberately Did NOT Build

| Skipped Component | Why I Did Not Build It | What Would Change My Mind |
|---|---|---|
| **Vector DB / Embeddings** | One person's lab history is ~50–200 structured rows. Deterministic SQL + canonical assay taxonomy gives 100% recall and zero chunking/semantic-drift bugs. | Multi-thousand-page clinical notes / unstructured radiology prose alongside structured labs. |
| **Multi-Agent Framework** | A bounded linear pipeline with deterministic verification is faster, cheaper, debuggable, and testable in `pytest` without orchestration overhead. | Multi-step autonomous external EHR/FHIR API retrieval requiring dynamic planning. |
| **Vision OCR Pipeline** | Image-only scanned PDFs fail closed (`UNREADABLE_SCANNED_PDF`) rather than risking silent OCR digit swaps (`5.2` → `8.2`) without bbox verification. | Adding a dedicated Vision-OCR stage with bounding-box crop overlays in the HITL review UI. |
| **Multi-Tenant Auth / Billing** | Local-first single-user SQLite posture keeps sensitive health data on-device with zero external DB setup for reviewers. | Deploying as a hosted multi-patient clinic app (swap `LabLensRepository` to Postgres + OAuth/RLS). |

---

## Known Limitations / What's Broken & Next Steps

1. **Scanned/photographed lab slips fail closed** instead of running Vision OCR — deliberate safety choice for v1; next step is Vision extraction paired with cropped image thumbnails in the HITL queue.
2. **Regex PII scrubbing is heuristic** — covers labeled fields (Patient Name, Phone, Email, DOB, Doctor, Accession ID) cleanly on structured headers, but free-form narrative notes could contain unlabeled names (next step: local NER pass like Presidio/spaCy).
3. **Graded reference ranges** currently parse `;`-delimited bands; multi-line tabular graded legends (e.g., separate risk tables on page 4) would need multi-block table linking.
4. **SQLite single-writer storage** — clean for local single-user use; repository layer is isolated in `backend/storage/repository.py` for straightforward Postgres migration.

---

## AI-Assisted Engineering & Review Trail

- **AI Usage Summary:** [AI_USAGE.md](./AI_USAGE.md) — tools/models used, human vs. AI ownership, concrete AI bugs caught, and verification results.
- **4-Pass Adversarial Code Review:** [REVIEW.md](./REVIEW.md) — full audit (`B1–B10`, `S1–S5`, `N1–N15`) expanding tests from `11` → `105`.
- **Agent Instructions & Configs:** [AGENTS.md](./AGENTS.md), [CLAUDE.md](./CLAUDE.md), [.claude/settings.json](./.claude/settings.json), [.agents/README.md](./.agents/README.md), [.mcp.json](./.mcp.json).
- **Redacted Session Histories:** [docs/ai-sessions/](./docs/ai-sessions/README.md).
