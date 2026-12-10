"""Generate realistic, 100% synthetic medical lab report PDFs for LabLens demos and evals.

Zero real personal health information is used. Every patient name, contact, accession ID,
and lab brand is fictional, while the structural edge cases mirror real multi-year lab data:
  1. Per-report reference interval drift (Potassium, SGOT, HDL, Chol:HDL, Vitamin D)
  2. Assay anti-collision (Free T3/T4 vs Total T3/T4 vs ambiguous "T3")
  3. Provenance-aware merge (Smart Report trend column restating an older date with fewer rows)
  4. Unit conversion (Fasting Glucose in mmol/L vs mg/dL)
  5. Censored (<10.00), qualitative (Negative / 1+), and un-ranged (MCH) results
  6. Failure fixtures: ambiguous/unmapped rows (HITL trigger) + textless scanned PDF (fail closed)
"""

from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.pdfgen import canvas


OUTPUT_DIR = Path(__file__).parent / "pdfs"


def _header_block(styles, lab_name: str, package: str, date_str: str, accession: str, layout_note: str):
    title_style = ParagraphStyle(
        "LabTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle("Meta", parent=styles["Normal"], fontSize=9, leading=13)
    return [
        Paragraph(f"{lab_name} — {package}", title_style),
        Paragraph(
            f"Patient Name: Aarav Mehta | Age/Gender: 32 Years / Male | Phone: +91-98765-43210 | "
            f"Email: aarav.mehta.demo@example.com<br/>"
            f"DOB: 1994-03-14 | Referred By: Dr. Priya Nair | Accession ID: {accession} | "
            f"Collection Date: {date_str} | Format: {layout_note}",
            meta_style,
        ),
        Spacer(1, 5 * mm),
    ]


def _styled_table(rows, col_widths, header_bg="#1e293b"):
    tbl = Table(rows, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_bg)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


def build_2024_01_apex_comprehensive(path: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm)
    styles = getSampleStyleSheet()
    story = _header_block(
        styles,
        lab_name="Apex Diagnostics Labs",
        package="Comprehensive Health Panel",
        date_str="2024-01-17",
        accession="APX-2024-1042",
        layout_note="Layout A - Important Parameters Grid",
    )

    rows = [
        ["Category", "Test Name", "Result", "Unit", "Biological Reference Interval"],
        ["CBC", "Hemoglobin", "15.4", "g/dL", "13.0 - 17.0"],
        ["CBC", "MCH", "32.2", "pg", "Not Printed"],
        ["CBC", "Lymphocytes", "40.5", "%", "20.0 - 40.0"],
        ["Diabetes", "Glucose - Fasting", "96", "mg/dL", "70 - 99"],
        ["Diabetes", "Glycosylated Hemoglobin (HbA1c)", "5.2", "%", "4.0 - 5.6"],
        ["Kidney", "Potassium", "4.8", "mmol/L", "3.5 - 5.5"],
        ["Kidney", "Uric Acid", "8.9", "mg/dL", "3.5 - 7.2"],
        ["Lipid", "Cholesterol - Total", "186", "mg/dL", "<= 199.9"],
        ["Lipid", "Triglycerides", "212", "mg/dL", "<= 149.9"],
        ["Lipid", "Cholesterol - HDL", "36.0", "mg/dL", ">= 39.9"],
        ["Lipid", "Cholesterol - LDL", "108", "mg/dL", "<= 99.9"],
        ["Lipid", "Non-HDL Cholesterol", "150", "mg/dL", "<= 129.9"],
        ["Cardiac", "Lipoprotein (a)", "<10.00", "mg/dL", "0 - 29"],
        ["Liver", "Aspartate Transaminase (SGOT)", "31", "U/L", "0 - 34"],
        ["Liver", "Alanine Transaminase (SGPT)", "51", "U/L", "10 - 49"],
        ["Vitamins", "Vitamin D (25-OH)", "45.5", "ng/mL", "Deficient <20; Borderline 20-30; Sufficient 30-100"],
        ["Vitamins", "Vitamin B12", "262", "pg/mL", "211 - 911"],
        ["Thyroid", "Free T3", "3.28", "pg/mL", "2.3 - 4.2"],
        ["Thyroid", "Free T4", "1.27", "ng/dL", "0.89 - 1.76"],
        ["Thyroid", "Thyroid Stimulating Hormone (TSH)", "5.24", "uIU/mL", "0.55 - 4.78"],
        ["Urine", "Urine Glucose", "Negative", "", "Negative"],
    ]
    story.append(_styled_table(rows, [24 * mm, 58 * mm, 20 * mm, 20 * mm, 58 * mm]))
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph("Note: MCH flagged 'please correlate clinically' without a printed lab reference band.", styles["Normal"]))
    doc.build(story)


def build_2024_10_apex_smart(path: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm)
    styles = getSampleStyleSheet()
    story = _header_block(
        styles,
        lab_name="Apex Diagnostics Labs",
        package="Comprehensive Smart Panel",
        date_str="2024-10-18",
        accession="APX-2024-8821",
        layout_note="Layout A - Smart Report",
    )

    rows = [
        ["Category", "Test Name", "Result", "Unit", "Biological Reference Interval"],
        ["CBC", "Hemoglobin", "14.5", "g/dL", "13.0 - 17.0"],
        ["CBC", "Lymphocytes", "43.8", "%", "20.0 - 40.0"],
        ["Diabetes", "Glucose - Fasting", "94", "mg/dL", "70 - 99"],
        ["Diabetes", "Glycosylated Hemoglobin (HbA1c)", "5.1", "%", "4.0 - 5.6"],
        ["Kidney", "Potassium", "5.2", "mmol/L", "3.5 - 5.5"],
        ["Kidney", "Uric Acid", "8.4", "mg/dL", "3.5 - 7.2"],
        ["Lipid", "Cholesterol - Total", "188", "mg/dL", "<= 199.9"],
        ["Lipid", "Triglycerides", "174", "mg/dL", "<= 149.9"],
        ["Lipid", "Cholesterol - HDL", "42.5", "mg/dL", ">= 39.9"],
        ["Lipid", "Cholesterol - LDL", "112", "mg/dL", "<= 99.9"],
        ["Lipid", "Non-HDL Cholesterol", "145.5", "mg/dL", "<= 129.9"],
        ["Lipid", "Cholesterol : HDL Ratio", "4.42", "ratio", "3.5 - 4.5"],
        ["Liver", "Aspartate Transaminase (SGOT)", "24", "U/L", "0 - 34"],
        ["Liver", "Alanine Transaminase (SGPT)", "33", "U/L", "10 - 49"],
        ["Vitamins", "Vitamin D (25-OH)", "26.2", "ng/mL", "20 - 100"],
        ["Vitamins", "Vitamin B12", "282", "pg/mL", "211 - 911"],
        ["Thyroid", "Free T3", "3.21", "pg/mL", "2.3 - 4.2"],
        ["Thyroid", "Free T4", "1.24", "ng/dL", "0.89 - 1.76"],
        ["Thyroid", "Thyroid Stimulating Hormone (TSH)", "5.12", "uIU/mL", "0.55 - 4.78"],
        ["Urine", "Urine Blood", "1+", "", "Negative"],
    ]
    story.append(_styled_table(rows, [24 * mm, 58 * mm, 20 * mm, 20 * mm, 58 * mm]))
    doc.build(story)


def build_2026_07_metrolab_gold(path: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm)
    styles = getSampleStyleSheet()
    story = _header_block(
        styles,
        lab_name="MetroLab Diagnostics",
        package="Gold Wellness Package",
        date_str="2026-07-30",
        accession="MTL-2026-5590",
        layout_note="Layout B - Redesigned Doctor Summary with Historical Trends Column",
    )

    story.append(Paragraph("<b>Doctor Summary — Current Panel (2026-07-30)</b>", styles["Heading3"]))
    rows = [
        ["Parameter", "2026-07-30", "Units", "Reference Band", "Trend: 2025-07-10", "Trend: 2024-10-18"],
        ["Hemoglobin", "14.4", "g/dL", "13.0 - 17.0", "15.1", "14.5"],
        ["Lymphocytes", "48.2", "%", "20.0 - 40.0", "41.2", "43.8"],
        ["Fasting Plasma Glucose", "6.33", "mmol/L", "3.89 - 5.50", "5.94", ""],
        ["HbA1c", "5.3", "%", "4.0 - 5.6", "5.2", "5.1"],
        ["Serum Potassium", "4.2", "mmol/L", "3.5 - 5.1", "4.5", "5.2"],
        ["Uric Acid", "8.1", "mg/dL", "3.5 - 7.2", "8.7", "8.4"],
        ["Total Cholesterol", "172", "mg/dL", "<= 199.9", "185", "188"],
        ["Triglycerides", "224", "mg/dL", "<= 149.9", "198", "174"],
        ["HDL Cholesterol", "31.0", "mg/dL", ">= 39.5", "38.0", "42.5"],
        ["LDL Cholesterol", "96", "mg/dL", "<= 99.9", "109", "112"],
        ["Non-HDL Cholesterol", "141", "mg/dL", "<= 129.9", "147", "145.5"],
        ["Cholesterol : HDL Ratio", "5.55", "ratio", "0 - 5.0", "4.87", "4.42"],
        ["SGOT (AST)", "34.0", "U/L", "0 - 33.9", "29", "24"],
        ["SGPT (ALT)", "84", "U/L", "10 - 49", "62", "33"],
        ["T3, Total", "1.06", "ng/mL", "0.60 - 1.81", "", ""],
        ["T4, Total", "9.3", "ug/dL", "4.5 - 12.6", "", ""],
        ["TSH - Ultra Sensitive", "4.56", "uIU/mL", "0.55 - 4.78", "5.35", "5.12"],
    ]
    story.append(_styled_table(rows, [45 * mm, 20 * mm, 18 * mm, 29 * mm, 34 * mm, 34 * mm], header_bg="#0f766e"))
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(
            "Package Note: Gold Wellness Package measures Total T3/T4 (not Free T3/T4) and does not include "
            "Vitamin D, Vitamin B12, or Lipoprotein (a). Fasting Glucose is reported in SI units (mmol/L).",
            styles["Normal"],
        )
    )
    doc.build(story)


def build_failure_ambiguous_report(path: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm)
    styles = getSampleStyleSheet()
    story = _header_block(
        styles,
        lab_name="QuickCheck Clinic",
        package="Ad-Hoc Lab Printout",
        date_str="2026-09-15",
        accession="QCK-2026-0099",
        layout_note="Partial / Ambiguous Clinic Slip",
    )

    rows = [
        ["Test", "Observed", "Unit", "Reference Range"],
        ["Hemoglobin", "14.8", "g/dL", "13.0 - 17.0"],
        ["T3", "1.15", "ng/mL", "0.60 - 1.81"],
        ["Fasting Glucose", "5.8", "weird_u", "3.89 - 5.50"],
        ["Serum Zymogen-X", "42.0", "arbU/L", "10 - 50"],
    ]
    story.append(_styled_table(rows, [55 * mm, 30 * mm, 30 * mm, 65 * mm], header_bg="#9a3412"))
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(
            "Deliberate failure-mode fixture: 'T3' omits Free vs Total, 'weird_u' is an unrecognized unit, "
            "and 'Serum Zymogen-X' is not in the canonical assay registry.",
            styles["Normal"],
        )
    )
    doc.build(story)


def build_failure_scanned_no_text(path: Path) -> None:
    """Create a valid PDF with drawn graphics only (zero extractable text) to simulate a scanned image PDF."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setStrokeColor(colors.HexColor("#64748b"))
    c.setFillColor(colors.HexColor("#f1f5f9"))
    c.rect(40, 500, 515, 260, stroke=1, fill=1)
    c.line(40, 720, 555, 720)
    c.line(40, 680, 555, 680)
    c.line(40, 640, 555, 640)
    c.showPage()
    c.save()


def generate_all(output_dir: Path = OUTPUT_DIR) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    builders = [
        ("2024_01_apex_comprehensive.pdf", build_2024_01_apex_comprehensive),
        ("2024_10_apex_smart.pdf", build_2024_10_apex_smart),
        ("2026_07_metrolab_gold.pdf", build_2026_07_metrolab_gold),
        ("failure_ambiguous_report.pdf", build_failure_ambiguous_report),
        ("failure_scanned_no_text.pdf", build_failure_scanned_no_text),
    ]
    paths: list[Path] = []
    for filename, fn in builders:
        target = output_dir / filename
        fn(target)
        paths.append(target)
    return paths


if __name__ == "__main__":
    created = generate_all()
    for p in created:
        print(f"Generated: {p}")
