"""TNPSC official notification and Exam Dashboard parsers.

Grounded in verified live structures:
1. Archival notifications page: https://tnpsc.gov.in/English/Notification.aspx
   Single HTML <table> with columns:
     S No. | Notification Number | Name of the Post and services | Online Registration (From | To) | Date of Examination
   (Contains predominantly historical 2024 and earlier notices.)
2. Current Exam Dashboard: https://tnpsc.gov.in/web/examdashboard/index.aspx
   Card grid inside <div id="examlist"> linking to `index.aspx?notid=<uuid>`.
   Each detail page renders a static HTML <table>:
     Document Category | Document Title | Link | Date of upload
   Categories include Notification, Apply Online, Date of Examination, Addendum, Corrigendum.
"""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.collectors.government.parsers.base import GovernmentPortalParser
from app.collectors.government.parsers.common import detect_relationship_type, parse_indian_date
from app.models.enums import FieldVerificationStatus, OpportunityCategory
from app.schemas.government_notice import EvidenceRecord, StructuredRecruitmentExtraction

_ADVT_SUFFIX_RE = re.compile(r"\b(\d{1,3}/\d{4})\b")
_OPEN_DATE_RE = re.compile(
    r"(?:commencement|opening|starting)[^.\n]{0,45}?:\s*([0-9./-]{8,12}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
    re.IGNORECASE,
)
_CLOSE_DATE_RE = re.compile(
    r"(?:last\s+date|closing\s+date)[^.\n]{0,55}?:\s*([0-9./-]{8,12}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
    re.IGNORECASE,
)
_NON_EMPLOYMENT_SCHOOL_ADMISSION_RE = re.compile(
    r"(?:rashtriya\s+indian\s+military\s+college|\brimc\b|admission\s+of\s+students.{0,60}class\s+viii)",
    re.IGNORECASE,
)


def classify_non_employment_notice(title: str, detail_text: str = "") -> str | None:
    """Return an exclusion reason if a TNPSC notice is explicitly a non-employment
    school admission exam (e.g., RIMC Class VIII admission), else None.
    """
    combined = f"{title} {detail_text}"
    if _NON_EMPLOYMENT_SCHOOL_ADMISSION_RE.search(combined):
        return "SCHOOL_ADMISSION_EXAM"
    return None


class TnpscNoticeParser(GovernmentPortalParser):
    portal_key = "tnpsc"
    portal_name = "Tamil Nadu Public Service Commission (TNPSC)"
    official_listing_url = "https://tnpsc.gov.in/English/Notification.aspx"
    structure_status = "VERIFIED_STATIC_HTML"

    def parse_listing(
        self, payload: str, *, base_url: str = "https://tnpsc.gov.in/English/Notification.aspx"
    ) -> list[StructuredRecruitmentExtraction]:
        soup = BeautifulSoup(payload, "html.parser")
        results: list[StructuredRecruitmentExtraction] = []

        for row in soup.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 6:
                continue

            notif_no = " ".join(cells[1].get_text(" ", strip=True).split()) or None
            raw_title_text = " ".join(cells[2].get_text(" ", strip=True).split())
            if not raw_title_text or raw_title_text.lower() in ("from", "to"):
                continue

            # Clean action boilerplate from post title without losing official name.
            title = raw_title_text.split("APPLY ONLINE")[0].strip() or raw_title_text
            reg_from = parse_indian_date(cells[3].get_text(" ", strip=True))
            reg_to = parse_indian_date(cells[4].get_text(" ", strip=True))
            exam_date = parse_indian_date(cells[5].get_text(" ", strip=True))

            pdf_url: str | None = None
            apply_url: str | None = None
            corrigenda: list[dict[str, str]] = []

            for anchor in cells[2].find_all("a", href=True):
                href = urljoin(base_url, str(anchor["href"]).strip())
                label = " ".join(anchor.get_text(" ", strip=True).split())
                lower_href = href.lower()
                lower_label = label.lower()

                if "addendum" in lower_href or "corrigendum" in lower_href or "addendum" in lower_label or "corrigendum" in lower_label:
                    corrigenda.append({"title": label or "Addendum / Corrigendum", "url": href})
                elif "apply" in lower_href or "tnpscexams.in" in lower_href:
                    apply_url = apply_url or href
                elif lower_href.endswith(".pdf") and pdf_url is None:
                    pdf_url = href

            has_pdf = pdf_url is not None
            notification_url = pdf_url or base_url
            row_snippet = " | ".join(
                " ".join(c.get_text(" ", strip=True).split()) for c in cells[:6]
            )[:450]

            evidence: list[EvidenceRecord] = [
                EvidenceRecord(
                    field="recruitment_title",
                    value=title,
                    source_url=base_url,
                    evidence_text=row_snippet,
                    extraction_method="html_table",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            ]
            if not has_pdf:
                evidence.append(
                    EvidenceRecord(
                        field="official_notification_link",
                        value=base_url,
                        source_url=base_url,
                        evidence_text=(
                            "No direct notification PDF link found in row; "
                            "source_url references the official listing page."
                        ),
                        extraction_method="html_table",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if notif_no:
                evidence.append(
                    EvidenceRecord(
                        field="advertisement_number",
                        value=notif_no,
                        source_url=base_url,
                        evidence_text=f"Notification Number: {notif_no}",
                        extraction_method="html_table",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if reg_from:
                evidence.append(
                    EvidenceRecord(
                        field="application_opening_date",
                        value=reg_from.isoformat(),
                        source_url=base_url,
                        evidence_text=f"Online Registration From: {cells[3].get_text(' ', strip=True)}",
                        extraction_method="html_table",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if reg_to:
                evidence.append(
                    EvidenceRecord(
                        field="application_closing_date",
                        value=reg_to.isoformat(),
                        source_url=base_url,
                        evidence_text=f"Online Registration To: {cells[4].get_text(' ', strip=True)}",
                        extraction_method="html_table",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if exam_date:
                evidence.append(
                    EvidenceRecord(
                        field="examination_date",
                        value=exam_date.isoformat(),
                        source_url=base_url,
                        evidence_text=f"Date of Examination: {cells[5].get_text(' ', strip=True)}",
                        extraction_method="html_table",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )

            rel_type = detect_relationship_type(title)
            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=title[:490],
                    advertisement_number=notif_no,
                    job_category=OpportunityCategory.TNPSC,
                    post_names=[title[:290]],
                    application_opening_date=reg_from,
                    application_closing_date=reg_to,
                    examination_date=exam_date,
                    official_application_link=apply_url,
                    official_notification_link=notification_url,
                    is_listing_page_fallback=not has_pdf,
                    corrigendum_references=corrigenda,
                    is_corrigendum=bool(rel_type) or bool(corrigenda),
                    relationship_type=rel_type,
                    evidence=evidence,
                )
            )

        return results


class TnpscExamDashboardParser(GovernmentPortalParser):
    """Parser for current TNPSC direct recruitment notices at /web/examdashboard/index.aspx."""

    portal_key = "tnpsc_exam_dashboard"
    portal_name = "Tamil Nadu Public Service Commission (TNPSC)"
    official_listing_url = "https://tnpsc.gov.in/web/examdashboard/index.aspx"
    structure_status = "VERIFIED_STATIC_HTML"

    def parse_card_links(
        self, html: str, *, base_url: str = "https://tnpsc.gov.in/web/examdashboard/index.aspx"
    ) -> list[dict[str, str | None]]:
        """Extract notification cards from the Exam Dashboard index page."""
        soup = BeautifulSoup(html, "html.parser")
        container = soup.find(id="examlist") or soup
        cards: list[dict[str, str | None]] = []
        seen_urls: set[str] = set()

        for anchor in container.select("a[href*='notid=']"):
            href = urljoin(base_url, str(anchor["href"]).strip())
            if href in seen_urls:
                continue
            raw_title = " ".join(anchor.get_text(" ", strip=True).split())
            if not raw_title:
                continue
            seen_urls.add(href)
            # Strip leading numbering like "1. "
            cleaned_title = re.sub(r"^\d+\.\s*", "", raw_title).strip()
            advt_match = _ADVT_SUFFIX_RE.search(cleaned_title)
            advt_no = advt_match.group(1) if advt_match else None
            cards.append(
                {
                    "title": cleaned_title[:490],
                    "advertisement_number": advt_no,
                    "detail_url": href,
                }
            )
        return cards

    def parse_detail_page(
        self,
        html: str,
        *,
        detail_url: str,
        fallback_title: str | None = None,
        fallback_advt: str | None = None,
    ) -> StructuredRecruitmentExtraction | None:
        """Parse one TNPSC Exam Dashboard detail page (?notid=<uuid>)."""
        soup = BeautifulSoup(html, "html.parser")
        heading = soup.find(["h3", "h4", "h5"])
        title = fallback_title
        if heading:
            heading_text = " ".join(heading.get_text(" ", strip=True).split())
            if heading_text and len(heading_text) > 5 and "exam dashboard" not in heading_text.lower():
                title = heading_text
        if not title:
            return None

        advt_no = fallback_advt
        if not advt_no:
            m = _ADVT_SUFFIX_RE.search(title)
            advt_no = m.group(1) if m else None

        pub_date = None
        open_date = None
        close_date = None
        exam_date = None
        pdf_url: str | None = None
        apply_url: str | None = None
        corrigenda: list[dict[str, str]] = []
        evidence: list[EvidenceRecord] = []

        for row in soup.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 4:
                continue
            cat = " ".join(cells[0].get_text(" ", strip=True).split())
            cat_lower = cat.lower()
            desc = " ".join(cells[1].get_text(" ", strip=True).split())
            upload_str = " ".join(cells[3].get_text(" ", strip=True).split())
            first_anchor = cells[2].find("a", href=True)
            href = (
                urljoin(detail_url, str(first_anchor["href"]).strip())
                if first_anchor
                else None
            )

            if cat_lower == "notification":
                if not advt_no:
                    m = _ADVT_SUFFIX_RE.search(desc)
                    advt_no = m.group(1) if m else None
                pub_date = pub_date or parse_indian_date(upload_str)
                if href and href.lower().endswith(".pdf") and pdf_url is None:
                    pdf_url = href
                if pub_date:
                    evidence.append(
                        EvidenceRecord(
                            field="publication_date",
                            value=pub_date.isoformat(),
                            source_url=detail_url,
                            evidence_text=f"Notification uploaded: {upload_str} ({desc[:180]})",
                            extraction_method="html_table",
                            verification_status=FieldVerificationStatus.UNVERIFIED,
                        )
                    )
            elif cat_lower == "apply online":
                if href:
                    apply_url = apply_url or href
                open_match = _OPEN_DATE_RE.search(desc)
                if open_match:
                    parsed_open = parse_indian_date(open_match.group(1))
                    if parsed_open and open_date is None:
                        open_date = parsed_open
                        evidence.append(
                            EvidenceRecord(
                                field="application_opening_date",
                                value=open_date.isoformat(),
                                source_url=detail_url,
                                evidence_text=desc[:350],
                                extraction_method="html_table",
                                verification_status=FieldVerificationStatus.UNVERIFIED,
                            )
                        )
                close_match = _CLOSE_DATE_RE.search(desc)
                if close_match:
                    parsed_close = parse_indian_date(close_match.group(1))
                    if parsed_close and close_date is None:
                        close_date = parsed_close
                        evidence.append(
                            EvidenceRecord(
                                field="application_closing_date",
                                value=close_date.isoformat(),
                                source_url=detail_url,
                                evidence_text=desc[:350],
                                extraction_method="html_table",
                                verification_status=FieldVerificationStatus.UNVERIFIED,
                            )
                        )
            elif cat_lower == "date of examination":
                parsed_exam = parse_indian_date(desc)
                if parsed_exam and exam_date is None:
                    exam_date = parsed_exam
                    evidence.append(
                        EvidenceRecord(
                            field="examination_date",
                            value=exam_date.isoformat(),
                            source_url=detail_url,
                            evidence_text=desc[:350],
                            extraction_method="html_table",
                            verification_status=FieldVerificationStatus.UNVERIFIED,
                        )
                    )
            elif cat_lower in ("addendum", "corrigendum"):
                if href:
                    corrigenda.append(
                        {
                            "title": desc[:250] or cat,
                            "url": href,
                            "upload_date": upload_str,
                        }
                    )

        has_pdf = pdf_url is not None
        evidence.insert(
            0,
            EvidenceRecord(
                field="recruitment_title",
                value=title[:490],
                source_url=detail_url,
                evidence_text=f"{title[:300]} (Notification: {advt_no or 'UNKNOWN'})",
                extraction_method="html_table",
                verification_status=FieldVerificationStatus.UNVERIFIED,
            ),
        )
        if advt_no:
            evidence.append(
                EvidenceRecord(
                    field="advertisement_number",
                    value=advt_no,
                    source_url=detail_url,
                    evidence_text=f"Notification Number: {advt_no}",
                    extraction_method="html_table",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            )
        if not has_pdf:
            evidence.append(
                EvidenceRecord(
                    field="official_notification_link",
                    value=detail_url,
                    source_url=detail_url,
                    evidence_text="No direct notification PDF link found on detail page; source_url references the official Exam Dashboard detail page.",
                    extraction_method="html_table",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            )

        rel_type = detect_relationship_type(title)
        return StructuredRecruitmentExtraction(
            organization=self.portal_name,
            recruitment_title=title[:490],
            advertisement_number=advt_no,
            job_category=OpportunityCategory.TNPSC,
            post_names=[title[:290]],
            publication_date=pub_date,
            application_opening_date=open_date,
            application_closing_date=close_date,
            examination_date=exam_date,
            official_application_link=apply_url,
            official_notification_link=pdf_url or detail_url,
            is_listing_page_fallback=not has_pdf,
            corrigendum_references=corrigenda,
            is_corrigendum=bool(rel_type) or bool(corrigenda),
            relationship_type=rel_type,
            evidence=evidence,
        )

    def parse_listing(
        self,
        payload: str,
        *,
        base_url: str = "https://tnpsc.gov.in/web/examdashboard/index.aspx",
    ) -> list[StructuredRecruitmentExtraction]:
        """Parse index cards into lightweight unverified notices when detail HTML is absent."""
        if "notid=" in base_url.lower():
            parsed = self.parse_detail_page(payload, detail_url=base_url)
            return [parsed] if parsed else []

        results: list[StructuredRecruitmentExtraction] = []
        for card in self.parse_card_links(payload, base_url=base_url):
            title = card["title"] or ""
            advt_no = card["advertisement_number"]
            detail_url = card["detail_url"] or base_url
            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=title,
                    advertisement_number=advt_no,
                    job_category=OpportunityCategory.TNPSC,
                    post_names=[title[:290]],
                    official_notification_link=detail_url,
                    is_listing_page_fallback=True,
                    evidence=[
                        EvidenceRecord(
                            field="recruitment_title",
                            value=title,
                            source_url=detail_url,
                            evidence_text=f"Exam Dashboard card: {title}",
                            extraction_method="html_card",
                            verification_status=FieldVerificationStatus.UNVERIFIED,
                        )
                    ],
                )
            )
        return results

