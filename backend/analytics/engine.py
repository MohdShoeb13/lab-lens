"""Deterministic longitudinal analytics engine (ZERO LLM).

Computes exact multi-report series, persistent flags, counterfactual reference-interval
drift audits, anti-collision assay splits, not-measured-in-latest markers, and unscored rows.
"""

from __future__ import annotations

from collections import defaultdict
import math

from backend.domain.intervals import (
    evaluate_observation,
    parse_observed_value,
    parse_reference_interval,
)
from backend.domain.registry import AssayRegistry, get_registry
from backend.schemas import (
    AssaySeries,
    IntervalDriftEvent,
    LongitudinalPoint,
    LongitudinalSnapshot,
)
from backend.storage.repository import LabLensRepository


ABNORMAL_FLAGS = {"high", "low", "borderline", "abnormal"}


def _norm_interval(raw: str | None) -> str:
    if not raw:
        return ""
    return " ".join(raw.replace("—", "-").replace("–", "-").split()).strip()


def _intervals_equivalent(p_prev: LongitudinalPoint, p_next: LongitudinalPoint) -> bool:
    """Compare two reference intervals, using a rounding tolerance when units differ."""
    unit_prev = p_prev.raw_unit.strip().lower().replace("μ", "µ")
    unit_next = p_next.raw_unit.strip().lower().replace("μ", "µ")
    if unit_prev != unit_next:
        low_match = (
            (p_prev.canonical_ref_low is None and p_next.canonical_ref_low is None)
            or (
                p_prev.canonical_ref_low is not None
                and p_next.canonical_ref_low is not None
                and math.isclose(p_prev.canonical_ref_low, p_next.canonical_ref_low, rel_tol=0.02, abs_tol=0.15)
            )
        )
        high_match = (
            (p_prev.canonical_ref_high is None and p_next.canonical_ref_high is None)
            or (
                p_prev.canonical_ref_high is not None
                and p_next.canonical_ref_high is not None
                and math.isclose(p_prev.canonical_ref_high, p_next.canonical_ref_high, rel_tol=0.02, abs_tol=0.15)
            )
        )
        if (
            (p_prev.canonical_ref_low is not None or p_prev.canonical_ref_high is not None)
            and low_match
            and high_match
        ):
            return True
    return _norm_interval(p_prev.raw_ref_interval) == _norm_interval(p_next.raw_ref_interval)


def _latest_panel_date(obs_rows: list[dict], report_dates: list[str]) -> str | None:
    """Pick the latest comprehensive full-report date rather than a single-test follow-up printout."""
    if not report_dates:
        return None
    full_counts: dict[str, int] = defaultdict(int)
    for row in obs_rows:
        if row.get("source_kind") == "full_report":
            full_counts[row["collection_date"]] += 1
    if not full_counts:
        return report_dates[-1]
    max_panel = max(full_counts.values())
    min_comprehensive = max(3, max_panel // 3)
    comprehensive_dates = sorted(d for d, cnt in full_counts.items() if cnt >= min_comprehensive)
    if comprehensive_dates:
        return comprehensive_dates[-1]
    return sorted(full_counts.keys())[-1]


def build_longitudinal_snapshot(
    repo: LabLensRepository,
    registry: AssayRegistry | None = None,
    persistent_threshold: int = 2,
) -> LongitudinalSnapshot:
    reg = registry or get_registry()
    obs_rows = repo.fetch_all_observations()
    reports = repo.fetch_all_reports()

    report_dates = sorted({r["collection_date"] for r in obs_rows})
    latest_date = _latest_panel_date(obs_rows, report_dates)

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in obs_rows:
        grouped[row["canonical_code"]].append(row)

    series_list: list[AssaySeries] = []
    persistent_flags: list[dict] = []
    interval_drift_events: list[IntervalDriftEvent] = []
    not_measured_in_latest: list[dict] = []
    unscored_observations: list[dict] = []
    anti_collision_groups: dict[str, list[str]] = defaultdict(list)

    for code, rows in grouped.items():
        rows_sorted = sorted(rows, key=lambda r: r["collection_date"])
        assay_def = reg.get(code)
        display_name = assay_def.display_name if assay_def else rows_sorted[-1]["display_name"]
        category = assay_def.category if assay_def else rows_sorted[-1]["category"]
        canonical_unit = assay_def.canonical_unit if assay_def else rows_sorted[-1]["canonical_unit"]
        value_kind = assay_def.value_kind if assay_def else "numeric"
        anti_group = assay_def.anti_collision_group if assay_def else None

        if anti_group:
            anti_collision_groups[anti_group].append(display_name)

        points: list[LongitudinalPoint] = []
        for r in rows_sorted:
            pt = LongitudinalPoint(
                report_id=r["report_id"],
                collection_date=r["collection_date"],
                lab_name=r["lab_name"],
                package_name=r["package_name"],
                source_kind=r["source_kind"],
                raw_value=r["raw_value"],
                canonical_value=r["canonical_value"],
                raw_unit=r["raw_unit"],
                canonical_unit=r["canonical_unit"],
                unit_converted=bool(r["unit_converted"]),
                raw_ref_interval=r["raw_ref_interval"],
                canonical_ref_low=r["canonical_ref_low"],
                canonical_ref_high=r["canonical_ref_high"],
                flag_status=r["flag_status"],
                flag_reason=r["flag_reason"],
                evidence_snippet=r["evidence_snippet"],
                source_page=int(r["source_page"]),
            )
            points.append(pt)
            if pt.flag_status == "unscored":
                unscored_observations.append(
                    {
                        "canonical_code": code,
                        "display_name": display_name,
                        "collection_date": pt.collection_date,
                        "raw_value": pt.raw_value,
                        "raw_unit": pt.raw_unit,
                        "reason": pt.flag_reason,
                    }
                )

        # Detect reference interval drift across full_report observations (and counterfactual flip!)
        has_drift = False
        full_points = [p for p in points if p.raw_ref_interval and p.source_kind == "full_report"]
        for i in range(len(full_points) - 1):
            p_prev = full_points[i]
            p_next = full_points[i + 1]
            if not _intervals_equivalent(p_prev, p_next):
                has_drift = True
                # Counterfactual check: would judging p_prev by p_next's interval (or vice versa) falsely flip status?
                prev_parsed_val = parse_observed_value(p_prev.raw_value)
                next_parsed_val = parse_observed_value(p_next.raw_value)
                next_scale = 1.0
                prev_scale = 1.0
                if assay_def:
                    next_scale = reg.conversion_factor(assay_def, p_next.raw_unit) or 1.0
                    prev_scale = reg.conversion_factor(assay_def, p_prev.raw_unit) or 1.0

                next_int = parse_reference_interval(p_next.raw_ref_interval, scale_factor=next_scale)
                prev_int = parse_reference_interval(p_prev.raw_ref_interval, scale_factor=prev_scale)

                hyp_prev_flag, _ = evaluate_observation(prev_parsed_val, next_int, p_prev.canonical_value)
                hyp_next_flag, _ = evaluate_observation(next_parsed_val, prev_int, p_next.canonical_value)

                # Never count an unscored status on either side as a prevented false flag.
                prev_flipped = (
                    p_prev.flag_status != "unscored"
                    and hyp_prev_flag != "unscored"
                    and hyp_prev_flag != p_prev.flag_status
                )
                next_flipped = (
                    p_next.flag_status != "unscored"
                    and hyp_next_flag != "unscored"
                    and hyp_next_flag != p_next.flag_status
                )
                flip_prevented = prev_flipped or next_flipped

                if prev_flipped:
                    detail = (
                        f"Interval changed from '{p_prev.raw_ref_interval}' ({p_prev.collection_date}) to "
                        f"'{p_next.raw_ref_interval}' ({p_next.collection_date}). "
                        f"Retroactive mis-flag prevented: {p_prev.collection_date}'s value {p_prev.raw_value} "
                        f"was '{p_prev.flag_status}' on its own report, but would falsely flip to '{hyp_prev_flag}' "
                        f"under {p_next.collection_date}'s interval."
                    )
                elif next_flipped:
                    detail = (
                        f"Interval changed from '{p_prev.raw_ref_interval}' ({p_prev.collection_date}) to "
                        f"'{p_next.raw_ref_interval}' ({p_next.collection_date}). "
                        f"Mis-flag prevented: {p_next.collection_date}'s value {p_next.raw_value} is "
                        f"'{p_next.flag_status}' on its own report, whereas {p_prev.collection_date}'s interval "
                        f"would have scored it '{hyp_next_flag}'."
                    )
                else:
                    detail = (
                        f"Interval shifted from '{p_prev.raw_ref_interval}' ({p_prev.collection_date}) "
                        f"to '{p_next.raw_ref_interval}' ({p_next.collection_date})."
                    )

                interval_drift_events.append(
                    IntervalDriftEvent(
                        canonical_code=code,
                        display_name=display_name,
                        earlier_date=p_prev.collection_date,
                        earlier_interval=p_prev.raw_ref_interval or "",
                        later_date=p_next.collection_date,
                        later_interval=p_next.raw_ref_interval or "",
                        retroactive_flip_prevented=flip_prevented,
                        example_detail=detail,
                    )
                )

        oor_count = sum(1 for p in points if p.flag_status in ABNORMAL_FLAGS)
        trailing_oor = 0
        for p in reversed(points):
            if p.flag_status in ABNORMAL_FLAGS:
                trailing_oor += 1
            else:
                break
        is_persistent = trailing_oor >= persistent_threshold
        not_in_latest = bool(latest_date and all(p.collection_date < latest_date for p in points))

        series_obj = AssaySeries(
            canonical_code=code,
            display_name=display_name,
            category=category,
            canonical_unit=canonical_unit,
            value_kind=value_kind,  # type: ignore[arg-type]
            anti_collision_group=anti_group,
            points=points,
            latest_flag=points[-1].flag_status,
            persistent_out_of_range=is_persistent,
            out_of_range_count=oor_count,
            measured_count=len(points),
            not_measured_in_latest=not_in_latest,
            has_interval_drift=has_drift,
        )
        series_list.append(series_obj)

        if is_persistent:
            latest_pt = points[-1]
            persistent_flags.append(
                {
                    "canonical_code": code,
                    "display_name": display_name,
                    "category": category,
                    "out_of_range_count": oor_count,
                    "measured_count": len(points),
                    "latest_date": latest_pt.collection_date,
                    "latest_value": latest_pt.raw_value,
                    "latest_unit": latest_pt.raw_unit,
                    "latest_interval": latest_pt.raw_ref_interval or "Not Printed",
                    "latest_flag": latest_pt.flag_status,
                }
            )

        if not_in_latest:
            last_pt = points[-1]
            not_measured_in_latest.append(
                {
                    "canonical_code": code,
                    "display_name": display_name,
                    "category": category,
                    "last_measured_date": last_pt.collection_date,
                    "last_value": last_pt.raw_value,
                    "last_unit": last_pt.raw_unit,
                    "latest_report_date": latest_date,
                }
            )

    assay_splits_preserved = [
        {
            "group": grp,
            "separate_series": sorted(set(names)),
            "reason": "Distinct clinical assays kept as separate series to prevent scale/method corruption.",
        }
        for grp, names in anti_collision_groups.items()
        if len(set(names)) > 1
    ]

    series_list.sort(key=lambda s: (s.category, s.display_name))
    persistent_flags.sort(key=lambda x: (-x["out_of_range_count"], x["display_name"]))

    return LongitudinalSnapshot(
        report_dates=report_dates,
        reports=reports,
        series=series_list,
        persistent_flags=persistent_flags,
        interval_drift_events=interval_drift_events,
        assay_splits_preserved=assay_splits_preserved,
        not_measured_in_latest=not_measured_in_latest,
        unscored_observations=unscored_observations,
    )
