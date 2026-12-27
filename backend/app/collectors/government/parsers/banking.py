"""SBI Careers current-openings parser.

Grounded in verified live structure of https://sbi.bank.in/web/careers/current-openings
(observed 2026-12-27; robots.txt allows all paths except Liferay search):
Each opening block exposes:
  - Role / engagement heading
  - ADVERTISEMENT NO: CRPD/SCO/2026-27/37
  - Apply Online from DD.MM.YYYY TO DD.MM.YYYY / LAST DATE TO APPLY : DD-MM-YYYY
  - Download Advertisement PDF link
  - Apply Now link (`https://recruitment.sbi.bank.in/.../apply`)
"""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.collectors.government.parsers.base import GovernmentPortalParser
from app.collectors.government.parsers.common import detect_relationship_type, parse_indian_date
from app.models.enums import FieldVerificationStatus, OpportunityCategory
from app.schemas.government_notice import EvidenceRecord, StructuredRecruitmentExtraction
from app.services.department_classifier import classify_banking_role

_SBI_ADVT_RE = re.compile(r"ADVERTISEMENT\s+NO\s*:\s*([A-Z0-9/\-]+)", re.IGNORECASE)
_SBI_RANGE_RE = re.compile(
    r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})\s*(?:TO|-)\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})",
    re.IGNORECASE,
)
_SBI_LAST_DATE_RE = re.compile(
    r"(?:LAST\s+DATE(?:\s+TO\s+APPLY)?|extended\s+till)\s*[:\s-]*(\d{1,2}[./-]\d{1,2}[./-]\d{4})",
    re.IGNORECASE,
)


class SbiCareersParser(GovernmentPortalParser):
    portal_key = "sbi_careers"
    portal_name = "State Bank of India (SBI)"
    official_listing_url = "https://sbi.bank.in/web/careers/current-openings"
    structure_status = "VERIFIED_STATIC_HTML"

    def parse_listing(
        self, payload: str, *, base_url: str = "https://sbi.bank.in/web/careers/current-openings"
    ) -> list[StructuredRecruitmentExtraction]:
        soup = BeautifulSoup(payload, "html.parser")
        results: list[StructuredRecruitmentExtraction] = []
        seen_keys: set[str] = set()

        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            if "recruitment.sbi.bank.in/" not in href.lower():
                continue
            apply_url = urljoin(base_url, href)

            # Walk upward to the compact card container containing advertisement number.
            container = anchor
            card_text = ""
            for _ in range(6):
                parent = container.parent
                if parent is None:
                    break
                candidate_text = " ".join(parent.get_text(" ", strip=True).split())
                if "ADVERTISEMENT NO" in candidate_text.upper() and len(candidate_text) <= 1500:
                    container = parent
                    card_text = candidate_text
                    break
                container = parent
            if not card_text:
                card_text = " ".join(container.get_text(" ", strip=True).split())[:1000]

            advt_match = _SBI_ADVT_RE.search(card_text)
            advt_no = advt_match.group(1).strip() if advt_match else None
            dedup_key = advt_no or apply_url
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            # Extract concise recruitment title (text preceding "(Apply Online" or "ADVERTISEMENT NO").
            title_part = re.split(
                r"\(Apply\s+Online|ADVERTISEMENT\s+NO", card_text, maxsplit=1, flags=re.IGNORECASE
            )[0].strip()
            title = " ".join(title_part.split())[:490] or f"SBI Recruitment ({advt_no or 'Notice'})"

            open_date = None
            close_date = None
            range_match = _SBI_RANGE_RE.search(card_text)
            if range_match:
                open_date = parse_indian_date(range_match.group(1))
                close_date = parse_indian_date(range_match.group(2))
            if close_date is None:
                last_match = _SBI_LAST_DATE_RE.search(card_text)
                if last_match:
                    close_date = parse_indian_date(last_match.group(1))

            pdf_url: str | None = None
            for link in container.find_all("a", href=True):
                lh = urljoin(base_url, str(link["href"]).strip())
                ll = link.get_text(" ", strip=True).lower()
                if ".pdf" in lh.lower() and ("advt" in lh.lower() or "english" in ll or "advertisement" in ll or "notification" in ll):
                    pdf_url = lh
                    break

            has_pdf = pdf_url is not None
            role_cat = classify_banking_role(f"{title} {advt_no or ''}")
            rel_type = detect_relationship_type(card_text)

            evidence: list[EvidenceRecord] = [
                EvidenceRecord(
                    field="recruitment_title",
                    value=title,
                    source_url=base_url,
                    evidence_text=card_text[:450],
                    extraction_method="html_card",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            ]
            if advt_no:
                evidence.append(
                    EvidenceRecord(
                        field="advertisement_number",
                        value=advt_no,
                        source_url=base_url,
                        evidence_text=f"ADVERTISEMENT NO: {advt_no}",
                        extraction_method="html_card",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if open_date:
                evidence.append(
                    EvidenceRecord(
                        field="application_opening_date",
                        value=open_date.isoformat(),
                        source_url=base_url,
                        evidence_text=f"Opening date parsed from: {card_text[:250]}",
                        extraction_method="html_card",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if close_date:
                evidence.append(
                    EvidenceRecord(
                        field="application_closing_date",
                        value=close_date.isoformat(),
                        source_url=base_url,
                        evidence_text=f"Closing date parsed from: {card_text[:250]}",
                        extraction_method="html_card",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if not has_pdf:
                evidence.append(
                    EvidenceRecord(
                        field="official_notification_link",
                        value=base_url,
                        source_url=base_url,
                        evidence_text="No direct advertisement PDF link matched in card; source_url references the official SBI Careers page.",
                        extraction_method="html_card",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )

            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=title,
                    advertisement_number=advt_no,
                    job_category=OpportunityCategory.BANKING,
                    post_names=[title[:290]],
                    application_opening_date=open_date,
                    application_closing_date=close_date,
                    official_application_link=apply_url,
                    official_notification_link=pdf_url or base_url,
                    is_listing_page_fallback=not has_pdf,
                    is_corrigendum=rel_type is not None,
                    relationship_type=rel_type,
                    department=f"Banking ({role_cat})" if role_cat != "OTHER" else None,
                    evidence=evidence,
                )
            )

        return results

