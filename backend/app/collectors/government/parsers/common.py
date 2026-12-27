"""Shared parsing utilities for Indian government recruitment notices and PDFs."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.models.enums import FieldVerificationStatus, NotificationRelationshipType
from app.schemas.government_notice import EvidenceRecord
from app.services.pdf_extractor import PdfPageContent

_DATE_PATTERNS = (
    # e.g., "15 February 2027" / "27 Feb 2027" / "5 Jan 2027, 06:00 PM"
    (re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\b"), ("DMY_TEXT",)),
    # e.g., "25/11/2024" or "25-11-2024" or "25.11.2024"
    (re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b"), ("DMY_NUM",)),
    # e.g., "2027-02-15"
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), ("ISO",)),
)

_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def parse_indian_date(raw: str | None) -> date | None:
    """Parse common Indian government notification date formats into a typed `date`."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned or cleaned in ("—", "-", "N/A", "TBA", "To be notified"):
        return None

    for pattern, kind_tuple in _DATE_PATTERNS:
        match = pattern.search(cleaned)
        if not match:
            continue
        kind = kind_tuple[0]
        try:
            if kind == "DMY_TEXT":
                day = int(match.group(1))
                month = _MONTH_MAP.get(match.group(2).lower())
                year = int(match.group(3))
                if month:
                    return date(year, month, day)
            elif kind == "DMY_NUM":
                day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
                return date(year, month, day)
            elif kind == "ISO":
                return datetime.strptime(match.group(0), "%Y-%m-%d").date()
        except ValueError:
            continue
    return None


def detect_relationship_type(text: str) -> NotificationRelationshipType | None:
    """Classify a government notice title/body as a corrigendum/revision/cancellation."""
    lowered = text.lower()
    if re.search(r"\b(cancel(?:led|lation)?)\b", lowered):
        return NotificationRelationshipType.CANCELLATION
    if re.search(r"\b(withdrawn|withdrawal)\b", lowered):
        return NotificationRelationshipType.WITHDRAWAL
    if re.search(r"\b(last\s+date\s+extend(?:ed|sion)|extension\s+of\s+(?:last\s+date|deadline))\b", lowered):
        return NotificationRelationshipType.DEADLINE_EXTENSION
    if re.search(r"\b(revised?\s+vacanc(?:y|ies)|vacancy\s+modification|increase\s+in\s+vacanc)\b", lowered):
        return NotificationRelationshipType.VACANCY_MODIFICATION
    if re.search(r"\b(postponed|rescheduled|revised?\s+exam(?:ination)?\s+date)\b", lowered):
        return NotificationRelationshipType.EXAM_DATE_MODIFICATION
    if re.search(r"\b(qualification\s+(?:modified|revised|amendment)|revised?\s+eligibility)\b", lowered):
        return NotificationRelationshipType.QUALIFICATION_MODIFICATION
    if re.search(r"\b(age\s+(?:limit\s+)?(?:modified|revised|relaxation))\b", lowered):
        return NotificationRelationshipType.AGE_LIMIT_MODIFICATION
    if re.search(r"\bcorrigendum\b", lowered):
        return NotificationRelationshipType.CORRIGENDUM
    if re.search(r"\baddendum\b", lowered):
        return NotificationRelationshipType.ADDENDUM
    if re.search(r"\brevised?\s+notification\b", lowered):
        return NotificationRelationshipType.REVISED_NOTIFICATION
    return None


def _excerpt_around(text: str, start: int, end: int, pad: int = 80) -> str:
    lo = max(0, start - pad)
    hi = min(len(text), end + pad)
    snippet = " ".join(text[lo:hi].split())
    return snippet[:400]


def _add_ev(
    evidence: list[EvidenceRecord],
    *,
    field: str,
    value: Any,
    source_url: str,
    page_number: int | None,
    evidence_text: str,
    extraction_method: str = "pdf_text",
) -> None:
    evidence.append(
        EvidenceRecord(
            field=field,
            value=value.isoformat() if isinstance(value, date) else (str(value) if isinstance(value, Decimal) else value),
            source_url=source_url,
            page_number=page_number,
            evidence_text=evidence_text,
            extraction_method=extraction_method,
            verification_status=FieldVerificationStatus.UNVERIFIED,
        )
    )


def extract_fields_from_pdf_pages(
    pages: list[PdfPageContent],
    *,
    source_url: str,
    extraction_method: str = "pdf_text",
) -> tuple[dict[str, Any], list[EvidenceRecord]]:
    """Conservatively extract structured recruitment fields with exact page-numbered evidence.

    Never fabricates missing fields; every extraction stays UNVERIFIED.
    """
    extracted: dict[str, Any] = {}
    evidence: list[EvidenceRecord] = []

    date_token = r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})"

    for page in pages:
        if page.is_blank:
            continue
        text = page.text
        pnum = page.page_number

        # Advertisement / Notification number
        if "advertisement_number" not in extracted:
            m = re.search(
                r"\b(?:Advt\.?|Advertisement|Notification)\s*(?:No\.?|Number)[:\s-]*([A-Z0-9][A-Z0-9/\-]{1,30})",
                text,
                re.I,
            )
            if m:
                extracted["advertisement_number"] = m.group(1).strip()
                _add_ev(
                    evidence,
                    field="advertisement_number",
                    value=extracted["advertisement_number"],
                    source_url=source_url,
                    page_number=pnum,
                    evidence_text=_excerpt_around(text, m.start(), m.end()),
                    extraction_method=extraction_method,
                )

        # Total vacancies count
        if "vacancy_count" not in extracted:
            m = re.search(
                r"\b(?:total\s+(?:no\.?\s+of\s+)?vacancies|vacancies\s*[:=-])\s*[:=-]?\s*(\d{1,6})\b",
                text,
                re.I,
            )
            if m:
                extracted["vacancy_count"] = int(m.group(1))
                _add_ev(
                    evidence,
                    field="vacancy_count",
                    value=extracted["vacancy_count"],
                    source_url=source_url,
                    page_number=pnum,
                    evidence_text=_excerpt_around(text, m.start(), m.end()),
                    extraction_method=extraction_method,
                )

        # Application opening date
        if "application_opening_date" not in extracted:
            m = re.search(
                rf"(?:commencement|opening|starting)\s+date[^.\n]{{0,50}}?{date_token}",
                text,
                re.I,
            )
            if m:
                parsed = parse_indian_date(m.group(1))
                if parsed:
                    extracted["application_opening_date"] = parsed
                    _add_ev(
                        evidence,
                        field="application_opening_date",
                        value=parsed,
                        source_url=source_url,
                        page_number=pnum,
                        evidence_text=_excerpt_around(text, m.start(), m.end()),
                        extraction_method=extraction_method,
                    )

        # Application closing date
        if "application_closing_date" not in extracted:
            m = re.search(
                rf"(?:last\s+date\s+for\s+(?:submission|receipt|online\s+application)|closing\s+date)[^.\n]{{0,50}}?{date_token}",
                text,
                re.I,
            )
            if m:
                parsed = parse_indian_date(m.group(1))
                if parsed:
                    extracted["application_closing_date"] = parsed
                    _add_ev(
                        evidence,
                        field="application_closing_date",
                        value=parsed,
                        source_url=source_url,
                        page_number=pnum,
                        evidence_text=_excerpt_around(text, m.start(), m.end()),
                        extraction_method=extraction_method,
                    )

        # Fee payment deadline (distinct from application closing date)
        if "fee_payment_deadline" not in extracted:
            m = re.search(
                rf"(?:last\s+date\s+for\s+(?:online\s+)?fee\s+payment|fee\s+payment\s+deadline)[^.\n]{{0,50}}?{date_token}",
                text,
                re.I,
            )
            if m:
                parsed = parse_indian_date(m.group(1))
                if parsed:
                    extracted["fee_payment_deadline"] = parsed
                    _add_ev(
                        evidence,
                        field="fee_payment_deadline",
                        value=parsed,
                        source_url=source_url,
                        page_number=pnum,
                        evidence_text=_excerpt_around(text, m.start(), m.end()),
                        extraction_method=extraction_method,
                    )

        # Examination date
        if "examination_date" not in extracted:
            m = re.search(
                rf"(?:date\s+of\s+(?:written\s+)?examination|exam(?:ination)?\s+date)[^.\n]{{0,40}}?{date_token}",
                text,
                re.I,
            )
            if m:
                parsed = parse_indian_date(m.group(1))
                if parsed:
                    extracted["examination_date"] = parsed
                    _add_ev(
                        evidence,
                        field="examination_date",
                        value=parsed,
                        source_url=source_url,
                        page_number=pnum,
                        evidence_text=_excerpt_around(text, m.start(), m.end()),
                        extraction_method=extraction_method,
                    )

        # Age cutoff date
        if "age_cutoff_date" not in extracted:
            m = re.search(
                rf"(?:age\s+(?:limit\s+)?(?:as\s+on|cutoff\s+date|reckoned\s+as\s+on)|crucial\s+date\s+for\s+age)[^.\n]{{0,40}}?{date_token}",
                text,
                re.I,
            )
            if m:
                parsed = parse_indian_date(m.group(1))
                if parsed:
                    extracted["age_cutoff_date"] = parsed
                    _add_ev(
                        evidence,
                        field="age_cutoff_date",
                        value=parsed,
                        source_url=source_url,
                        page_number=pnum,
                        evidence_text=_excerpt_around(text, m.start(), m.end()),
                        extraction_method=extraction_method,
                    )

        # Age min/max range
        if "min_age" not in extracted or "max_age" not in extracted:
            m = re.search(r"\b(\d{2})\s*(?:years?|yrs?)?\s*(?:to|-|–)\s*(\d{2})\s*(?:years?|yrs?)\b", text, re.I)
            if m:
                lo_age, hi_age = int(m.group(1)), int(m.group(2))
                if 16 <= lo_age < hi_age <= 70:
                    extracted["min_age"] = lo_age
                    extracted["max_age"] = hi_age
                    _add_ev(
                        evidence,
                        field="age_limit",
                        value={"min_age": lo_age, "max_age": hi_age},
                        source_url=source_url,
                        page_number=pnum,
                        evidence_text=_excerpt_around(text, m.start(), m.end()),
                        extraction_method=extraction_method,
                    )

        # Pay level (e.g., Pay Level 10 / Level-7)
        if "pay_level" not in extracted:
            m = re.search(r"\b(Pay\s+Level[\s-]*\d{1,2}[A-Z]?|Level[\s-]*\d{1,2}[A-Z]?)\b", text, re.I)
            if m:
                extracted["pay_level"] = " ".join(m.group(1).split())
                _add_ev(
                    evidence,
                    field="pay_level",
                    value=extracted["pay_level"],
                    source_url=source_url,
                    page_number=pnum,
                    evidence_text=_excerpt_around(text, m.start(), m.end()),
                    extraction_method=extraction_method,
                )

        # Basic pay (explicitly INR/Rs./₹)
        if "basic_pay" not in extracted:
            m = re.search(
                r"\b(?:Basic\s+Pay|Starting\s+Basic\s+Pay)[^0-9₹]{0,20}(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d{1,2})?)",
                text,
                re.I,
            )
            if m:
                amount = Decimal(m.group(1).replace(",", ""))
                extracted["basic_pay"] = amount
                extracted["currency"] = "INR"
                _add_ev(
                    evidence,
                    field="basic_pay",
                    value=str(amount),
                    source_url=source_url,
                    page_number=pnum,
                    evidence_text=_excerpt_around(text, m.start(), m.end()),
                    extraction_method=extraction_method,
                )

        # Pay scale
        if "pay_scale" not in extracted:
            m = re.search(
                r"\b(?:Pay\s+Scale|Scale\s+of\s+Pay)[:\s-]*(?:Rs\.?|INR|₹)?\s*([\d,]+\s*[-–]\s*[\d,]+(?:[-–\s\d,]*))",
                text,
                re.I,
            )
            if m:
                extracted["pay_scale"] = " ".join(m.group(1).split())[:180]
                extracted.setdefault("currency", "INR")
                _add_ev(
                    evidence,
                    field="pay_scale",
                    value=extracted["pay_scale"],
                    source_url=source_url,
                    page_number=pnum,
                    evidence_text=_excerpt_around(text, m.start(), m.end()),
                    extraction_method=extraction_method,
                )

        # Educational qualification sentence
        if "qualification_requirements" not in extracted:
            m = re.search(
                r"\b(?:Educational\s+Qualification|Essential\s+Qualification)[:\s-]+([^\n]{15,320})",
                text,
                re.I,
            )
            if m:
                extracted["qualification_requirements"] = " ".join(m.group(1).split())
                _add_ev(
                    evidence,
                    field="qualification_requirements",
                    value=extracted["qualification_requirements"],
                    source_url=source_url,
                    page_number=pnum,
                    evidence_text=_excerpt_around(text, m.start(), m.end()),
                    extraction_method=extraction_method,
                )

        # Corrigendum / cancellation signal inside PDF
        rel_type = detect_relationship_type(text[:600])
        if rel_type and "relationship_type" not in extracted:
            extracted["relationship_type"] = rel_type
            extracted["is_corrigendum"] = rel_type not in (
                NotificationRelationshipType.CANCELLATION,
                NotificationRelationshipType.WITHDRAWAL,
            )
            extracted["is_cancellation"] = rel_type in (
                NotificationRelationshipType.CANCELLATION,
                NotificationRelationshipType.WITHDRAWAL,
            )

    return extracted, evidence

