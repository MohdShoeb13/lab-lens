"""Deterministic PDF text & table reader using pdfplumber.

Fails closed on corrupted PDFs or image-only scanned PDFs (0 extractable characters)
so the downstream LLM never receives empty text and never hallucinates biomarkers.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import pdfplumber


class PDFExtractionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ExtractedPDFDocument:
    filename: str
    page_count: int
    pages_text: list[str]
    tables_markdown: list[str]
    combined_text: str


MIN_EXTRACTABLE_CHARS = 40


def extract_pdf_bytes(pdf_bytes: bytes, filename: str) -> ExtractedPDFDocument:
    if not pdf_bytes or not pdf_bytes.lstrip().startswith(b"%PDF"):
        raise PDFExtractionError(
            code="CORRUPTED_PDF",
            message=f"File '{filename}' is not a valid PDF header.",
        )

    try:
        pages_text: list[str] = []
        tables_md: list[str] = []
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                raise PDFExtractionError(
                    code="EMPTY_PDF",
                    message=f"PDF '{filename}' contains zero pages.",
                )
            for idx, page in enumerate(pdf.pages, start=1):
                txt = (page.extract_text() or "").strip()
                pages_text.append(txt)
                page_norm_lines = [" ".join(ln.split()) for ln in txt.splitlines() if ln.strip()]
                extracted_tables = page.extract_tables() or []
                for tbl in extracted_tables:
                    cleaned_rows = []
                    for row in tbl:
                        if not row:
                            continue
                        cells = [(c or "").replace("\n", " ").strip() for c in row]
                        if any(cells):
                            # Recover clipped trailing cell text from the full page text line when
                            # pdfplumber's column boundary cuts off an overflowing last cell.
                            if len(cells) >= 3 and cells[-1]:
                                joined = " ".join(c for c in cells if c)
                                prefix = joined + " "
                                for p_line in page_norm_lines:
                                    if p_line.startswith(prefix):
                                        suffix = p_line[len(joined) :].strip()
                                        if suffix:
                                            cells[-1] = f"{cells[-1]} {suffix}"
                                        break
                            cleaned_rows.append(" | ".join(cells))
                    if cleaned_rows:
                        tables_md.append(f"[Page {idx} Table]\n" + "\n".join(cleaned_rows))
    except PDFExtractionError:
        raise
    except Exception as exc:
        raise PDFExtractionError(
            code="CORRUPTED_PDF",
            message="Could not parse the uploaded PDF. Ensure it is a valid, unencrypted PDF file.",
        ) from exc

    total_chars = sum(len(p) for p in pages_text)
    if total_chars < MIN_EXTRACTABLE_CHARS:
        raise PDFExtractionError(
            code="UNREADABLE_SCANNED_PDF",
            message=(
                f"PDF '{filename}' contains only {total_chars} extractable characters (likely a scanned image). "
                "LabLens fails closed instead of guessing; please upload a text-selectable lab PDF."
            ),
        )

    sections: list[str] = []
    for idx, txt in enumerate(pages_text, start=1):
        sections.append(f"--- PAGE {idx} ---\n{txt}")
    if tables_md:
        sections.append("--- EXTRACTED TABLES ---\n" + "\n\n".join(tables_md))

    return ExtractedPDFDocument(
        filename=filename,
        page_count=page_count,
        pages_text=pages_text,
        tables_markdown=tables_md,
        combined_text="\n\n".join(sections),
    )
