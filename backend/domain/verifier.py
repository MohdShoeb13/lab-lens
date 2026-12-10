"""Deterministic verification & normalization layer (ZERO LLM).

Every LLM-extracted row is validated here before entering the HITL staging queue:
  1. Canonical assay mapping with strict anti-collision rules (Free T3 != Total T3).
  2. Verbatim value-in-PDF check to detect hallucinated numbers.
  3. Deterministic unit conversion into canonical units (scaling the report interval identically).
  4. Per-report reference interval parsing and flag evaluation (missing -> unscored).
  5. Blocking vs warning issue assignment driving HITL review routing.
"""

from __future__ import annotations

import re
import uuid

from backend.domain.intervals import (
    evaluate_observation,
    parse_observed_value,
    parse_reference_interval,
)
from backend.domain.registry import AmbiguousMatch, AssayDef, AssayRegistry, get_registry
from backend.schemas import (
    RawExtractedObservation,
    RawReportExtraction,
    RowOverride,
    StagedObservation,
    VerificationIssue,
)


LOW_CONFIDENCE_THRESHOLD = 0.85


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_evidence_in_source(raw_value: str, raw_test_name: str, source_text: str) -> bool:
    """Confirm the extracted value and a distinctive test token actually appear in the PDF text."""
    norm_source = _compact(source_text)
    norm_val = _compact(raw_value)
    if not norm_val:
        return False

    # Check exact value string (or numeric representation without trailing zeros)
    val_present = norm_val in norm_source
    if not val_present:
        try:
            stripped = str(float(norm_val.lstrip("<>=")))
            val_present = stripped in norm_source
        except ValueError:
            val_present = False
    if not val_present:
        return False

    tokens = [t for t in re.split(r"[^a-z0-9]+", raw_test_name.lower()) if len(t) >= 2]
    if not tokens:
        return True
    return any(tok in norm_source for tok in tokens)


def verify_single_observation(
    obs: RawExtractedObservation,
    report_collection_date: str,
    source_text: str,
    registry: AssayRegistry | None = None,
    row_id: str | None = None,
    forced_canonical_code: str | None = None,
) -> StagedObservation:
    reg = registry or get_registry()
    rid = row_id or f"row_{uuid.uuid4().hex[:10]}"
    obs_date = obs.observation_date or report_collection_date
    issues: list[VerificationIssue] = []

    # 1. Assay resolution (or explicit human disambiguation override)
    assay: AssayDef | None = None
    if forced_canonical_code:
        assay = reg.get(forced_canonical_code)
        if assay is None:
            issues.append(
                VerificationIssue(
                    code="UNMAPPED_ASSAY",
                    severity="blocking",
                    message=f"Selected canonical assay '{forced_canonical_code}' does not exist in registry.",
                )
            )
    else:
        resolved = reg.resolve(obs.raw_test_name)
        if isinstance(resolved, AmbiguousMatch):
            issues.append(
                VerificationIssue(
                    code="AMBIGUOUS_ASSAY",
                    severity="blocking",
                    message=resolved.reason,
                    candidates=list(resolved.candidates),
                )
            )
        elif resolved is None:
            issues.append(
                VerificationIssue(
                    code="UNMAPPED_ASSAY",
                    severity="blocking",
                    message=f"Test '{obs.raw_test_name}' is not in the canonical assay registry (v{reg.version}).",
                )
            )
        else:
            assay = resolved

    # 2. Evidence verification against PDF text
    evidence_ok = verify_evidence_in_source(obs.raw_value, obs.raw_test_name, source_text)
    if not evidence_ok:
        issues.append(
            VerificationIssue(
                code="EVIDENCE_NOT_FOUND",
                severity="blocking",
                message=f"Value '{obs.raw_value}' for '{obs.raw_test_name}' could not be verified in the source PDF text.",
            )
        )

    # 3. Confidence check
    if obs.confidence < LOW_CONFIDENCE_THRESHOLD:
        issues.append(
            VerificationIssue(
                code="LOW_CONFIDENCE",
                severity="blocking",
                message=f"Extraction confidence {obs.confidence:.2f} is below threshold {LOW_CONFIDENCE_THRESHOLD:.2f}.",
            )
        )

    # 4. Value parsing & deterministic unit conversion
    parsed_val = parse_observed_value(obs.raw_value)
    canonical_value: float | None = parsed_val.numeric
    canonical_unit = assay.canonical_unit if assay else obs.raw_unit
    unit_converted = False
    scale_factor = 1.0

    if assay is not None:
        if assay.value_kind == "numeric":
            if parsed_val.numeric is None:
                issues.append(
                    VerificationIssue(
                        code="UNPARSABLE_VALUE",
                        severity="blocking",
                        message=f"Expected numeric value for {assay.display_name}, got '{obs.raw_value}'.",
                    )
                )
            else:
                conv_val, was_conv, unit_err = reg.convert_unit(assay, parsed_val.numeric, obs.raw_unit)
                if unit_err:
                    issues.append(
                        VerificationIssue(
                            code="UNKNOWN_UNIT",
                            severity="blocking",
                            message=unit_err,
                        )
                    )
                    canonical_value = None
                else:
                    canonical_value = conv_val
                    unit_converted = was_conv
                    factor = reg.conversion_factor(assay, obs.raw_unit)
                    scale_factor = factor if factor is not None else 1.0
        else:
            canonical_value = None
            canonical_unit = ""

    # 5. Per-report reference interval parsing & deterministic flag evaluation
    parsed_interval = parse_reference_interval(obs.raw_ref_interval, scale_factor=scale_factor)
    if parsed_interval.kind == "missing":
        issues.append(
            VerificationIssue(
                code="MISSING_REFERENCE_INTERVAL",
                severity="warning",
                message="Report did not print a reference interval; kept unscored rather than guessing.",
            )
        )

    flag_status, flag_reason = evaluate_observation(
        parsed_val=parsed_val,
        interval=parsed_interval,
        canonical_value=canonical_value,
    )

    has_blocking = any(i.severity == "blocking" for i in issues)
    decision = "needs_review" if has_blocking else "approved"

    return StagedObservation(
        row_id=rid,
        observation_date=obs_date,
        source_kind=obs.source_kind,
        raw_test_name=obs.raw_test_name,
        canonical_code=assay.code if assay else None,
        display_name=assay.display_name if assay else None,
        category=assay.category if assay else None,
        raw_value=obs.raw_value,
        numeric_value=parsed_val.numeric,
        value_comparator=parsed_val.comparator,
        raw_unit=obs.raw_unit,
        canonical_value=canonical_value,
        canonical_unit=canonical_unit,
        unit_converted=unit_converted,
        raw_ref_interval=obs.raw_ref_interval,
        canonical_ref_low=parsed_interval.low,
        canonical_ref_high=parsed_interval.high,
        flag_status=flag_status,
        flag_reason=flag_reason,
        source_page=obs.source_page,
        evidence_snippet=obs.evidence_snippet,
        evidence_verified=evidence_ok,
        confidence=obs.confidence,
        issues=issues,
        decision=decision,
    )


def verify_extraction(
    extraction: RawReportExtraction,
    source_text: str,
    registry: AssayRegistry | None = None,
) -> list[StagedObservation]:
    reg = registry or get_registry()
    return [
        verify_single_observation(
            obs=obs,
            report_collection_date=extraction.collection_date,
            source_text=source_text,
            registry=reg,
        )
        for obs in extraction.observations
    ]


def apply_human_override(
    existing: StagedObservation,
    override: RowOverride,
    report_collection_date: str,
    source_text: str,
    registry: AssayRegistry | None = None,
) -> StagedObservation:
    """Re-run deterministic verification after a human disambiguates/edits a staged row."""
    if override.decision == "rejected":
        return existing.model_copy(update={"decision": "rejected"})

    raw_obs = RawExtractedObservation(
        raw_test_name=existing.raw_test_name,
        raw_value=override.raw_value if override.raw_value is not None else existing.raw_value,
        raw_unit=override.raw_unit if override.raw_unit is not None else existing.raw_unit,
        raw_ref_interval=(
            override.raw_ref_interval if override.raw_ref_interval is not None else existing.raw_ref_interval
        ),
        observation_date=existing.observation_date,
        source_kind=existing.source_kind,
        source_page=existing.source_page,
        evidence_snippet=existing.evidence_snippet,
        confidence=1.0,  # Human-reviewed
    )
    reverified = verify_single_observation(
        obs=raw_obs,
        report_collection_date=report_collection_date,
        source_text=source_text,
        registry=registry,
        row_id=existing.row_id,
        forced_canonical_code=override.canonical_code or existing.canonical_code,
    )
    # Respect explicit human approval if no blocking assay/unit error remains
    if override.decision == "approved" and reverified.canonical_code is not None:
        blocking_left = [i for i in reverified.issues if i.severity == "blocking" and i.code != "EVIDENCE_NOT_FOUND"]
        if not blocking_left:
            return reverified.model_copy(update={"decision": "approved"})
    return reverified
