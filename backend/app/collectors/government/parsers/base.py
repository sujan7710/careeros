"""Reusable GovernmentPortalParser base interface for structured extraction."""

from abc import ABC, abstractmethod

from app.schemas.government_notice import StructuredRecruitmentExtraction
from app.services.pdf_extractor import PdfPageContent


class GovernmentPortalParser(ABC):
    """Contract implemented by every official government portal parser."""

    portal_key: str
    portal_name: str
    official_listing_url: str
    structure_status: str  # "VERIFIED_STATIC_HTML" | "VERIFIED_RSS" | "SPA_NEEDS_REVIEW" | "UNREACHABLE_AUDIT"

    @abstractmethod
    def parse_listing(
        self, payload: str, *, base_url: str
    ) -> list[StructuredRecruitmentExtraction]:
        """Parse an official listing HTML table or XML feed into structured notices."""

    def enrich_from_pdf_pages(
        self,
        extraction: StructuredRecruitmentExtraction,
        pages: list[PdfPageContent],
        *,
        pdf_url: str,
    ) -> StructuredRecruitmentExtraction:
        """Optionally enrich an extracted notice using page-numbered PDF text."""
        from app.collectors.government.parsers.common import extract_fields_from_pdf_pages

        fields, evidence = extract_fields_from_pdf_pages(pages, source_url=pdf_url)
        for key, value in fields.items():
            if getattr(extraction, key, None) in (None, False, []):
                setattr(extraction, key, value)
        extraction.evidence.extend(evidence)
        return extraction

