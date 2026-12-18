# Exported AI Prompt & Session Histories

This directory contains redacted prompt/session exports for the key stages of building and hardening **LabLens** (`Build at Damco — Track A`).

| File | Stage | Harness & Model(s) | Highlights |
|---|---|---|---|
| [01-ideation-architecture-and-initial-build.md](./01-ideation-architecture-and-initial-build.md) | Ideation, Architecture & Build (2026-12-10) | Google Antigravity (`Gemini 4 Neon`) | `/grill-me` scoping around 5 real lab-report invariants, FastAPI + React + SQLite build, live OpenRouter `12/12` Golden Evals, browser QA. |
| [02-four-pass-adversarial-review-fixes.md](./02-four-pass-adversarial-review-fixes.md) | Adversarial Review Fixes (2026-12-11) | Google Antigravity (`Gemini 4 Neon High`) | Working through clinical-safety, verifier, security, and accessibility findings (`B1–B10`, `S1–S5`, `A1–A9`, `L1–L9`, `N1–N12`) documented in [REVIEW.md](../../REVIEW.md). |
| [03-ui-design-research.md](./03-ui-design-research.md) | UI Design Direction (2026-12-10) | Claude Code (`Claude Sonnet 5.5`) | Clinical palette, typography, and lab-report dashboard UI research preceding commit `7c73ef5` (3D sample rack & clinical-glass restyle by `Claude Opus 5.5`). |

## Adversarial Review Artifact

The full 1,166-line, 4-pass adversarial code review—including concrete exploit probes, before/after measurements, and sign-off conditions—is preserved at [REVIEW.md](../../REVIEW.md).

## Redaction Policy

API keys, bearer tokens, local OS home directory paths (`C:\Users\...`), personal email addresses, and phone numbers have been scrubbed from all exported transcripts.
