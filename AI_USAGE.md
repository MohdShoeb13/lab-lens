# AI_USAGE.md — How AI Was Used to Build, Verify, and Harden LabLens

This document records the tools, models, workflows, human-vs-AI ownership, failure catches, and verification checks behind **LabLens** (`Build at Damco Challenge — Track A`).

---

## 1. Tools & Models Used

| Role | Harness / Tool | Model(s) | Where Used |
|---|---|---|---|
| **Ideation, Architecture & Core Build** | Google Antigravity | `Gemini 4 Neon` (High / Medium) | `/grill-me` scoping, FastAPI backend, deterministic verifier, SQLite repository, golden eval harness, browser QA, and implementing review fixes. |
| **UI Research & Clinical-Glass Restyle** | Claude Code | `Claude Sonnet 5.5`, `Claude Opus 5.5` | Clinical dashboard UI research, Outfit typography, glass panels, hatched range bands, and lazy-loaded Three.js (`@react-three/fiber`) 3D sample rack (`7c73ef5`). |
| **Adversarial 4-Pass Code Review** | Independent AI Reviewer | Independent review session | Four full passes recorded in [REVIEW.md](./REVIEW.md) covering clinical invariants (`B1–B10`), security (`S1–S5`), reliability (`R1–R2`), accessibility (`A1–A9`), UI logic (`L1–L9`), and second/third-pass regressions (`N1–N15`). |
| **Live Runtime Extraction & Q&A** | OpenRouter API (inside LabLens) | `nvidia/nemotron-3.5-super-vl:free` + ordered fallback | Live 12/12 Golden Evaluation run ([evals/latest_report.md](./evals/latest_report.md)); default runtime remains zero-key `mock` mode. |

---

## 2. What Was Human-Directed vs. AI-Generated

### Human-Owned (Mohammad Shoeb)
- **Problem selection & real invariants:** Identified the 5 clinical data-integrity failures from tracking multi-year personal blood panels (per-report interval drift, `Free` vs `Total` hormone collisions, smart-report trend restatements overwriting full panels, un-ranged/censored values, and lab PDF PII).
- **Scoping & architecture boundaries (`/grill-me`):** Decided to enforce a strict deterministic core (no LLM in unit conversion, interval evaluation, provenance merge, or citation checking) and explicitly ruled *out* vector DBs, multi-agent orchestration, and unverified Vision OCR.
- **Quality bar & adversarial review loop:** Required live app verification before trusting claims, supplied OpenRouter credentials for live evals, and drove a **4-pass independent adversarial review** ([REVIEW.md](./REVIEW.md)) that uncovered critical clinical-safety bugs in the first AI implementation.

### AI-Generated (under Human Review)
- FastAPI endpoints, Pydantic v2 schemas, `pdfplumber` + regex PII scrubber, deterministic verifier/interval parser, SQLite migration/merge repository, React/TypeScript frontend + 3D sample rack, synthetic PDF generator, and 105 `pytest` tests.

---

## 3. Workflow & How Outputs Were Checked

1. **Interactive `/grill-me` Scoping ([Session 01](./docs/ai-sessions/01-ideation-architecture-and-initial-build.md)):** Locked down the 5 invariants, failure demos, and "what NOT to build" table before writing code.
2. **Vertical Build + Live Evals:** Built backend + frontend + synthetic fixtures, tested in zero-key `mock` mode (`11/11` initial tests), then ran the **12-case Golden Eval harness** live against OpenRouter (`12/12` pass in [evals/latest_report.md](./evals/latest_report.md)).
3. **4-Pass Adversarial Code Review ([REVIEW.md](./REVIEW.md) & [Session 02](./docs/ai-sessions/02-four-pass-adversarial-review-fixes.md)):** Treated the initial AI-built code as untrusted. Four review passes probed every invariant with concrete exploit inputs and expanded the suite from **11 → 105 tests**.
4. **Browser & Accessibility Verification:** Checked desktop (`1440×900`) and mobile (`375×812`) viewports, keyboard focus traps (`<dialog showModal()>`), ARIA live regions, and `0` console errors.

---

## 4. Concrete Cases Where AI Got It Wrong & Needed Correcting

AI-generated code looked clean and passed all 11 initial tests, yet failed real clinical/security edge cases until caught by adversarial review:

1. **Substring match marked `"Insufficient"` Vitamin D as `normal` (`B4`):** AI's graded-band matcher checked `"sufficient" in text`, matching `"insufficient"`. Fixed with boundary-aware matching and 20 regression tests (`tests/test_graded_bands.py`).
2. **UI silently bypassed the HITL review queue (`B1`):** The frontend sent every staged row as an `"override"`, auto-approving low-confidence extractions without human review. Fixed so `IngestTab.tsx` submits only rows the user explicitly acted on, and `apply_human_override` rejects `needs_review` overrides (`tests/test_review_queue.py`).
3. **Evidence verifier allowed cross-row swaps & wrong units (`B2`, `N1`, `N11`, `N12`):** Early verifier versions accepted multi-line snippets, any shared word (`"cholesterol"` matching `HDL` on an `LDL` line), or ignored units inside ranges (`3.9 - 5.6 mmol/L` scored against `mg/dL`). Tightened to require single-line matching, whole registered assay-name matching, and matching/convertible range units (`tests/test_n11_n12_fixes.py`).
4. **Citation checker ignored numbers in Q&A prose (`B3`, `N6`):** Early verifier accepted empty quotes and didn't verify prose numbers against the specific test cited. Hardened in `backend/analytics/qa_service.py` (`tests/test_citations.py`).
5. **Cross-origin `GET /api/brief` token spend & Vite port drift (`S2`, `N7`):** `GET /api/brief` could trigger LLM calls cross-origin, and non-5173 Vite ports broke saves. Converted to guarded `POST` with configurable `LABLENS_ALLOWED_ORIGINS` and `strictPort: true` (`tests/test_security_and_hardening.py`).

---

## 5. Verification Results (Current `main`)

- **Backend tests (`pytest -q`):** `105 passed` (zero API keys required).
- **Frontend build (`tsc -b` + `vite build`):** Passes cleanly with zero TypeScript errors.
- **Golden Evals (`evals/latest_report.md`):** `12/12` passing live on OpenRouter (`nvidia/nemotron-3.5-super-vl:free`).

---

## 6. Map of Mandatory AI Deliverables in This Repository

*(Note on transparency: `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.agents/`, `.mcp.json`, and `docs/ai-sessions/` were exported/added cleanly on Dec 18 from the developer's global Antigravity/Claude Code environment with secrets and local user paths redacted; the original 5 build commits `93179b6..7c73ef5` were preserved un-squashed without rewriting history.)*

1. **Instruction / context files:** [AGENTS.md](./AGENTS.md), [CLAUDE.md](./CLAUDE.md)
2. **Assistant config & skills:** [.claude/settings.json](./.claude/settings.json), [.agents/README.md](./.agents/README.md) (`grilling`, `code-review`, `tdd` skills)
3. **MCP servers & tool integrations:** [.mcp.json](./.mcp.json)
4. **Exported prompt / session histories:** [docs/ai-sessions/](./docs/ai-sessions/README.md) + full 4-pass review log in [REVIEW.md](./REVIEW.md)
5. **AI usage summary:** `AI_USAGE.md` (this file)
6. **Real, un-squashed commit history:** `git log` preserves all original commits (`93179b6..7c73ef5`), the 4-pass review hardening commit, and this AI-deliverables commit with `Co-Authored-By:` trailers.
