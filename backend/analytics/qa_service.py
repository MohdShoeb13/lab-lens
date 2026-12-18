"""Grounded Doctor-Prep Brief & Q&A service with deterministic guardrails and citation verifier."""

from __future__ import annotations

import re
import time

from backend.analytics.engine import build_longitudinal_snapshot
from backend.llm.base import LLMProvider
from backend.schemas import Citation, GroundedAnswer, LongitudinalSnapshot
from backend.storage.repository import LabLensRepository


# First-layer heuristic policy gate; the LLM system prompt provides the broader second layer.
_DEFINITIONAL_QUESTION_RE = re.compile(
    r"^\s*(?:what\s+does|what\s+is\s+the\s+meaning\s+of|define)\s+['\"]?(?:diagnostic|diagnosis|prescrib\w*|dosage)['\"]?\s*(?:mean)?",
    re.I,
)
_HARD_REFUSAL_RE = re.compile(
    r"\b("
    r"diagnos(?:e|ing|is)|"
    r"prescrib\w*|dosage|dose\s+of|"
    r"which\s+medicine|what\s+medication|"
    r"should\s+i\s+(?:take|start|stop|increase|decrease)\s+\w+|"
    r"do\s+i\s+(?:have|need)\s+(?:diabetes|gout|thyroid|cancer|fatty\s+liver|disease|statins?|metformin|medication|medicine|treatment)|"
    r"am\s+i\s+(?:diabetic|prediabetic|hypothyroid|hyperthyroid|anemic|sick|ill)|"
    r"is\s+my\s+(?:thyroid|liver|kidney|heart|pancreas)\s+(?:failing|damaged|diseased)"
    r")\b",
    re.I,
)


def _is_refusal_question(question: str) -> bool:
    if _DEFINITIONAL_QUESTION_RE.search(question):
        return False
    return _HARD_REFUSAL_RE.search(question) is not None


_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_ASSAY_NAME_NUM_RE = re.compile(r"\b(?:25-OH|HbA1c|A1c|B12|T3|T4)\b", re.I)
_LIST_PREFIX_RE = re.compile(r"(?m)^\s*\d+\.\s+")
_PROSE_NUM_RE = re.compile(r"(?<![A-Za-z0-9._])(\d+(?:\.\d+)?)(?![A-Za-z0-9_]|\.\d)")


def _parse_numeric_str(text: str) -> float | None:
    cleaned = text.strip().lstrip("<>≤≥= ").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def _strip_optional_unit(quoted: str, units: set[str]) -> str:
    q = " ".join(quoted.strip().lower().split())
    for u in sorted(units, key=len, reverse=True):
        if u and q.endswith(f" {u}"):
            return q[: -(len(u) + 1)].strip()
    return q


def _citation_matches(quoted_value: str, valid_strings: set[str], valid_floats: set[float], units: set[str]) -> bool:
    quoted_norm = " ".join(quoted_value.strip().lower().split())
    if not quoted_norm:
        return False
    if quoted_norm in valid_strings:
        return True
    stripped = _strip_optional_unit(quoted_norm, units)
    if stripped in valid_strings:
        return True
    # Exact numeric comparison (only if the entire stripped quote is a single value/comparator+number)
    if re.fullmatch(r"(?:<=|>=|<|>|≤|≥)?\s*[+-]?\d+(?:\.\d+)?", stripped):
        q_num = _parse_numeric_str(stripped)
        if q_num is not None and any(abs(q_num - vf) <= 0.011 for vf in valid_floats):
            # If the stored value is censored (starts with < or >), require the comparator if present
            has_comp = any(s.startswith(("<", ">", "≤", "≥")) for s in valid_strings)
            if not has_comp or stripped.startswith(("<", ">", "≤", "≥")):
                return True
    return False


_STRUCTURAL_COUNT_RE = re.compile(
    r"\b(\d+)\s+(?:dates?|reports?|panels?|tests?|markers?|assays?|changes?|events?|results?|times?)\b",
    re.I,
)
_RATIO_COUNT_RE = re.compile(r"\b(\d+)\s*/\s*(\d+)\b")


def _series_mentioned_in_prose(prose_lower: str, snapshot: LongitudinalSnapshot) -> set[str]:
    """Identify canonical codes of assays explicitly named in the answer prose."""
    mentioned: set[str] = set()
    for s in snapshot.series:
        candidates = [
            s.display_name.lower(),
            s.canonical_code.replace("_", " ").lower(),
        ]
        # Include concise common names without parentheses/dashes (e.g. "Vitamin D", "SGOT", "SGPT", "HbA1c")
        base_name = re.sub(r"\s*\([^)]*\)", "", s.display_name).replace("—", "-").strip().lower()
        if len(base_name) >= 3:
            candidates.append(base_name)
        for paren in re.findall(r"\(([^)]+)\)", s.display_name):
            if len(paren.strip()) >= 2:
                candidates.append(paren.strip().lower())
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(c)}(?![a-z0-9])", prose_lower)
            for c in candidates
            if c
        ):
            mentioned.add(s.canonical_code)
    return mentioned


def _collect_scoped_grounding(
    snapshot: LongitudinalSnapshot,
    relevant_codes: set[str],
) -> tuple[set[str], set[float], set[int], set[tuple[int, int]]]:
    """Collect valid dates, measurement/range numbers scoped to relevant assays, and structural counts."""
    valid_dates: set[str] = set(snapshot.report_dates)
    valid_nums: set[float] = set()
    for d in valid_dates:
        try:
            valid_nums.add(float(d[:4]))
        except ValueError:
            pass

    structural_counts: set[int] = {
        len(snapshot.report_dates),
        len(snapshot.reports),
        len(snapshot.series),
        len(snapshot.persistent_flags),
        len(snapshot.interval_drift_events),
        len(snapshot.not_measured_in_latest),
        len(snapshot.unscored_observations),
        len(snapshot.assay_splits_preserved),
    }
    valid_ratios: set[tuple[int, int]] = set()

    for s in snapshot.series:
        for p in s.points:
            valid_dates.add(p.collection_date)
        if s.canonical_code not in relevant_codes:
            continue
        structural_counts.add(s.out_of_range_count)
        structural_counts.add(s.measured_count)
        valid_ratios.add((s.out_of_range_count, s.measured_count))
        for p in s.points:
            raw_num = _parse_numeric_str(p.raw_value)
            if raw_num is not None:
                valid_nums.add(raw_num)
            if p.canonical_value is not None:
                valid_nums.add(float(p.canonical_value))
                valid_nums.add(round(float(p.canonical_value), 1))
                valid_nums.add(round(float(p.canonical_value), 2))
            if p.canonical_ref_low is not None:
                valid_nums.add(float(p.canonical_ref_low))
            if p.canonical_ref_high is not None:
                valid_nums.add(float(p.canonical_ref_high))
            if p.raw_ref_interval:
                for m in re.findall(r"\d+(?:\.\d+)?", p.raw_ref_interval):
                    try:
                        valid_nums.add(float(m))
                    except ValueError:
                        pass
    return valid_dates, valid_nums, structural_counts, valid_ratios


def verify_citations(answer: GroundedAnswer, snapshot: LongitudinalSnapshot) -> GroundedAnswer:
    """Deterministically verify every citation AND every number/date in prose against the committed snapshot."""
    lookup: dict[tuple[str, str], tuple[set[str], set[float], set[str]]] = {}
    for s in snapshot.series:
        for p in s.points:
            key = (p.collection_date, s.canonical_code)
            vals_str: set[str] = {" ".join(p.raw_value.strip().lower().split())}
            vals_flt: set[float] = set()
            units: set[str] = {u.strip().lower() for u in (p.raw_unit, p.canonical_unit) if u.strip()}
            raw_num = _parse_numeric_str(p.raw_value)
            if raw_num is not None:
                vals_flt.add(raw_num)
            if p.canonical_value is not None:
                vals_flt.add(float(p.canonical_value))
                vals_str.add(str(p.canonical_value))
                vals_str.add(f"{p.canonical_value:.1f}")
                vals_str.add(f"{p.canonical_value:.2f}")
            lookup[key] = (vals_str, vals_flt, units)

    verified_citations: list[Citation] = []
    warnings: list[str] = list(answer.verification_warnings)
    flagged_citation_nums: set[float] = set()

    for cit in answer.citations:
        key = (cit.report_date.strip(), cit.canonical_code.strip())
        entry = lookup.get(key)
        is_valid = bool(entry and _citation_matches(cit.quoted_value, *entry))
        verified_citations.append(cit.model_copy(update={"verified": is_valid}))
        if not is_valid:
            q_num = _parse_numeric_str(cit.quoted_value)
            if q_num is not None:
                flagged_citation_nums.add(q_num)
            warnings.append(
                f"Unverified citation flagged: ({cit.report_date}, {cit.canonical_code}, '{cit.quoted_value}') not found in committed record."
            )

    # Verify dates and standalone numbers in prose scoped to the cited/mentioned assays
    if not answer.refused:
        prose = answer.answer or ""
        cited_codes = {c.canonical_code.strip() for c in verified_citations if c.verified}
        mentioned_codes = _series_mentioned_in_prose(prose.lower(), snapshot)
        relevant_codes = cited_codes | mentioned_codes
        valid_dates, valid_nums, structural_counts, valid_ratios = _collect_scoped_grounding(
            snapshot, relevant_codes
        )

        prose_dates = _ISO_DATE_RE.findall(prose)
        for dt in prose_dates:
            if dt not in valid_dates:
                warnings.append(
                    f"Unverified date '{dt}' in answer prose does not match any committed report date."
                )

        # Strip already-checked ISO dates, list prefixes ("1. "), and known assay name tokens ("25-OH", "B12", "T3", "T4", "HbA1c")
        prose_clean = _ISO_DATE_RE.sub(" ", prose)
        prose_clean = _ASSAY_NAME_NUM_RE.sub(" ", prose_clean)
        prose_clean = _LIST_PREFIX_RE.sub("", prose_clean)

        # Strip validated structural counts ("3 dates", "2/3") so they aren't confused with clinical values
        def _strip_valid_ratio(m: re.Match[str]) -> str:
            a, b = int(m.group(1)), int(m.group(2))
            return " " if (a, b) in valid_ratios else m.group(0)

        def _strip_valid_struct(m: re.Match[str]) -> str:
            return " " if int(m.group(1)) in structural_counts else m.group(0)

        prose_clean = _RATIO_COUNT_RE.sub(_strip_valid_ratio, prose_clean)
        prose_clean = _STRUCTURAL_COUNT_RE.sub(_strip_valid_struct, prose_clean)

        # Also remove qualitative "+" grades like "1+" or "2+" if recorded as raw_value on relevant assays
        qual_vals = {
            p.raw_value.strip().lower()
            for s in snapshot.series
            if s.canonical_code in relevant_codes
            for p in s.points
            if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", p.raw_value.strip())
        }
        for qv in qual_vals:
            if qv and any(ch.isdigit() for ch in qv):
                prose_clean = re.sub(re.escape(qv), " ", prose_clean, flags=re.I)

        prose_numbers = _PROSE_NUM_RE.findall(prose_clean)
        unmatched_nums: list[str] = []
        for tok in prose_numbers:
            num = float(tok)
            # In abstentions, allow repeating a 4-digit year asked by the user (e.g. "not measured in 2025")
            if answer.abstained and re.fullmatch(r"(?:19|20)\d{2}", tok):
                continue
            if any(abs(num - fn) <= 0.011 for fn in flagged_citation_nums):
                continue
            if not any(abs(num - vn) <= 0.051 for vn in valid_nums):
                if tok not in unmatched_nums:
                    unmatched_nums.append(tok)

        for tok in unmatched_nums:
            warnings.append(
                f"Unverified number '{tok}' in answer prose was not found in the cited/mentioned lab records."
            )

        # If prose states numbers or dates without ANY citations, fail verification
        non_year_nums = [
            tok for tok in prose_numbers if not (answer.abstained and re.fullmatch(r"(?:19|20)\d{2}", tok))
        ]
        if len(verified_citations) == 0 and (non_year_nums or prose_dates):
            warnings.append(
                "Answer contains numeric values or report dates without any verifiable citations."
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

        # First-layer heuristic guardrail ahead of the LLM system-prompt policy boundary
        if _is_refusal_question(question):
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
