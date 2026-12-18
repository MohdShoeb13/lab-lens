"""Deterministic parser and evaluator for per-report biological reference intervals.

Invariant: Reference intervals belong to a *report*, never globally to an assay.
Missing or unprinted intervals remain `unscored` — LabLens never invents clinical cutoffs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from backend.schemas import FlagStatus


@dataclass(frozen=True)
class ParsedValue:
    numeric: float | None
    comparator: Literal["=", "<", "<=", ">", ">="] | None
    qualitative: str | None


@dataclass(frozen=True)
class GradedBand:
    label: str
    low: float | None
    high: float | None
    status: FlagStatus
    low_inclusive: bool = True
    high_inclusive: bool = True


@dataclass(frozen=True)
class ParsedInterval:
    kind: Literal["range", "upper", "lower", "graded", "qualitative", "missing", "unparsed"]
    low: float | None = None
    high: float | None = None
    low_inclusive: bool = True
    high_inclusive: bool = True
    expected_qualitative: str | None = None
    graded_bands: tuple[GradedBand, ...] = ()
    raw: str = ""
    # Unit printed inside the range ("3.9 - 5.6 mmol/L"). The parser does not check it against the
    # result's unit: the verifier does, because only it knows the assay and the result's unit.
    unit: str | None = None


_UNIT_TEXT = r"%|ratio|[A-Za-zµμ]+(?:/[A-Za-z0-9]+)?"
_UNIT_SUFFIX = rf"(?:\s*({_UNIT_TEXT}))?"
_BAND_UNIT_RE = re.compile(rf"(?:{_UNIT_TEXT})", re.I)


def _norm_unit(unit: str) -> str:
    return re.sub(r"\s+", "", unit.strip().lower().replace("μ", "µ"))
_NUM_RE = re.compile(r"^\s*(<=|>=|<|>|≤|≥)?\s*([+-]?\d+(?:\.\d+)?)\s*$")
_RANGE_RE = re.compile(
    rf"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*([+-]?\d+(?:\.\d+)?){_UNIT_SUFFIX}\s*$",
    re.I,
)
_UPPER_RE = re.compile(
    rf"^\s*(<=|≤|<|up\s*to|upto)\s*([+-]?\d+(?:\.\d+)?){_UNIT_SUFFIX}\s*$",
    re.I,
)
_LOWER_RE = re.compile(
    rf"^\s*(>=|≥|>)\s*([+-]?\d+(?:\.\d+)?){_UNIT_SUFFIX}\s*$",
    re.I,
)


def parse_observed_value(raw_value: str) -> ParsedValue:
    text = raw_value.strip()
    m = _NUM_RE.match(text)
    if m:
        comp_raw, num_str = m.group(1), m.group(2)
        comp_map = {"≤": "<=", "≥": ">=", "<": "<", ">": ">", "<=": "<=", ">=": ">=", None: "="}
        return ParsedValue(numeric=float(num_str), comparator=comp_map[comp_raw], qualitative=None)
    return ParsedValue(numeric=None, comparator=None, qualitative=text)


# Phrases that contain a "normal" word but mean the opposite. Checked before _BAND_TERMS.
_BAND_OVERRIDES: tuple[tuple[str, FlagStatus], ...] = (
    ("below normal", "low"),
    ("above normal", "high"),
    ("abnormal", "abnormal"),
    ("undesirable", "abnormal"),
)

_BAND_TERMS: tuple[tuple[FlagStatus, tuple[str, ...]], ...] = (
    ("normal", ("sufficient", "normal", "optimal", "desirable")),
    ("borderline", ("borderline", "insufficient", "moderate")),
    ("low", ("deficient", "deficiency", "very low", "low")),
    ("high", ("high", "toxic", "excess")),
)


def _has_term(label: str, term: str) -> bool:
    # Match at the start of a word only: "sufficient" must not match inside "insufficient",
    # while "toxic" still matches "toxicity".
    return re.search(rf"\b{re.escape(term)}", label) is not None


def _classify_band_label(label: str) -> FlagStatus:
    low_label = " ".join(label.lower().split())
    for phrase, status in _BAND_OVERRIDES:
        if _has_term(low_label, phrase):
            return status
    for status, terms in _BAND_TERMS:
        if any(_has_term(low_label, t) for t in terms):
            return status
    return "unscored"


def parse_reference_interval(raw_interval: str | None, scale_factor: float = 1.0) -> ParsedInterval:
    if not raw_interval:
        return ParsedInterval(kind="missing", raw="")
    cleaned = raw_interval.strip()
    if not cleaned or cleaned.lower() in {"not printed", "n/a", "na", "none", "-", "—"}:
        return ParsedInterval(kind="missing", raw=cleaned)

    # 1. Graded scale: e.g. "Deficient <20; Borderline 20-30; Sufficient 30-100"
    if ";" in cleaned:
        bands: list[GradedBand] = []
        band_units: list[str] = []
        for part in cleaned.split(";"):
            part = part.strip()
            if not part:
                continue
            m_range = re.search(r"([A-Za-z ]+?)\s*(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)", part)
            m_lt = re.search(r"([A-Za-z ]+?)\s*(<=|≤|<)\s*(\d+(?:\.\d+)?)", part)
            m_gt = re.search(r"([A-Za-z ]+?)\s*(>=|≥|>)\s*(\d+(?:\.\d+)?)", part)
            m_band = m_range or m_lt or m_gt
            if m_band:
                # A unit printed after a band's bounds ("Sufficient 30-100 ng/mL") must be kept, so the
                # verifier can refuse to score a result in another unit against it.
                tail = part[m_band.end() :].strip()
                if tail and _BAND_UNIT_RE.fullmatch(tail):
                    band_units.append(tail)
            if m_range:
                lbl = m_range.group(1).strip()
                bands.append(
                    GradedBand(
                        label=lbl,
                        low=round(float(m_range.group(2)) * scale_factor, 3),
                        high=round(float(m_range.group(3)) * scale_factor, 3),
                        status=_classify_band_label(lbl),
                    )
                )
            elif m_lt:
                lbl = m_lt.group(1).strip()
                bands.append(
                    GradedBand(
                        label=lbl,
                        low=None,
                        high=round(float(m_lt.group(3)) * scale_factor, 3),
                        status=_classify_band_label(lbl),
                        high_inclusive=m_lt.group(2) in {"<=", "≤"},
                    )
                )
            elif m_gt:
                lbl = m_gt.group(1).strip()
                bands.append(
                    GradedBand(
                        label=lbl,
                        low=round(float(m_gt.group(3)) * scale_factor, 3),
                        high=None,
                        status=_classify_band_label(lbl),
                        low_inclusive=m_gt.group(2) in {">=", "≥"},
                    )
                )
        if bands:
            if len({_norm_unit(u) for u in band_units}) > 1:
                # Bands printed in different units cannot be compared on one scale.
                return ParsedInterval(kind="unparsed", raw=cleaned)
            # Expose sufficient/normal band bounds for plotting when available
            normal_bands = [b for b in bands if b.status == "normal"]
            plot_low = normal_bands[0].low if normal_bands else None
            plot_high = normal_bands[0].high if normal_bands else None
            return ParsedInterval(
                kind="graded",
                low=plot_low,
                high=plot_high,
                graded_bands=tuple(bands),
                raw=cleaned,
                unit=band_units[0] if band_units else None,
            )

    # 2. Standard numeric range: "13.0 - 17.0"
    m = _RANGE_RE.match(cleaned)
    if m:
        return ParsedInterval(
            kind="range",
            low=round(float(m.group(1)) * scale_factor, 3),
            high=round(float(m.group(2)) * scale_factor, 3),
            raw=cleaned,
            unit=m.group(3),
        )

    # 3. Upper bound: "<= 149.9", "<5.7 %", "Up to 40", "Upto 40 U/L"
    m = _UPPER_RE.match(cleaned)
    if m:
        op = re.sub(r"\s+", "", m.group(1).lower())
        return ParsedInterval(
            kind="upper",
            low=None,
            high=round(float(m.group(2)) * scale_factor, 3),
            high_inclusive=op in {"<=", "≤", "upto"},
            raw=cleaned,
            unit=m.group(3),
        )

    # 4. Lower bound: ">= 39.5"
    m = _LOWER_RE.match(cleaned)
    if m:
        return ParsedInterval(
            kind="lower",
            low=round(float(m.group(2)) * scale_factor, 3),
            high=None,
            low_inclusive=m.group(1) in {">=", "≥"},
            raw=cleaned,
            unit=m.group(3),
        )

    # 5. Qualitative expectation: "Negative", "Nil", "Absent"
    if cleaned.lower() in {"negative", "nil", "absent", "non-reactive", "normal"}:
        return ParsedInterval(kind="qualitative", expected_qualitative=cleaned.lower(), raw=cleaned)

    return ParsedInterval(kind="unparsed", raw=cleaned)


def evaluate_observation(
    parsed_val: ParsedValue,
    interval: ParsedInterval,
    canonical_value: float | None = None,
) -> tuple[FlagStatus, str]:
    """Deterministically evaluate an observation against its *own report's* reference interval."""
    if interval.kind == "missing":
        return "unscored", "No reference interval printed on report; kept unscored rather than inventing a cutoff."
    if interval.kind == "unparsed":
        return (
            "unscored",
            f"Printed reference interval '{interval.raw}' could not be parsed automatically; kept unscored pending review.",
        )

    if interval.kind == "qualitative":
        if parsed_val.qualitative is None:
            return "unscored", "Numeric value cannot be scored against a qualitative interval."
        val_norm = parsed_val.qualitative.strip().lower()
        if val_norm == interval.expected_qualitative or (
            interval.expected_qualitative == "negative" and val_norm in {"nil", "absent", "negative"}
        ):
            return "normal", f"Matches expected qualitative result ({interval.raw})."
        return "abnormal", f"Observed '{parsed_val.qualitative}' differs from expected '{interval.raw}'."

    val = canonical_value if canonical_value is not None else parsed_val.numeric
    if val is None:
        return "unscored", f"Non-numeric value '{parsed_val.qualitative}' against numeric interval '{interval.raw}'."

    # Handle censored readings like "<10.00" conservatively
    if parsed_val.comparator in {"<", "<="}:
        if interval.kind in {"range", "upper"} and interval.high is not None:
            if val <= interval.high and (interval.low is None or interval.low <= 0):
                return "normal", f"Censored value {parsed_val.comparator}{val} lies strictly within {interval.raw}."
        return "unscored", f"Censored value {parsed_val.comparator}{val} cannot be deterministically bounded against {interval.raw}."

    if parsed_val.comparator in {">", ">="}:
        if interval.kind in {"range", "upper"} and interval.high is not None and val >= interval.high:
            return "high", f"Censored value {parsed_val.comparator}{val} exceeds upper bound {interval.raw}."
        return "unscored", f"Censored value {parsed_val.comparator}{val} cannot be deterministically bounded against {interval.raw}."

    if interval.kind == "graded":
        for band in interval.graded_bands:
            # "<20" excludes 20 and "20-30" includes it: keep each band's own bound type.
            if band.low is None:
                above_low = True
            else:
                above_low = val >= band.low if band.low_inclusive else val > band.low
            if band.high is None:
                below_high = True
            else:
                below_high = val <= band.high if band.high_inclusive else val < band.high
            if above_low and below_high:
                return band.status, f"Value {val} falls in '{band.label}' band of report's graded scale ({interval.raw})."
        return "unscored", f"Value {val} fell outside parsed graded bands ({interval.raw})."

    if interval.kind == "range":
        assert interval.low is not None and interval.high is not None
        if val < interval.low:
            return "low", f"Below report reference minimum ({interval.raw})."
        if val > interval.high:
            return "high", f"Above report reference maximum ({interval.raw})."
        return "normal", f"Within report reference interval ({interval.raw})."

    if interval.kind == "upper":
        assert interval.high is not None
        exceeded = (val > interval.high) if interval.high_inclusive else (val >= interval.high)
        if exceeded:
            return "high", f"Exceeds report upper limit ({interval.raw})."
        return "normal", f"Within report upper limit ({interval.raw})."

    if interval.kind == "lower":
        assert interval.low is not None
        below = (val < interval.low) if interval.low_inclusive else (val <= interval.low)
        if below:
            return "low", f"Below report lower limit ({interval.raw})."
        return "normal", f"Meets report lower limit ({interval.raw})."

    return "unscored", "Unrecognized interval structure."
