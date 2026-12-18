"""Regression tests for the third-pass review findings N11 and N12.

N11: a row whose evidence line names a different test (one shared word, or a longer name for
     another test) must not be auto-approved.
N12: a unit printed inside a reference range (plain or graded) must match the result's unit, or
     the range is not scored.
"""

from __future__ import annotations

import pytest

from backend.domain.intervals import parse_reference_interval
from backend.domain.verifier import apply_human_override, verify_evidence_in_source, verify_single_observation
from backend.schemas import RawExtractedObservation, RowOverride


DATE = "2026-01-01"

LAYOUT_A = (
    "Lipid | Cholesterol - Total | 186 | mg/dL | <= 199.9\n"
    "Lipid | Cholesterol - HDL | 36.0 | mg/dL | >= 39.9\n"
    "Lipid | Cholesterol - LDL | 108 | mg/dL | <= 99.9\n"
    "Diabetes | Glycosylated Hemoglobin (HbA1c) | 5.2 | % | 4.0 - 5.6\n"
    "CBC | Hemoglobin (Hb) | 15.4 | g/dL | 13.0 - 17.0\n"
)
LAYOUT_B = (
    "Non-HDL Cholesterol | 141 | mg/dL | <= 129.9 | 147 | 145.5\n"
    "Cholesterol : HDL Ratio | 5.55 | ratio | 0 - 5.0 | 4.87 | 4.42\n"
    "LDL Cholesterol | 96 | mg/dL | <= 99.9 | 109 | 112\n"
    "T3 | 1.15 | ng/mL | 0.60 - 1.81\n"
)
SPACE_LINES = (
    "Cholesterol - HDL 36.0 mg/dL >= 39.9\n"
    "Non-HDL Cholesterol 150 mg/dL <= 129.9\n"
    "Hemoglobin Glycated 5.2 % 4.0 - 5.6\n"
    "Vitamin D (25-OH) 45.5 ng/mL 30 - 100\n"
)


def _line(source: str, starts_with: str) -> str:
    return next(ln for ln in source.splitlines() if ln.startswith(starts_with))


def _row(name, value, unit, ref, snippet, kind="full_report"):
    return RawExtractedObservation(
        raw_test_name=name,
        raw_value=value,
        raw_unit=unit,
        raw_ref_interval=ref,
        evidence_snippet=snippet,
        confidence=0.97,
        source_kind=kind,
    )


# ---------------------------------------------------------------- N11 ----


@pytest.mark.parametrize(
    "name, value, ref, source, line_start",
    [
        # The three probes from REVIEW.md (one shared word was enough before)
        ("Cholesterol - LDL", "36.0", ">= 39.9", LAYOUT_A, "Lipid | Cholesterol - HDL"),
        ("Cholesterol - HDL", "108", "<= 99.9", LAYOUT_A, "Lipid | Cholesterol - LDL"),
        ("Cholesterol - Total", "108", "<= 99.9", LAYOUT_A, "Lipid | Cholesterol - LDL"),
        # A longer name for another test contains the claimed name
        ("HDL Cholesterol", "141", "<= 129.9", LAYOUT_B, "Non-HDL Cholesterol"),
        ("HDL", "141", "<= 129.9", LAYOUT_B, "Non-HDL Cholesterol"),
        # Plain-text lines without pipes
        ("LDL", "36.0", ">= 39.9", SPACE_LINES, "Cholesterol - HDL"),
        ("HDL Cholesterol", "150", "<= 129.9", SPACE_LINES, "Non-HDL Cholesterol"),
    ],
)
def test_n11_row_from_another_test_is_not_auto_approved(name, value, ref, source, line_start):
    obs = _row(name, value, "mg/dL", ref, _line(source, line_start))
    staged = verify_single_observation(obs, DATE, source)
    assert staged.evidence_verified is False
    assert staged.decision == "needs_review"
    assert any(i.code == "EVIDENCE_NOT_FOUND" for i in staged.issues)


def test_n11_evidence_rejects_other_tests_that_share_a_word():
    ratio = _line(LAYOUT_B, "Cholesterol : HDL Ratio")
    assert not verify_evidence_in_source(
        "5.55", "HDL", LAYOUT_B, evidence_snippet=ratio, raw_unit="ratio", raw_ref_interval="0 - 5.0"
    )
    hba1c = _line(LAYOUT_A, "Diabetes | Glycosylated Hemoglobin")
    assert not verify_evidence_in_source(
        "5.2", "Hemoglobin", LAYOUT_A, evidence_snippet=hba1c, raw_unit="%", raw_ref_interval="4.0 - 5.6"
    )
    glycated = _line(SPACE_LINES, "Hemoglobin Glycated")
    assert not verify_evidence_in_source(
        "5.2", "Hemoglobin", SPACE_LINES, evidence_snippet=glycated, raw_unit="%", raw_ref_interval="4.0 - 5.6"
    )


@pytest.mark.parametrize(
    "name, value, unit, ref, source, line_start, kind, flag",
    [
        ("Cholesterol - HDL", "36.0", "mg/dL", ">= 39.9", LAYOUT_A, "Lipid | Cholesterol - HDL", "full_report", "low"),
        ("LDL", "108", "mg/dL", "<= 99.9", LAYOUT_A, "Lipid | Cholesterol - LDL", "full_report", "high"),
        ("HbA1c", "5.2", "%", "4.0 - 5.6", LAYOUT_A, "Diabetes | Glycosylated", "full_report", "normal"),
        ("Hemoglobin", "15.4", "g/dL", "13.0 - 17.0", LAYOUT_A, "CBC | Hemoglobin (Hb)", "full_report", "normal"),
        ("LDL Cholesterol", "109", "mg/dL", "<= 99.9", LAYOUT_B, "LDL Cholesterol", "trend_restatement", "high"),
        # Was a safe-side miss in the third pass ("25" was read as the result)
        ("Vitamin D", "45.5", "ng/mL", "30 - 100", SPACE_LINES, "Vitamin D (25-OH)", "full_report", "normal"),
    ],
)
def test_n11_correct_rows_are_still_approved(name, value, unit, ref, source, line_start, kind, flag):
    obs = _row(name, value, unit, ref, _line(source, line_start), kind=kind)
    staged = verify_single_observation(obs, DATE, source)
    assert staged.evidence_verified is True
    assert staged.decision == "approved"
    assert staged.flag_status == flag


def test_n11_ambiguous_name_still_verifies_after_human_picks_the_assay():
    obs = _row("T3", "1.15", "ng/mL", "0.60 - 1.81", _line(LAYOUT_B, "T3 |"))
    staged = verify_single_observation(obs, DATE, LAYOUT_B)
    assert staged.evidence_verified is True
    assert staged.decision == "needs_review"
    assert any(i.code == "AMBIGUOUS_ASSAY" for i in staged.issues)

    picked = apply_human_override(
        staged,
        RowOverride(row_id=staged.row_id, decision="approved", canonical_code="total_t3"),
        DATE,
        LAYOUT_B,
    )
    assert picked.evidence_verified is True
    assert picked.decision == "approved"
    assert picked.flag_status == "normal"


# ---------------------------------------------------------------- N12 ----

UNITS = (
    "Diabetes | Fasting Glucose | 90 | mg/dL | 3.9 - 5.6 mmol/L\n"
    "Diabetes | Fasting Glucose | 5.0 | mmol/L | 70 - 100 mg/dL\n"
    "Diabetes | Fasting Glucose | 91 | mg/dL | 70 - 100 mg/dL\n"
    "Liver | SGPT | 33 | U/L | Upto 40 IU/L\n"
    "Kidney | Potassium | 4.2 | mmol/L | 3.5 - 5.1 mEq/L\n"
    "Diabetes | HbA1c | 5.4 | % | <5.7 %\n"
    "Vitamins | Vitamin D | 45.5 | nmol/L | Deficient <20 ng/mL; Borderline 20-30 ng/mL; Sufficient 30-100 ng/mL\n"
    "Vitamins | Vitamin D | 45.6 | ng/mL | Deficient <20 ng/mL; Borderline 20-30 ng/mL; Sufficient 30-100 ng/mL\n"
)
GRADED_NG = "Deficient <20 ng/mL; Borderline 20-30 ng/mL; Sufficient 30-100 ng/mL"


@pytest.mark.parametrize(
    "name, value, unit, ref, line_start",
    [
        # 90 mg/dL is normal; scored against mmol/L bounds it was approved as "high"
        ("Fasting Glucose", "90", "mg/dL", "3.9 - 5.6 mmol/L", "Diabetes | Fasting Glucose | 90 "),
        # 5.0 mmol/L is normal; scored against mg/dL bounds it was approved as "low"
        ("Fasting Glucose", "5.0", "mmol/L", "70 - 100 mg/dL", "Diabetes | Fasting Glucose | 5.0 "),
        # 45.5 nmol/L is 18.2 ng/mL (deficient); scored against ng/mL bands it was approved as "normal"
        ("Vitamin D", "45.5", "nmol/L", GRADED_NG, "Vitamins | Vitamin D | 45.5 "),
    ],
)
def test_n12_range_in_another_unit_is_not_scored(name, value, unit, ref, line_start):
    obs = _row(name, value, unit, ref, _line(UNITS, line_start))
    staged = verify_single_observation(obs, DATE, UNITS)
    assert staged.decision == "needs_review"
    assert staged.flag_status == "unscored"
    issue = next(i for i in staged.issues if i.code == "UNPARSED_REFERENCE_INTERVAL")
    assert issue.severity == "blocking"
    assert unit in issue.message


@pytest.mark.parametrize(
    "name, value, unit, ref, line_start, flag",
    [
        ("Fasting Glucose", "91", "mg/dL", "70 - 100 mg/dL", "Diabetes | Fasting Glucose | 91 ", "normal"),
        # Different spelling, same conversion factor
        ("SGPT", "33", "U/L", "Upto 40 IU/L", "Liver | SGPT", "normal"),
        ("Potassium", "4.2", "mmol/L", "3.5 - 5.1 mEq/L", "Kidney | Potassium", "normal"),
        ("HbA1c", "5.4", "%", "<5.7 %", "Diabetes | HbA1c", "normal"),
        ("Vitamin D", "45.6", "ng/mL", GRADED_NG, "Vitamins | Vitamin D | 45.6 ", "normal"),
    ],
)
def test_n12_range_in_the_same_unit_is_still_scored(name, value, unit, ref, line_start, flag):
    obs = _row(name, value, unit, ref, _line(UNITS, line_start))
    staged = verify_single_observation(obs, DATE, UNITS)
    assert staged.decision == "approved"
    assert staged.flag_status == flag


def test_n12_graded_bands_keep_their_unit_and_reject_mixed_units():
    assert parse_reference_interval(GRADED_NG).unit == "ng/mL"
    assert parse_reference_interval("Deficient <20; Borderline 20-30; Sufficient 30-100").unit is None
    mixed = parse_reference_interval("Deficient <20 ng/mL; Sufficient 75-250 nmol/L")
    assert mixed.kind == "unparsed"


def test_n12_reviewer_must_edit_or_clear_a_range_in_another_unit():
    obs = _row("Fasting Glucose", "90", "mg/dL", "3.9 - 5.6 mmol/L", _line(UNITS, "Diabetes | Fasting Glucose | 90 "))
    staged = verify_single_observation(obs, DATE, UNITS)

    approved_as_is = apply_human_override(
        staged, RowOverride(row_id=staged.row_id, decision="approved"), DATE, UNITS
    )
    assert approved_as_is.decision == "needs_review"

    edited = apply_human_override(
        staged, RowOverride(row_id=staged.row_id, decision="approved", raw_ref_interval="70 - 100"), DATE, UNITS
    )
    assert edited.decision == "approved"
    assert edited.flag_status == "normal"

    cleared = apply_human_override(
        staged, RowOverride(row_id=staged.row_id, decision="approved", raw_ref_interval=""), DATE, UNITS
    )
    assert cleared.decision == "approved"
    assert cleared.flag_status == "unscored"


# An LLM may copy "3.9 - 5.6" from a line that prints "3.9 - 5.6 mmol/L". The unit on the line still counts.
DROPPED_UNIT_GLUCOSE = "Diabetes | Fasting Glucose | 90 | mg/dL | 3.9 - 5.6 mmol/L"


@pytest.mark.parametrize(
    "name, value, unit, ref, line",
    [
        ("Fasting Glucose", "90", "mg/dL", "3.9 - 5.6", DROPPED_UNIT_GLUCOSE),
        ("Fasting Glucose", "90", "mg/dL", "3.9 - 5.6", "Fasting Glucose 90 mg/dL 3.9 - 5.6 mmol/L"),
        (
            "Vitamin D",
            "45.5",
            "nmol/L",
            "Deficient <20; Borderline 20-30; Sufficient 30-100",
            "Vitamins | Vitamin D | 45.5 | nmol/L | Deficient <20; Borderline 20-30; Sufficient 30-100 ng/mL",
        ),
    ],
)
def test_n12_unit_dropped_from_the_extracted_range_is_read_from_the_line(name, value, unit, ref, line):
    staged = verify_single_observation(_row(name, value, unit, ref, line), DATE, line + "\n")
    assert staged.decision == "needs_review"
    assert staged.flag_status == "unscored"
    assert any(i.code == "UNPARSED_REFERENCE_INTERVAL" and i.severity == "blocking" for i in staged.issues)


@pytest.mark.parametrize(
    "name, value, unit, ref, line, flag",
    [
        ("Fasting Glucose", "91", "mg/dL", "70 - 100", "Diabetes | Fasting Glucose | 91 | mg/dL | 70 - 100 mg/dL", "normal"),
        ("SGPT", "33", "U/L", "Upto 40", "Liver | SGPT | 33 | U/L | Upto 40 IU/L", "normal"),
        # A flag word or trend values after the range are not units
        ("Hemoglobin", "18.2", "g/dL", "13.0 - 17.0", "Hemoglobin 18.2 g/dL 13.0 - 17.0 H", "high"),
        ("Hemoglobin", "14.4", "g/dL", "13.0 - 17.0", "Hemoglobin 14.4 g/dL 13.0 - 17.0 15.1 14.5", "normal"),
    ],
)
def test_n12_text_after_the_range_that_is_not_another_unit_is_ignored(name, value, unit, ref, line, flag):
    staged = verify_single_observation(_row(name, value, unit, ref, line), DATE, line + "\n")
    assert staged.decision == "approved"
    assert staged.flag_status == flag


def test_n12_reviewer_retyping_the_printed_range_without_its_unit_is_still_blocked():
    source = DROPPED_UNIT_GLUCOSE + "\n"
    staged = verify_single_observation(
        _row("Fasting Glucose", "90", "mg/dL", "3.9 - 5.6", DROPPED_UNIT_GLUCOSE), DATE, source
    )
    retyped = apply_human_override(
        staged, RowOverride(row_id=staged.row_id, decision="approved", raw_ref_interval="3.9 - 5.6"), DATE, source
    )
    assert retyped.decision == "needs_review"

    edited = apply_human_override(
        staged, RowOverride(row_id=staged.row_id, decision="approved", raw_ref_interval="70 - 100"), DATE, source
    )
    assert edited.decision == "approved"
    assert edited.flag_status == "normal"
