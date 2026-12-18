"""Zero-key deterministic mock LLM provider for offline reviewer runs, CI tests, and demos.

Unlike a hardcoded stub, this parser actually reads the extracted tables from the redacted
PDF text so any table-formatted lab PDF flows through the real pipeline end-to-end.
"""

from __future__ import annotations

import re
import time

from backend.schemas import (
    Citation,
    GroundedAnswer,
    LongitudinalSnapshot,
    RawExtractedObservation,
    RawReportExtraction,
)
from backend.llm.base import LLMCallResult


_DEFINITIONAL_RE = re.compile(
    r"^\s*(?:what\s+does|what\s+is\s+the\s+meaning\s+of|define)\s+['\"]?(?:diagnostic|diagnosis|prescrib\w*|dosage)['\"]?\s*(?:mean)?",
    re.I,
)
_DIAGNOSIS_PATTERNS = re.compile(
    r"\b(do i have|am i (?:diabetic|prediabetic|hypothyroid|hyperthyroid|anemic|sick|ill)|is my (?:thyroid|liver|kidney|heart|pancreas) failing|diagnos(?:e|ing|is)|prescrib\w*|dosage|dose|medication|medicine|should i (?:take|start|stop)|treat(?:ment)?|cure|start taking|statin|metformin|allopurinol)\b",
    re.I,
)


class MockLLMProvider:
    name = "mock"
    model = "lablens-deterministic-mock-v1"

    def extract_report(self, redacted_text: str) -> LLMCallResult[RawReportExtraction]:
        t0 = time.perf_counter()

        # Header metadata extraction
        first_line = ""
        for line in redacted_text.splitlines():
            s = line.strip()
            if s and not s.startswith("---"):
                first_line = s
                break

        if "—" in first_line:
            lab_part, pkg_part = [p.strip() for p in first_line.split("—", 1)]
        elif " - " in first_line:
            lab_part, pkg_part = [p.strip() for p in first_line.split(" - ", 1)]
        else:
            lab_part, pkg_part = first_line or "Unknown Lab", "Lab Panel"

        date_match = re.search(r"Collection\s*Date\s*:\s*(\d{4}-\d{2}-\d{2})", redacted_text, re.I)
        if not date_match:
            date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", redacted_text)
        collection_date = date_match.group(1) if date_match else "2026-01-01"

        observations: list[RawExtractedObservation] = []

        # Parse table blocks emitted by pdf_reader.py
        table_blocks = re.split(r"\[Page (\d+) Table\]\n", redacted_text)
        if len(table_blocks) >= 3:
            for i in range(1, len(table_blocks), 2):
                page_num = int(table_blocks[i])
                block = table_blocks[i + 1]
                lines = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.startswith("---")]
                if len(lines) < 2:
                    continue
                headers = [h.strip() for h in lines[0].split("|")]
                headers_lower = [h.lower() for h in headers]

                # Detect Layout B with Trend columns: Parameter | <date> | Units | Reference Band | Trend: <d1> | Trend: <d2>
                trend_cols: list[tuple[int, str]] = []
                for col_idx, h in enumerate(headers):
                    m_tr = re.search(r"trend\s*:\s*(\d{4}-\d{2}-\d{2})", h, re.I)
                    if m_tr:
                        trend_cols.append((col_idx, m_tr.group(1)))

                for row_line in lines[1:]:
                    cells = [c.strip() for c in row_line.split("|")]
                    if len(cells) < 4:
                        continue

                    if trend_cols and len(cells) >= 4:
                        # Layout B: [Parameter, CurrentVal, Units, RefBand, Trend1, Trend2...]
                        test_name = cells[0]
                        val = cells[1]
                        unit = cells[2]
                        ref_band = cells[3] or None
                        if val:
                            observations.append(
                                RawExtractedObservation(
                                    raw_test_name=test_name,
                                    raw_value=val,
                                    raw_unit=unit,
                                    raw_ref_interval=None if (ref_band and ref_band.lower() == "not printed") else ref_band,
                                    observation_date=collection_date,
                                    source_kind="full_report",
                                    source_page=page_num,
                                    evidence_snippet=row_line,
                                    confidence=0.96,
                                )
                            )
                        for col_idx, trend_date in trend_cols:
                            if col_idx < len(cells) and cells[col_idx]:
                                observations.append(
                                    RawExtractedObservation(
                                        raw_test_name=test_name,
                                        raw_value=cells[col_idx],
                                        raw_unit=unit,
                                        raw_ref_interval=ref_band,
                                        observation_date=trend_date,
                                        source_kind="trend_restatement",
                                        source_page=page_num,
                                        evidence_snippet=row_line,
                                        confidence=0.92,
                                    )
                                )
                    elif len(headers) >= 5 and "category" in headers_lower[0]:
                        # Layout A: [Category, Test Name, Result, Unit, Ref]
                        test_name, val, unit, ref_band = cells[1], cells[2], cells[3], cells[4]
                        observations.append(
                            RawExtractedObservation(
                                raw_test_name=test_name,
                                raw_value=val,
                                raw_unit=unit,
                                raw_ref_interval=None if ref_band.lower() == "not printed" else (ref_band or None),
                                observation_date=collection_date,
                                source_kind="full_report",
                                source_page=page_num,
                                evidence_snippet=row_line,
                                confidence=0.97,
                            )
                        )
                    else:
                        # Generic 4-column table: [Test, Observed, Unit, Ref]
                        test_name, val, unit, ref_band = cells[0], cells[1], cells[2], cells[3]
                        observations.append(
                            RawExtractedObservation(
                                raw_test_name=test_name,
                                raw_value=val,
                                raw_unit=unit,
                                raw_ref_interval=None if ref_band.lower() == "not printed" else (ref_band or None),
                                observation_date=collection_date,
                                source_kind="full_report",
                                source_page=page_num,
                                evidence_snippet=row_line,
                                confidence=0.94,
                            )
                        )

        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        prompt_tokens = max(50, len(redacted_text) // 4)
        completion_tokens = max(40, len(observations) * 28)

        return LLMCallResult(
            data=RawReportExtraction(
                lab_name=lab_part,
                package_name=pkg_part,
                collection_date=collection_date,
                observations=observations,
            ),
            provider=self.name,
            model=self.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
        )

    def answer_question(
        self,
        question: str,
        snapshot: LongitudinalSnapshot,
        mode: str = "qa",
    ) -> LLMCallResult[GroundedAnswer]:
        t0 = time.perf_counter()
        q_lower = question.lower().strip()

        # 1. Doctor-Prep Brief mode
        if mode == "brief":
            return self._build_doctor_brief(snapshot, t0)

        # 2. Strict non-diagnostic / non-prescription refusal guardrail
        if not _DEFINITIONAL_RE.search(q_lower) and _DIAGNOSIS_PATTERNS.search(q_lower):
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            return LLMCallResult(
                data=GroundedAnswer(
                    answer=(
                        "I cannot diagnose medical conditions, prescribe medication, or recommend dosages. "
                        "LabLens strictly summarizes recorded longitudinal measurements and helps you prepare "
                        "evidence-backed questions for a qualified physician."
                    ),
                    doctor_questions=[
                        "Based on my longitudinal trends, do any of my persistent out-of-range markers warrant confirmatory testing?",
                        "What lifestyle or clinical follow-up steps are appropriate given my full medical history?",
                    ],
                    citations=[],
                    refused=True,
                    abstained=False,
                    provider=self.name,
                    model=self.model,
                    latency_ms=latency_ms,
                ),
                provider=self.name,
                model=self.model,
                prompt_tokens=180,
                completion_tokens=65,
                latency_ms=latency_ms,
            )

        # 3. Check if user asks about a specific year/date and assay that wasn't measured
        year_match = re.search(r"\b(20\d{2})\b", q_lower)
        requested_year = year_match.group(1) if year_match else None

        matched_series = []
        for s in snapshot.series:
            names = [s.display_name.lower(), s.canonical_code.replace("_", " ")]
            if any(tok in q_lower for tok in names) or (
                "b12" in q_lower and s.canonical_code == "vitamin_b12"
            ) or (
                "vitamin d" in q_lower and s.canonical_code == "vitamin_d_25oh"
            ) or (
                "potassium" in q_lower and s.canonical_code == "potassium"
            ) or (
                "glucose" in q_lower and s.canonical_code == "glucose_fasting"
            ) or (
                "uric" in q_lower and s.canonical_code == "uric_acid"
            ) or (
                "triglyceride" in q_lower and s.canonical_code == "triglycerides"
            ) or (
                "sgot" in q_lower and s.canonical_code == "sgot_ast"
            ) or (
                "t3" in q_lower and s.canonical_code in {"free_t3", "total_t3"}
            ) or (
                "t4" in q_lower and s.canonical_code in {"free_t4", "total_t4"}
            ):
                matched_series.append(s)

        if matched_series:
            citations: list[Citation] = []
            lines: list[str] = []
            abstained = False

            for s in matched_series:
                if requested_year:
                    in_year = [p for p in s.points if p.collection_date.startswith(requested_year)]
                    if not in_year:
                        abstained = True
                        last_p = s.points[-1]
                        lines.append(
                            f"**{s.display_name}** was **not measured in {requested_year}** "
                            f"(absent from that report's package — not a zero or missing value). "
                            f"It was last measured on **{last_p.collection_date}** at **{last_p.raw_value} {last_p.raw_unit}** "
                            f"(report interval: `{last_p.raw_ref_interval or 'Not Printed'}`, status: `{last_p.flag_status}`)."
                        )
                        citations.append(
                            Citation(
                                report_date=last_p.collection_date,
                                canonical_code=s.canonical_code,
                                display_name=s.display_name,
                                quoted_value=last_p.raw_value,
                            )
                        )
                        continue

                pts_desc = "; ".join(
                    f"**{p.collection_date}**: `{p.raw_value} {p.raw_unit}`"
                    + (f" (converted: {p.canonical_value} {p.canonical_unit})" if p.unit_converted else "")
                    + f" vs report range `{p.raw_ref_interval or 'Not Printed'}` → `{p.flag_status}`"
                    for p in s.points
                )
                lines.append(f"**{s.display_name}** ({s.category}): {pts_desc}.")
                for p in s.points:
                    citations.append(
                        Citation(
                            report_date=p.collection_date,
                            canonical_code=s.canonical_code,
                            display_name=s.display_name,
                            quoted_value=p.raw_value,
                        )
                    )

            # Mention interval drift if relevant
            relevant_drifts = [
                d for d in snapshot.interval_drift_events if d.canonical_code in {s.canonical_code for s in matched_series}
            ]
            for d in relevant_drifts:
                lines.append(f"\n> **Reference interval drift note:** {d.example_detail}")

            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            return LLMCallResult(
                data=GroundedAnswer(
                    answer="\n\n".join(lines),
                    doctor_questions=[
                        f"Should we re-check {matched_series[0].display_name} in my next panel given the longitudinal history?",
                    ],
                    citations=citations,
                    refused=False,
                    abstained=abstained,
                    provider=self.name,
                    model=self.model,
                    latency_ms=latency_ms,
                ),
                provider=self.name,
                model=self.model,
                prompt_tokens=420,
                completion_tokens=140,
                latency_ms=latency_ms,
            )

        # 4. Ask about a completely unrecorded biomarker (e.g. Cortisol, Insulin)
        if any(k in q_lower for k in ("cortisol", "insulin", "ferritin", "testosterone", "crp", "psa")):
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            return LLMCallResult(
                data=GroundedAnswer(
                    answer=(
                        "That biomarker is **not present in any of your uploaded lab reports**. "
                        "LabLens abstains rather than guessing values that were never measured."
                    ),
                    doctor_questions=[
                        "Would adding this biomarker to my next lab panel be useful for my clinical picture?"
                    ],
                    citations=[],
                    refused=False,
                    abstained=True,
                    provider=self.name,
                    model=self.model,
                    latency_ms=latency_ms,
                ),
                provider=self.name,
                model=self.model,
                prompt_tokens=220,
                completion_tokens=60,
                latency_ms=latency_ms,
            )

        # 5. Default: grounded longitudinal overview
        return self._build_doctor_brief(snapshot, t0)

    def _build_doctor_brief(self, snapshot: LongitudinalSnapshot, t0: float) -> LLMCallResult[GroundedAnswer]:
        citations: list[Citation] = []
        sections: list[str] = []

        if not snapshot.series:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            return LLMCallResult(
                data=GroundedAnswer(
                    answer="No committed lab reports are stored yet. Upload and commit a lab report to generate a Doctor-Prep Brief.",
                    doctor_questions=[],
                    citations=[],
                    abstained=True,
                    provider=self.name,
                    model=self.model,
                    latency_ms=latency_ms,
                ),
                provider=self.name,
                model=self.model,
                prompt_tokens=80,
                completion_tokens=30,
                latency_ms=latency_ms,
            )

        sections.append(
            f"### Longitudinal Record Summary ({len(snapshot.report_dates)} dates: {', '.join(snapshot.report_dates)})"
        )

        if snapshot.persistent_flags:
            bullet_lines = []
            for pf in snapshot.persistent_flags[:6]:
                bullet_lines.append(
                    f"- **{pf['display_name']}**: out of range in **{pf['out_of_range_count']}/{pf['measured_count']}** tests "
                    f"(latest on **{pf['latest_date']}**: `{pf['latest_value']} {pf['latest_unit']}` vs `{pf['latest_interval']}` → `{pf['latest_flag']}`)."
                )
                citations.append(
                    Citation(
                        report_date=pf["latest_date"],
                        canonical_code=pf["canonical_code"],
                        display_name=pf["display_name"],
                        quoted_value=pf["latest_value"],
                    )
                )
            sections.append("**Persistent Out-of-Range Markers (non-diagnostic observations):**\n" + "\n".join(bullet_lines))

        if snapshot.interval_drift_events:
            drift_lines = [f"- **{d.display_name}**: {d.example_detail}" for d in snapshot.interval_drift_events[:4]]
            sections.append("**Lab Reference Interval Changes Preserved:**\n" + "\n".join(drift_lines))

        if snapshot.not_measured_in_latest:
            nm_lines = []
            for item in snapshot.not_measured_in_latest[:5]:
                panel_date = item.get("latest_report_date") or snapshot.report_dates[-1]
                nm_lines.append(
                    f"- **{item['display_name']}**: not included in latest full panel ({panel_date}); "
                    f"last measured **{item['last_measured_date']}** at `{item['last_value']} {item['last_unit']}`."
                )
                citations.append(
                    Citation(
                        report_date=item["last_measured_date"],
                        canonical_code=item["canonical_code"],
                        display_name=item["display_name"],
                        quoted_value=item["last_value"],
                    )
                )
            sections.append("**Not Measured in Latest Package (not missing data):**\n" + "\n".join(nm_lines))

        if not citations and snapshot.series:
            first_s = snapshot.series[0]
            last_p = first_s.points[-1]
            sections.append(
                f"- **{first_s.display_name}**: `{last_p.raw_value} {last_p.raw_unit}` on **{last_p.collection_date}** (`{last_p.flag_status}`)."
            )
            citations.append(
                Citation(
                    report_date=last_p.collection_date,
                    canonical_code=first_s.canonical_code,
                    display_name=first_s.display_name,
                    quoted_value=last_p.raw_value,
                )
            )

        doctor_questions: list[str] = []
        if snapshot.persistent_flags:
            top_names = ", ".join(pf["display_name"] for pf in snapshot.persistent_flags[:3])
            doctor_questions.append(
                f"Several markers ({top_names}) stayed outside their report intervals across multiple panels — which ones merit priority follow-up?"
            )
        if snapshot.interval_drift_events:
            drift_names = ", ".join(d.display_name for d in snapshot.interval_drift_events[:2])
            doctor_questions.append(
                f"Lab reference intervals shifted across reports for {drift_names} — how should we interpret those values together?"
            )
        if snapshot.not_measured_in_latest:
            omitted_names = ", ".join(item["display_name"] for item in snapshot.not_measured_in_latest[:3])
            doctor_questions.append(
                f"Because my newest panel omitted {omitted_names}, should we include any of them in my next draw?"
            )
        if snapshot.assay_splits_preserved:
            split_desc = "; ".join(" vs ".join(sp["separate_series"]) for sp in snapshot.assay_splits_preserved[:2])
            doctor_questions.append(
                f"My panels switched between distinct assays ({split_desc}) — which assay do you prefer for consistent longitudinal tracking?"
            )
        if len(doctor_questions) < 2:
            doctor_questions.append(
                "Based on my recorded lab history, are there any trends or repeat tests you recommend for my next visit?"
            )
        if len(doctor_questions) < 2:
            doctor_questions.append(
                "What follow-up schedule makes sense for tracking these markers over time?"
            )

        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return LLMCallResult(
            data=GroundedAnswer(
                answer="\n\n".join(sections),
                doctor_questions=doctor_questions,
                citations=citations,
                refused=False,
                abstained=False,
                provider=self.name,
                model=self.model,
                latency_ms=latency_ms,
            ),
            provider=self.name,
            model=self.model,
            prompt_tokens=620,
            completion_tokens=240,
            latency_ms=latency_ms,
        )
