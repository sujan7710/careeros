"""PDF text extraction helper preserving page boundaries and detecting OCR_REQUIRED PDFs."""

import io
import logging
from dataclasses import dataclass, field

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.models.enums import DocumentExtractionStatus

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PdfPageContent:
    """Extracted text and blank-page flag for a single 1-indexed PDF page."""

    page_number: int
    text: str
    is_blank: bool
    char_count: int


@dataclass(slots=True)
class PdfExtractionResult:
    """Aggregate PDF extraction result with optional page-level breakdown."""

    status: DocumentExtractionStatus
    extracted_text: str | None
    page_count: int | None = None
    pages: list[PdfPageContent] = field(default_factory=list)
    blank_page_numbers: list[int] = field(default_factory=list)
    error_message: str | None = None


def extract_pdf_pages(pdf_bytes: bytes) -> PdfExtractionResult:
    """Extract embedded text page-by-page while preserving 1-indexed page numbers.

    - Original PDF bytes are never modified or deleted.
    - Blank / image-only pages are detected and listed in `blank_page_numbers`.
    - If every page yields no text, status is `DocumentExtractionStatus.OCR_REQUIRED`.
    - Extraction failures return `DocumentExtractionStatus.FAILED` with error details.
    """
    if not pdf_bytes:
        return PdfExtractionResult(
            status=DocumentExtractionStatus.FAILED,
            extracted_text=None,
            error_message="Empty PDF byte payload.",
        )

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages: list[PdfPageContent] = []
        non_empty_texts: list[str] = []
        blank_pages: list[int] = []

        for idx, page in enumerate(reader.pages, start=1):
            raw_text = page.extract_text() or ""
            cleaned = raw_text.strip()
            is_blank = len(cleaned) == 0
            pages.append(
                PdfPageContent(
                    page_number=idx,
                    text=cleaned,
                    is_blank=is_blank,
                    char_count=len(cleaned),
                )
            )
            if is_blank:
                blank_pages.append(idx)
            else:
                non_empty_texts.append(cleaned)

        combined = "\n\n".join(non_empty_texts).strip()
        if not combined:
            return PdfExtractionResult(
                status=DocumentExtractionStatus.OCR_REQUIRED,
                extracted_text=None,
                page_count=len(pages),
                pages=pages,
                blank_page_numbers=blank_pages,
            )

        return PdfExtractionResult(
            status=DocumentExtractionStatus.EXTRACTED,
            extracted_text=combined,
            page_count=len(pages),
            pages=pages,
            blank_page_numbers=blank_pages,
        )
    except (PdfReadError, ValueError, Exception) as exc:
        logger.warning("PDF page extraction failed: %s", exc.__class__.__name__)
        return PdfExtractionResult(
            status=DocumentExtractionStatus.FAILED,
            extracted_text=None,
            error_message=f"PDF extraction failed: {exc.__class__.__name__}: {exc}",
        )


def extract_pdf_text(pdf_bytes: bytes) -> PdfExtractionResult:
    """Backward-compatible helper delegating to page-aware `extract_pdf_pages`."""
    return extract_pdf_pages(pdf_bytes)
