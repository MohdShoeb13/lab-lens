"""Deterministic verification & normalization layer (ZERO LLM).

Every LLM-extracted row is validated here before entering the HITL staging queue:
  1. Canonical assay mapping with strict anti-collision rules (Free T3 != Total T3).
  2. Verbatim value-in-PDF check on one source line whose label names the same test.
  3. Deterministic unit conversion into canonical units (scaling the report interval identically).
  4. Per-report reference interval parsing and flag evaluation (missing -> unscored).
  5. Blocking vs warning issue assignment driving HITL review routing.
"""

from __future__ import annotations

import math
import re
import uuid
from functools import lru_cache

from backend.domain.intervals import (
    ParsedInterval,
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
    cleaned = text.replace("—", "-").replace("–", "-").replace("μ", "µ")
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def _strip_pipes(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip()


def _norm_interval_text(text: str) -> str:
    norm = _compact(text)
    norm = re.sub(r"\s*([\-<>=≤≥;])\s*", r"\1", norm)
    return norm


def _value_in_text(raw_value: str, norm_haystack: str) -> bool:
    """Confirm raw_value appears as a complete value token (not a substring of another number)."""
    norm_val = _compact(raw_value)
    if not norm_val:
        return False

    candidates = [norm_val]
    # Also accept numeric formatting variants (e.g. 14.0 vs 14, <10.00 vs <10)
    m_num = re.match(r"^(<=|>=|<|>|≤|≥)?\s*([+-]?\d+(?:\.\d+)?)$", norm_val)
    if m_num:
        comp = m_num.group(1) or ""
        num_f = float(m_num.group(2))
        stripped = f"{comp}{num_f:g}"
        if stripped not in candidates:
            candidates.append(stripped)
        alt = f"{comp}{str(num_f)}"
        if alt not in candidates:
            candidates.append(alt)

    for cand in candidates:
        if re.match(r"^(?:<=|>=|<|>|≤|≥)?\s*[+-]?\d", cand):
            # Numeric token boundary: must not be preceded by a digit/dot or followed by a digit/dot
            pattern = rf"(?<![0-9.]){re.escape(cand)}(?![0-9.])"
        else:
            pattern = rf"(?<![a-z0-9]){re.escape(cand)}(?![a-z0-9])"
        if re.search(pattern, norm_haystack):
            return True
    return False


def _unit_in_text(raw_unit: str, norm_haystack: str) -> bool:
    norm_unit = _compact(raw_unit)
    if not norm_unit:
        return True
    if norm_unit == "%":
        return "%" in norm_haystack
    pattern = rf"(?<![a-z0-9]){re.escape(norm_unit)}(?![a-z0-9])"
    return re.search(pattern, norm_haystack) is not None


def _interval_in_text(raw_ref_interval: str | None, norm_haystack: str) -> bool:
    if not raw_ref_interval:
        return True
    norm_ref = _compact(raw_ref_interval)
    if not norm_ref or norm_ref in {"not printed", "n/a", "na", "none", "-"}:
        return True
    return _norm_interval_text(raw_ref_interval) in _norm_interval_text(norm_haystack)


def _test_tokens(raw_test_name: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", raw_test_name.lower()) if len(t) >= 2]


_WORD_RE = re.compile(r"[a-z0-9]+")


@lru_cache(maxsize=4096)
def _name_words(name: str) -> tuple[str, ...]:
    return tuple(_WORD_RE.findall(_compact(name)))


def _word_runs(needle: tuple[str, ...], words: list[str]) -> list[tuple[int, int]]:
    """Every (start, end) word range where needle appears as a run of whole words."""
    n = len(needle)
    if n == 0:
        return []
    return [(i, i + n) for i in range(len(words) - n + 1) if tuple(words[i : i + n]) == needle]


def _expected_codes(raw_test_name: str, assay_code: str | None, reg: AssayRegistry) -> frozenset[str]:
    """Assay codes the printed label may name for this row."""
    if assay_code:
        return frozenset({assay_code})
    resolved = reg.resolve(raw_test_name)
    if isinstance(resolved, AssayDef):
        return frozenset({resolved.code})
    if isinstance(resolved, AmbiguousMatch):
        return frozenset(resolved.candidates)
    return frozenset()


def _test_name_spans(
    raw_test_name: str,
    norm_text: str,
    *,
    assay_code: str | None,
    registry: AssayRegistry | None,
) -> tuple[int, list[int], set[int]]:
    """Find where norm_text prints this row's test name (N11: the label must name the same test).

    The whole raw name must appear as a run of words; one shared word is not enough ("LDL" is not
    found in "Cholesterol - HDL"). A place is skipped when the name is glued to the word before it by
    a hyphen ("HDL" in "Non-HDL"), or when a longer registered name for another test covers it
    ("HDL Cholesterol" in "Non-HDL Cholesterol", "Hemoglobin" in "Glycosylated Hemoglobin (HbA1c)").

    Returns the number of words in norm_text; for each accepted place, the character offset where
    the name ends, widened over registered names for the same test that overlap or follow it
    ("LDL" in "Cholesterol - LDL", "Hemoglobin (Hb)"); and the indexes of every word that belongs
    to a name for this test.
    """
    reg = registry or get_registry()
    matches = list(_WORD_RE.finditer(norm_text))
    words = [m.group(0) for m in matches]
    needle = _name_words(raw_test_name)
    expected = _expected_codes(raw_test_name, assay_code, reg)

    same_runs: list[tuple[int, int]] = []
    other_runs: list[tuple[int, int, int]] = []  # (start, end, length) of names for other tests
    for name, code in reg.printed_names():
        name_words = _name_words(name)
        for s, e in _word_runs(name_words, words):
            if code is not None and code in expected:
                same_runs.append((s, e))
            else:
                other_runs.append((s, e, len(name_words)))

    covered: set[int] = set()
    for s, e in same_runs:
        covered.update(range(s, e))

    name_ends: list[int] = []
    for start, end in _word_runs(needle, words):
        char_start = matches[start].start()
        if char_start >= 2 and norm_text[char_start - 1] == "-" and norm_text[char_start - 2].isalnum():
            continue
        if any(len_o > len(needle) and e > start and s < end for s, e, len_o in other_runs):
            continue
        hi = end
        grown = True
        while grown:
            grown = False
            for s, e in same_runs:
                if s <= hi < e:  # overlaps the name's end or starts right after it
                    hi = e
                    grown = True
        name_ends.append(matches[hi - 1].end())
        covered.update(range(start, end))
    return len(words), name_ends, covered


def _find_named_test_cell(
    raw_test_name: str,
    norm_cells: list[str],
    *,
    assay_code: str | None,
    registry: AssayRegistry | None,
) -> int | None:
    """Index of the table cell that names this row's test and nothing else.

    Every word in the cell must belong to the raw name or to a registered name for the same test,
    so "Cholesterol - HDL" never stands in for LDL and "Non-HDL Cholesterol" never for HDL. When
    several cells qualify the last one wins (a category column sits before the test column).
    """
    found: int | None = None
    for idx, cell in enumerate(norm_cells):
        if not cell:
            continue
        n_words, name_ends, covered = _test_name_spans(
            raw_test_name, cell, assay_code=assay_code, registry=registry
        )
        if name_ends and len(covered) == n_words:
            found = idx
    return found


def _find_best_test_cell(raw_test_name: str, norm_cells: list[str]) -> int | None:
    """Locate the table cell containing the test name (preferring exact/highest token overlap over category).

    Lenient on purpose: only _snippet_has_printed_interval uses it, where finding a cell makes a
    dropped range a blocking issue. Evidence checks use _find_named_test_cell.
    """
    norm_name = _compact(raw_test_name)
    tokens = _test_tokens(raw_test_name)
    best_idx: int | None = None
    best_score = (0, 0)
    for idx, cell in enumerate(norm_cells):
        if not cell:
            continue
        exact = 1 if norm_name and norm_name in cell else 0
        tok_hits = sum(
            1 for tok in tokens if re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", cell)
        )
        if exact == 0 and tok_hits == 0:
            continue
        score = (exact, tok_hits)
        if score >= best_score:
            best_score = score
            best_idx = idx
    return best_idx


_PRINTED_RANGE_HINT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?|(?:<=|>=|<|>|≤|≥)\s*\d+(?:\.\d+)?|\bup\s*to\s*\d+(?:\.\d+)?|\bupto\s*\d+(?:\.\d+)?|;)",
    re.I,
)
_FIRST_VAL_TOKEN_RE = re.compile(r"(?<![0-9.])((?:<=|>=|<|>|≤|≥)?\s*[+-]?\d+(?:\.\d+)?)(?![0-9.])")


def _value_in_result_position(
    raw_value: str,
    raw_test_name: str,
    evidence_snippet: str,
    *,
    source_kind: str = "full_report",
    raw_ref_interval: str | None = None,
    assay_code: str | None = None,
    registry: AssayRegistry | None = None,
) -> bool:
    """Confirm the line names this row's test and raw_value sits in its result position, not in a range."""
    if "|" in evidence_snippet:
        norm_cells = [_compact(c) for c in evidence_snippet.split("|")]
        test_idx = _find_named_test_cell(raw_test_name, norm_cells, assay_code=assay_code, registry=registry)
        if test_idx is None:
            return False
        if source_kind == "full_report":
            # Immediate cell after test name holds the current reported result
            if test_idx + 1 >= len(norm_cells):
                return False
            return _value_in_text(raw_value, norm_cells[test_idx + 1])
        # trend_restatement: result must be in a trend column after the ref interval (not the ref cell itself)
        trend_cells = norm_cells[test_idx + 4 :] if len(norm_cells) > test_idx + 4 else norm_cells[test_idx + 1 :]
        return any(
            _value_in_text(raw_value, c) and not _PRINTED_RANGE_HINT_RE.search(c) for c in trend_cells
        )

    # Space-separated PDF line (no pipes)
    norm_snippet = _compact(evidence_snippet)
    _, name_ends, _ = _test_name_spans(raw_test_name, norm_snippet, assay_code=assay_code, registry=registry)
    return any(
        _value_after_name(raw_value, norm_snippet[pos:], source_kind=source_kind, raw_ref_interval=raw_ref_interval)
        for pos in name_ends
    )


def _value_after_name(
    raw_value: str,
    after_name: str,
    *,
    source_kind: str,
    raw_ref_interval: str | None,
) -> bool:
    after_name = after_name.strip()
    if not after_name:
        return False

    # If the observed value is numeric/comparator, for full_report it must be the FIRST value token after
    # the test name, with no other word in between ("Hemoglobin Glycated 5.2" is not a Hemoglobin result).
    if _FIRST_VAL_TOKEN_RE.match(_compact(raw_value)):
        if source_kind == "full_report":
            m_first = _FIRST_VAL_TOKEN_RE.search(after_name)
            if not m_first or re.search(r"[a-z0-9]", after_name[: m_first.start()]):
                return False
            return _value_in_text(raw_value, m_first.group(1))
        # For trend_restatement, strip out the ref interval text first so a bound cannot match
        remainder = after_name
        if raw_ref_interval:
            norm_ref = _compact(raw_ref_interval)
            if norm_ref:
                remainder = remainder.replace(norm_ref, " ")
        return _value_in_text(raw_value, remainder)

    # Qualitative value: strip ref interval when possible and confirm value token appears right after test name
    return _value_in_text(raw_value, after_name)


def _snippet_has_printed_interval(
    evidence_snippet: str,
    raw_test_name: str,
    raw_value: str,
) -> bool:
    """Detect when a source line visibly prints a reference interval that extraction omitted."""
    if not evidence_snippet:
        return False
    if "|" in evidence_snippet:
        norm_cells = [_compact(c) for c in evidence_snippet.split("|")]
        test_idx = _find_best_test_cell(raw_test_name, norm_cells)
        if test_idx is None:
            # Fail closed: with no test cell found, any range printed on the line counts.
            return any(_PRINTED_RANGE_HINT_RE.search(c) for c in norm_cells)
        # Reference column sits at test_idx + 3 in both Layout A and Layout B / 4-col tables
        ref_idx = test_idx + 3
        if ref_idx < len(norm_cells):
            ref_cell = norm_cells[ref_idx]
            if not ref_cell or ref_cell in {"not printed", "n/a", "na", "none", "-"}:
                return False
            if _PRINTED_RANGE_HINT_RE.search(ref_cell) or ref_cell in {"negative", "nil", "absent", "non-reactive", "normal"}:
                return True
        return False

    norm_snippet = _compact(evidence_snippet)
    if "not printed" in norm_snippet:
        return False
    norm_val = _compact(raw_value)
    idx = norm_snippet.find(norm_val) if norm_val else -1
    tail = norm_snippet[idx + len(norm_val) :] if idx != -1 else norm_snippet
    return _PRINTED_RANGE_HINT_RE.search(tail) is not None


def verify_evidence_in_source(
    raw_value: str,
    raw_test_name: str,
    source_text: str,
    *,
    evidence_snippet: str | None = None,
    raw_unit: str | None = None,
    raw_ref_interval: str | None = None,
    source_kind: str = "full_report",
    assay_code: str | None = None,
    registry: AssayRegistry | None = None,
) -> bool:
    """Confirm the extracted row is anchored to a single real verbatim line in the PDF text.

    When evidence_snippet is provided:
      1. evidence_snippet must be single-line (no line breaks) and appear inside a single line of source_text.
      2. The line's test label must name this row's test (assay_code when known, else raw_test_name's
         assay), and raw_value must sit in the result position after it (not inside a reference bound).
      3. raw_unit (if present) and raw_ref_interval (if printed) must also appear inside that same snippet.
    When evidence_snippet is omitted (legacy direct calls):
      All provided fields must appear on the *same line* of source_text, with raw_value in result position.
    """
    if not _compact(raw_value):
        return False

    if evidence_snippet is not None:
        if "\n" in evidence_snippet.strip() or "\r" in evidence_snippet.strip():
            return False
        norm_snippet = _compact(evidence_snippet)
        if not norm_snippet:
            return False
        snippet_no_pipes = _strip_pipes(norm_snippet)
        line_matched = False
        for src_line in source_text.splitlines():
            norm_line = _compact(src_line)
            if not norm_line:
                continue
            if norm_snippet in norm_line or snippet_no_pipes in _strip_pipes(norm_line):
                line_matched = True
                break
        if not line_matched:
            return False
        return (
            _value_in_result_position(
                raw_value,
                raw_test_name,
                evidence_snippet,
                source_kind=source_kind,
                raw_ref_interval=raw_ref_interval,
                assay_code=assay_code,
                registry=registry,
            )
            and _unit_in_text(raw_unit or "", norm_snippet)
            and _interval_in_text(raw_ref_interval, norm_snippet)
        )

    # Single-line fallback when called without an explicit evidence_snippet
    for line in source_text.splitlines():
        norm_line = _compact(line)
        if not norm_line:
            continue
        if (
            _value_in_result_position(
                raw_value,
                raw_test_name,
                line,
                source_kind=source_kind,
                raw_ref_interval=raw_ref_interval,
                assay_code=assay_code,
                registry=registry,
            )
            and _unit_in_text(raw_unit or "", norm_line)
            and _interval_in_text(raw_ref_interval, norm_line)
        ):
            return True
    return False


_UNIT_TOKEN_RE = re.compile(r"\s*([^\s|;,()\[\]]+)")


def _unit_after_range(raw_ref_interval: str | None, evidence_snippet: str | None, reg: AssayRegistry) -> str | None:
    """The unit printed right after the range on the evidence line, if any (N12).

    Catches an extraction that copied "3.9 - 5.6" from a line printing "3.9 - 5.6 mmol/L". Only units
    the registry knows count, so a flag word after the range ("H", "High") is not taken for a unit.
    """
    if not raw_ref_interval or not evidence_snippet:
        return None
    needle = _norm_interval_text(raw_ref_interval)
    if not needle:
        return None
    haystack = _norm_interval_text(_compact(evidence_snippet))
    known = reg.known_units()
    start = haystack.find(needle)
    while start != -1:
        m = _UNIT_TOKEN_RE.match(haystack, start + len(needle))
        if m:
            token = m.group(1).rstrip(".:")
            if token in known:
                printed = re.search(rf"(?<![A-Za-z0-9]){re.escape(token)}", evidence_snippet, re.I)
                return printed.group(0) if printed else token
        start = haystack.find(needle, start + 1)
    return None


def _range_unit_problem(
    range_unit: str | None,
    raw_ref_interval: str,
    raw_unit: str | None,
    assay: AssayDef | None,
    reg: AssayRegistry,
) -> str | None:
    """Say why the unit printed with the range does not fit the result's unit, or return None (N12).

    A range is scaled by the result's unit factor, so it may only be scored when its own unit is the
    same unit or one with the same factor (U/L and IU/L). "3.9 - 5.6 mmol/L" next to a result in
    mg/dL is never scored; the reviewer must edit or clear the range.
    """
    if not range_unit:
        return None
    range_unit = range_unit.strip()
    value_unit = (raw_unit or "").strip()

    def _norm(unit: str) -> str:
        return re.sub(r"\s+", "", unit.lower().replace("μ", "µ"))

    if _norm(range_unit) == _norm(value_unit):
        return None
    if assay is not None:
        range_factor = reg.conversion_factor(assay, range_unit)
        value_factor = reg.conversion_factor(assay, value_unit)
        if range_factor is not None and value_factor is not None and math.isclose(range_factor, value_factor):
            return None
    return (
        f"Printed reference interval '{raw_ref_interval}' is in '{range_unit}', but the result is in "
        f"'{value_unit or 'no unit'}', so it cannot be scored. Edit the range to the result's unit "
        "(or clear it to save unscored) before approving."
    )


def verify_single_observation(
    obs: RawExtractedObservation,
    report_collection_date: str,
    source_text: str,
    registry: AssayRegistry | None = None,
    row_id: str | None = None,
    forced_canonical_code: str | None = None,
    human_cleared_interval: bool = False,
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

    # 2. Row-anchored evidence verification against PDF text (single-line snippet + result position + unit + interval)
    evidence_ok = verify_evidence_in_source(
        obs.raw_value,
        obs.raw_test_name,
        source_text,
        evidence_snippet=obs.evidence_snippet,
        raw_unit=obs.raw_unit,
        raw_ref_interval=obs.raw_ref_interval,
        source_kind=obs.source_kind,
        assay_code=assay.code if assay else None,
        registry=reg,
    )
    if not evidence_ok:
        issues.append(
            VerificationIssue(
                code="EVIDENCE_NOT_FOUND",
                severity="blocking",
                message=(
                    f"Row '{obs.raw_test_name}' (value '{obs.raw_value}', unit '{obs.raw_unit}', "
                    f"range '{obs.raw_ref_interval or 'Not Printed'}') could not be verified on a single "
                    "matching evidence line in the source PDF."
                ),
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
                    if assay.plausibility_range is not None and canonical_value is not None:
                        p_min, p_max = assay.plausibility_range
                        if canonical_value < p_min or canonical_value > p_max:
                            issues.append(
                                VerificationIssue(
                                    code="IMPLAUSIBLE_VALUE",
                                    severity="blocking",
                                    message=(
                                        f"Converted value {canonical_value} {assay.canonical_unit} for {assay.display_name} "
                                        f"is outside plausible range [{p_min}, {p_max}] {assay.canonical_unit} — check for unit mix-up."
                                    ),
                                )
                            )
        else:
            canonical_value = None
            canonical_unit = ""

    # 5. Per-report reference interval parsing & deterministic flag evaluation
    parsed_interval = parse_reference_interval(obs.raw_ref_interval, scale_factor=scale_factor)
    printed_range_unit = parsed_interval.unit
    if printed_range_unit is None and parsed_interval.kind in {"range", "upper", "lower", "graded"}:
        # The extracted range may have dropped the unit the line prints after it.
        printed_range_unit = _unit_after_range(obs.raw_ref_interval, obs.evidence_snippet, reg)
    range_unit_problem = _range_unit_problem(
        printed_range_unit, parsed_interval.raw, obs.raw_unit, assay, reg
    )
    if range_unit_problem:
        parsed_interval = ParsedInterval(kind="unparsed", raw=parsed_interval.raw, unit=parsed_interval.unit)
    if parsed_interval.kind == "missing":
        if not human_cleared_interval and _snippet_has_printed_interval(
            obs.evidence_snippet, obs.raw_test_name, obs.raw_value
        ):
            issues.append(
                VerificationIssue(
                    code="MISSING_REFERENCE_INTERVAL",
                    severity="blocking",
                    message=(
                        "Source line appears to print a reference interval that extraction omitted; "
                        "enter the printed range or explicitly leave it blank before saving."
                    ),
                )
            )
        else:
            issues.append(
                VerificationIssue(
                    code="MISSING_REFERENCE_INTERVAL",
                    severity="warning",
                    message="Report did not print a reference interval; kept unscored rather than guessing.",
                )
            )
    elif parsed_interval.kind == "unparsed":
        issues.append(
            VerificationIssue(
                code="UNPARSED_REFERENCE_INTERVAL",
                severity="blocking",
                message=range_unit_problem
                or (
                    f"Printed reference interval '{obs.raw_ref_interval}' could not be parsed automatically; "
                    "edit the range (or clear it to save unscored) before approving."
                ),
            )
        )

    scoring_blocked_codes = {
        "AMBIGUOUS_ASSAY",
        "UNMAPPED_ASSAY",
        "UNKNOWN_UNIT",
        "UNPARSABLE_VALUE",
        "IMPLAUSIBLE_VALUE",
        "UNPARSED_REFERENCE_INTERVAL",
    }
    if any(i.code in scoring_blocked_codes for i in issues):
        flag_status = "unscored"
        flag_reason = "Unscored until blocking verification issues are resolved."
    else:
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
    """Re-run deterministic verification after a human disambiguates/edits a staged row.

    Only an explicit "approved" counts as human review. A "needs_review" override means no
    decision was made, so the row stays exactly as verified and is never saved on commit.
    """
    if override.decision == "rejected":
        return existing.model_copy(update={"decision": "rejected"})
    if override.decision == "needs_review":
        return existing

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
        confidence=1.0,  # Human-reviewed: only reached when the human chose "approved"
    )
    human_cleared_interval = (
        override.raw_ref_interval is not None
        and parse_reference_interval(override.raw_ref_interval).kind == "missing"
    )
    reverified = verify_single_observation(
        obs=raw_obs,
        report_collection_date=report_collection_date,
        source_text=source_text,
        registry=registry,
        row_id=existing.row_id,
        forced_canonical_code=override.canonical_code or existing.canonical_code,
        human_cleared_interval=human_cleared_interval,
    )
    # Respect explicit human approval if no hard blocking assay/unit/value/interval error remains
    human_overridable = {"EVIDENCE_NOT_FOUND", "IMPLAUSIBLE_VALUE"}
    if override.decision == "approved" and reverified.canonical_code is not None:
        blocking_left = [
            i for i in reverified.issues if i.severity == "blocking" and i.code not in human_overridable
        ]
        if not blocking_left:
            return reverified.model_copy(update={"decision": "approved"})
    return reverified
