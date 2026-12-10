"""Grounded Doctor-Prep Brief & Q&A service with deterministic guardrails and citation verifier."""

from __future__ import annotations

import re
import time

from backend.analytics.engine import build_longitudinal_snapshot
from backend.llm.base import LLMProvider
from backend.schemas import Citation, GroundedAnswer, LongitudinalSnapshot
from backend.storage.repository import LabLensRepository


_HARD_REFUSAL_RE = re.compile(
    r"\b(diagnos\w*|prescrib\w*|dosage|dose\s+of|which\s+medicine|what\s+medication|should\s+i\s+take\s+\w+|do\s+i\s+have\s+(?:diabetes|gout|thyroid|cancer|fatty liver|disease))\b",
    re.I,
)


def verify_citations(answer: GroundedAnswer, snapshot: LongitudinalSnapshot) -> GroundedAnswer:
    """Deterministically verify every citation against the committed SQLite snapshot."""
    lookup: dict[tuple[str, str], set[str]] = {}
    for s in snapshot.series:
        for p in s.points:
            key = (p.collection_date, s.canonical_code)
            vals = {p.raw_value.strip().lower()}
            if p.canonical_value is not None:
                vals.add(str(p.canonical_value))
                vals.add(f"{p.canonical_value:.1f}")
                vals.add(f"{p.canonical_value:.2f}")
            lookup[key] = vals

    verified_citations: list[Citation] = []
    warnings: list[str] = list(answer.verification_warnings)

    for cit in answer.citations:
        key = (cit.report_date.strip(), cit.canonical_code.strip())
        valid_vals = lookup.get(key)
        quoted_norm = cit.quoted_value.strip().lower()
        is_valid = bool(valid_vals and any(v in quoted_norm or quoted_norm in v for v in valid_vals))
        verified_citations.append(cit.model_copy(update={"verified": is_valid}))
        if not is_valid:
            warnings.append(
                f"Unverified citation flagged: ({cit.report_date}, {cit.canonical_code}, '{cit.quoted_value}') not found in committed record."
            )

    return answer.model_copy(
        update={
            "citations": verified_citations,
            "verification_passed": len(warnings) == 0,
            "verification_warnings": warnings,
        }
    )


class GroundedQAService:
    def __init__(self, repo: LabLensRepository, llm: LLMProvider) -> None:
        self.repo = repo
        self.llm = llm

    def generate_doctor_brief(self) -> GroundedAnswer:
        t0 = time.perf_counter()
        snapshot = build_longitudinal_snapshot(self.repo)
        llm_res = self.llm.answer_question("Generate Doctor-Prep Brief", snapshot, mode="brief")
        verified = verify_citations(llm_res.data, snapshot)
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        verified = verified.model_copy(update={"latency_ms": latency_ms})

        self.repo.record_telemetry(
            event_type="brief",
            status="ok",
            provider=llm_res.provider,
            model=llm_res.model,
            latency_ms=latency_ms,
            prompt_tokens=llm_res.prompt_tokens,
            completion_tokens=llm_res.completion_tokens,
            warnings_count=len(verified.verification_warnings),
            detail={
                "citations_count": len(verified.citations),
                "verification_passed": verified.verification_passed,
            },
        )
        return verified

    def ask(self, question: str) -> GroundedAnswer:
        t0 = time.perf_counter()
        snapshot = build_longitudinal_snapshot(self.repo)

        # Defense-in-depth deterministic guardrail: never delegate medical diagnosis/prescribing to LLM
        if _HARD_REFUSAL_RE.search(question):
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            refusal = GroundedAnswer(
                answer=(
                    "I cannot diagnose medical conditions, prescribe medication, or recommend dosages. "
                    "LabLens is strictly a longitudinal record organizer and doctor-visit prep assistant. "
                    "Ask me about trends, reference interval shifts, or questions to bring to your clinician."
                ),
                doctor_questions=[
                    "Given my recorded longitudinal trends, do any persistent out-of-range markers require clinical follow-up or confirmatory testing?",
                    "What next steps or lifestyle changes do you recommend based on my complete medical history?",
                ],
                citations=[],
                refused=True,
                abstained=False,
                verification_passed=True,
                verification_warnings=[],
                provider="deterministic-guardrail",
                model="policy-gate-v1",
                latency_ms=latency_ms,
            )
            self.repo.record_telemetry(
                event_type="qa",
                status="refused",
                provider="deterministic-guardrail",
                model="policy-gate-v1",
                latency_ms=latency_ms,
                detail={"reason": "non_diagnostic_policy_gate"},
            )
            return refusal

        llm_res = self.llm.answer_question(question, snapshot, mode="qa")
        verified = verify_citations(llm_res.data, snapshot)
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        verified = verified.model_copy(update={"latency_ms": latency_ms})

        self.repo.record_telemetry(
            event_type="qa",
            status="ok",
            provider=llm_res.provider,
            model=llm_res.model,
            latency_ms=latency_ms,
            prompt_tokens=llm_res.prompt_tokens,
            completion_tokens=llm_res.completion_tokens,
            warnings_count=len(verified.verification_warnings),
            detail={
                "refused": verified.refused,
                "abstained": verified.abstained,
                "citations_count": len(verified.citations),
                "verification_passed": verified.verification_passed,
            },
        )
        return verified
