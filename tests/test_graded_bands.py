"""Graded reference scales: band labels and band bounds are read the way the report prints them."""

from __future__ import annotations

import pytest

from backend.domain.intervals import evaluate_observation, parse_observed_value, parse_reference_interval


def _flag(value: str, interval: str) -> str:
    return evaluate_observation(parse_observed_value(value), parse_reference_interval(interval))[0]


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Insufficient", "borderline"),  # must not match "sufficient" inside it
        ("Abnormal", "abnormal"),  # must not match "normal" inside it
        ("Undesirable", "abnormal"),  # must not match "desirable" inside it
        ("Below normal", "low"),
        ("Above normal", "high"),
        ("Sufficient", "normal"),
        ("Desirable", "normal"),
        ("Borderline high", "borderline"),
        ("Deficient", "low"),
        ("Deficiency", "low"),
        ("Very low", "low"),
        ("Toxicity", "high"),
        ("Unlabelled", "unscored"),
    ],
)
def test_band_label_is_classified_by_whole_word(label: str, expected: str):
    # The value 15 falls in the first band, so the result is that band's status.
    assert _flag("15", f"{label} 10-20; Filler 50-60") == expected


VIT_D = "Deficient <20; Insufficient 20-30; Sufficient 30-100; Toxicity >100"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("19.9", "low"),
        ("20", "borderline"),  # "<20" excludes 20, so 20 belongs to "Insufficient 20-30"
        ("25", "borderline"),
        ("45.5", "normal"),
        ("100", "normal"),  # "30-100" includes 100
        ("100.1", "high"),  # ">100" excludes 100
    ],
)
def test_vitamin_d_graded_scale_respects_strict_bounds(value: str, expected: str):
    assert _flag(value, VIT_D) == expected


def test_inclusive_band_bounds_are_kept():
    lipid = "Desirable <=200; Borderline high 201-239; High >=240"
    assert _flag("200", lipid) == "normal"
    assert _flag("240", lipid) == "high"
