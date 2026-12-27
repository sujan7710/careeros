"""Modular resume parser interface and deterministic text-based PDF parser.

OCR is NOT implemented in this milestone. Scanned/image-only PDFs are explicitly
flagged as `OCR_REQUIRED` without fabricating extracted content.
"""

import io
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.models.enums import ResumeExtractionStatus

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s\-]?)?(?:\(?\d{3,5}\)?[\s\-]?)?\d{3,5}[\s\-]?\d{4,5}(?!\d)")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9\-_]+", re.I)

# Normalized heading patterns -> canonical section key
SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("internships", re.compile(r"^(?:internships?|summer\s+training|industrial\s+training)$", re.I)),
    ("experience", re.compile(r"^(?:work\s+experience|professional\s+experience|experience|employment(?:\s+history)?|career\s+history)$", re.I)),
    ("education", re.compile(r"^(?:education|academic\s+background|academics|educational\s+qualifications?)$", re.I)),
    ("skills", re.compile(r"^(?:technical\s+skills?|skills?(?:\s+&\s+tools)?|core\s+competencies|technologies|tech\s+stack|key\s+skills?)$", re.I)),
    ("projects", re.compile(r"^(?:projects?|academic\s+projects?|personal\s+projects?|selected\s+projects?)$", re.I)),
    ("certifications", re.compile(r"^(?:certifications?|certificates?|licenses?\s*(?:&|and)\s*certifications?|courses?\s*(?:&|and)\s*certifications?)$", re.I)),
    ("achievements", re.compile(r"^(?:achievements?|awards?(?:\s*(?:&|and)\s*honors?)?|honors?(?:\s*(?:&|and)\s*awards?)?|accomplishments?)$", re.I)),
    ("summary", re.compile(r"^(?:summary|professional\s+summary|objective|profile|about\s+me)$", re.I)),
]


@dataclass(slots=True)
class ParsedPage:
    page_number: int
    text: str
    is_blank: bool
    char_count: int


@dataclass(slots=True)
class ParsedSectionItem:
    text: str
    page_number: int
    evidence_text: str


@dataclass(slots=True)
class ParsedResumeResult:
    status: ResumeExtractionStatus
    extraction_method: str
    parser_version: str
    page_count: int | None = None
    raw_text: str | None = None
    error_message: str | None = None
    pages: list[ParsedPage] = field(default_factory=list)
    contact: dict[str, dict[str, Any]] = field(default_factory=dict)
    education: list[ParsedSectionItem] = field(default_factory=list)
    experience: list[ParsedSectionItem] = field(default_factory=list)
    internships: list[ParsedSectionItem] = field(default_factory=list)
    skills_lines: list[ParsedSectionItem] = field(default_factory=list)
    projects: list[ParsedSectionItem] = field(default_factory=list)
    certifications: list[ParsedSectionItem] = field(default_factory=list)
    achievements: list[ParsedSectionItem] = field(default_factory=list)
    summary_lines: list[ParsedSectionItem] = field(default_factory=list)
    blank_page_numbers: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_parsed_dict(self) -> dict[str, Any]:
        """Serialize structured extraction output with page numbers & verbatim evidence."""
        def _ser(items: list[ParsedSectionItem]) -> list[dict[str, Any]]:
            return [
                {
                    "text": it.text,
                    "page_number": it.page_number,
                    "evidence_text": it.evidence_text,
                }
                for it in items
            ]

        return {
            "contact": self.contact,
            "summary": _ser(self.summary_lines),
            "education": _ser(self.education),
            "experience": _ser(self.experience),
            "internships": _ser(self.internships),
            "technical_skills_raw": _ser(self.skills_lines),
            "projects": _ser(self.projects),
            "certifications": _ser(self.certifications),
            "achievements": _ser(self.achievements),
            "blank_page_numbers": self.blank_page_numbers,
            "warnings": self.warnings,
            "pages": [
                {
                    "page_number": p.page_number,
                    "text": p.text,
                    "is_blank": p.is_blank,
                    "char_count": p.char_count,
                }
                for p in self.pages
            ],
        }


class ResumeParser(ABC):
    """Abstract interface for resume parsing engines."""

    parser_version: str
    extraction_method: str

    @abstractmethod
    def parse(self, file_bytes: bytes) -> ParsedResumeResult:
        """Parse raw resume bytes into structured sections with page evidence."""


def _detect_heading(line: str) -> str | None:
    cleaned = re.sub(r"[:\-–—_•|]+$", "", line.strip()).strip()
    if not cleaned or len(cleaned) > 48:
        return None
    for section_key, pattern in SECTION_PATTERNS:
        if pattern.match(cleaned):
            return section_key
    return None


def _extract_contact(pages: list[ParsedPage]) -> dict[str, dict[str, Any]]:
    contact: dict[str, dict[str, Any]] = {}
    for page in pages:
        for line in page.text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if "email" not in contact:
                m = EMAIL_RE.search(stripped)
                if m:
                    contact["email"] = {
                        "value": m.group(0),
                        "page_number": page.page_number,
                        "evidence_text": stripped,
                    }
            if "linkedin" not in contact:
                m = LINKEDIN_RE.search(stripped)
                if m:
                    contact["linkedin"] = {
                        "value": m.group(0),
                        "page_number": page.page_number,
                        "evidence_text": stripped,
                    }
            if "github" not in contact:
                m = GITHUB_RE.search(stripped)
                if m:
                    contact["github"] = {
                        "value": m.group(0),
                        "page_number": page.page_number,
                        "evidence_text": stripped,
                    }
            if "phone" not in contact:
                for m in PHONE_RE.finditer(stripped):
                    digits = re.sub(r"\D", "", m.group(0))
                    # Avoid mistaking years/ranges like "2022-2026" for phone numbers
                    if 10 <= len(digits) <= 13:
                        contact["phone"] = {
                            "value": m.group(0).strip(),
                            "page_number": page.page_number,
                            "evidence_text": stripped,
                        }
                        break
    return contact


class TextPdfResumeParser(ResumeParser):
    """Deterministic text-based PDF resume parser backed by pypdf."""

    parser_version = "1.0.0"
    extraction_method = "pypdf_text"

    def parse(self, file_bytes: bytes) -> ParsedResumeResult:
        if not file_bytes:
            return ParsedResumeResult(
                status=ResumeExtractionStatus.FAILED,
                extraction_method=self.extraction_method,
                parser_version=self.parser_version,
                error_message="Uploaded PDF file is empty.",
            )

        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            if reader.is_encrypted:
                # Attempt empty password only; never attempt brute-force decryption.
                try:
                    decrypted = reader.decrypt("")
                except Exception:
                    decrypted = 0
                if not decrypted:
                    return ParsedResumeResult(
                        status=ResumeExtractionStatus.FAILED,
                        extraction_method=self.extraction_method,
                        parser_version=self.parser_version,
                        error_message="PDF is password-protected/encrypted and cannot be parsed.",
                    )

            pages: list[ParsedPage] = []
            blank_pages: list[int] = []
            non_empty_texts: list[str] = []

            for idx, page in enumerate(reader.pages, start=1):
                raw_text = page.extract_text() or ""
                cleaned = raw_text.strip()
                is_blank = len(cleaned) == 0
                pages.append(
                    ParsedPage(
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

        except (PdfReadError, ValueError, Exception) as exc:
            return ParsedResumeResult(
                status=ResumeExtractionStatus.FAILED,
                extraction_method=self.extraction_method,
                parser_version=self.parser_version,
                error_message=f"PDF parsing failed: {exc.__class__.__name__}: {exc}",
            )

        if not pages:
            return ParsedResumeResult(
                status=ResumeExtractionStatus.FAILED,
                extraction_method=self.extraction_method,
                parser_version=self.parser_version,
                page_count=0,
                error_message="PDF contains zero pages.",
            )

        combined_text = "\n\n".join(non_empty_texts).strip()
        if not combined_text:
            return ParsedResumeResult(
                status=ResumeExtractionStatus.OCR_REQUIRED,
                extraction_method=self.extraction_method,
                parser_version=self.parser_version,
                page_count=len(pages),
                pages=pages,
                blank_page_numbers=blank_pages,
                warnings=[
                    "No selectable text layer detected. OCR is not enabled in this build; upload a text-based PDF."
                ],
            )

        result = ParsedResumeResult(
            status=ResumeExtractionStatus.PARTIAL,
            extraction_method=self.extraction_method,
            parser_version=self.parser_version,
            page_count=len(pages),
            raw_text=combined_text,
            pages=pages,
            blank_page_numbers=blank_pages,
        )
        result.contact = _extract_contact(pages)

        section_buckets: dict[str, list[ParsedSectionItem]] = {
            "summary": result.summary_lines,
            "education": result.education,
            "experience": result.experience,
            "internships": result.internships,
            "skills": result.skills_lines,
            "projects": result.projects,
            "certifications": result.certifications,
            "achievements": result.achievements,
        }

        current_section: str | None = None
        for page in pages:
            for raw_line in page.text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                heading = _detect_heading(line)
                if heading is not None:
                    current_section = heading
                    continue
                if current_section and current_section in section_buckets:
                    cleaned_item = re.sub(r"^[•\-\*▪◦]+\s*", "", line).strip()
                    if cleaned_item:
                        section_buckets[current_section].append(
                            ParsedSectionItem(
                                text=cleaned_item,
                                page_number=page.page_number,
                                evidence_text=line,
                            )
                        )

        if blank_pages:
            result.warnings.append(
                f"Blank or image-only pages detected: {blank_pages}. Text on those pages could not be extracted without OCR."
            )

        recognized_sections = sum(
            1
            for bucket in (
                result.education,
                result.experience,
                result.internships,
                result.skills_lines,
                result.projects,
                result.certifications,
                result.achievements,
            )
            if bucket
        )
        if recognized_sections >= 2 and not blank_pages:
            result.status = ResumeExtractionStatus.SUCCESS
        else:
            result.status = ResumeExtractionStatus.PARTIAL
            if recognized_sections < 2:
                result.warnings.append(
                    "Only limited standard resume sections were detected; review raw extracted text."
                )

        return result

