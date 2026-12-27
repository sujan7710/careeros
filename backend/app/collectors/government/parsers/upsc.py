"""UPSC official Active Examinations HTML table parser and official RSS feed parser.

Grounded in verified live structures observed on 2026-12-26:
1. https://www.upsc.gov.in/active-examinations/
   Table columns: Examination Name | Examination Notice No. | Date of Commencement of Examination | Last date for submission of Application
2. https://www.upsc.gov.in/rss-feed/
   RSS 2.0 XML (`application/rss+xml`) containing official recruitment advertisement PDF links.
"""

from urllib.parse import urljoin
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup

from app.collectors.government.parsers.base import GovernmentPortalParser
from app.collectors.government.parsers.common import detect_relationship_type, parse_indian_date
from app.models.enums import FieldVerificationStatus, OpportunityCategory
from app.schemas.government_notice import EvidenceRecord, StructuredRecruitmentExtraction


class UpscActiveExamsParser(GovernmentPortalParser):
    portal_key = "upsc_active_exams"
    portal_name = "Union Public Service Commission (UPSC)"
    official_listing_url = "https://www.upsc.gov.in/active-examinations/"
    structure_status = "VERIFIED_STATIC_HTML"

    def parse_listing(
        self, payload: str, *, base_url: str = "https://www.upsc.gov.in/active-examinations/"
    ) -> list[StructuredRecruitmentExtraction]:
        soup = BeautifulSoup(payload, "html.parser")
        results: list[StructuredRecruitmentExtraction] = []

        for row in soup.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 4:
                continue

            title = " ".join(cells[0].get_text(" ", strip=True).split())
            if not title:
                continue

            raw_notice_no = " ".join(cells[1].get_text(" ", strip=True).split())
            notice_no = None if raw_notice_no in ("", "—", "-", "N/A") else raw_notice_no
            exam_date = parse_indian_date(cells[2].get_text(" ", strip=True))
            closing_date = parse_indian_date(cells[3].get_text(" ", strip=True))

            link_el = cells[0].find("a", href=True)
            detail_url = urljoin(base_url, str(link_el["href"]).strip()) if link_el else base_url
            row_snippet = " | ".join(
                " ".join(c.get_text(" ", strip=True).split()) for c in cells[:4]
            )[:450]

            evidence = [
                EvidenceRecord(
                    field="recruitment_title",
                    value=title,
                    source_url=base_url,
                    evidence_text=row_snippet,
                    extraction_method="html_table",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            ]
            if notice_no:
                evidence.append(
                    EvidenceRecord(
                        field="advertisement_number",
                        value=notice_no,
                        source_url=base_url,
                        evidence_text=f"Examination Notice No.: {raw_notice_no}",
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
                        evidence_text=f"Date of Commencement of Examination: {cells[2].get_text(' ', strip=True)}",
                        extraction_method="html_table",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )
            if closing_date:
                evidence.append(
                    EvidenceRecord(
                        field="application_closing_date",
                        value=closing_date.isoformat(),
                        source_url=base_url,
                        evidence_text=f"Last date for submission of Application: {cells[3].get_text(' ', strip=True)}",
                        extraction_method="html_table",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )

            rel_type = detect_relationship_type(title)
            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=title[:490],
                    advertisement_number=notice_no,
                    job_category=OpportunityCategory.UPSC,
                    post_names=[title[:290]],
                    application_closing_date=closing_date,
                    examination_date=exam_date,
                    official_notification_link=detail_url,
                    is_corrigendum=rel_type is not None,
                    relationship_type=rel_type,
                    evidence=evidence,
                )
            )

        return results


class UpscRssFeedParser(GovernmentPortalParser):
    portal_key = "upsc_rss_feed"
    portal_name = "Union Public Service Commission (UPSC)"
    official_listing_url = "https://www.upsc.gov.in/rss-feed/"
    structure_status = "VERIFIED_RSS"

    def parse_listing(
        self, payload: str, *, base_url: str = "https://www.upsc.gov.in/rss-feed/"
    ) -> list[StructuredRecruitmentExtraction]:
        results: list[StructuredRecruitmentExtraction] = []
        root = ET.fromstring(payload)

        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()
            guid = (item.findtext("guid") or "").strip()

            if not link:
                continue
            resolved_title = desc or title or guid or link
            pub_date = parse_indian_date(pub_raw)
            rel_type = detect_relationship_type(f"{title} {desc}")

            evidence = [
                EvidenceRecord(
                    field="official_notification_link",
                    value=link,
                    source_url=base_url,
                    evidence_text=f"RSS item: {resolved_title}"[:400],
                    extraction_method="rss_xml",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            ]
            if pub_date:
                evidence.append(
                    EvidenceRecord(
                        field="publication_date",
                        value=pub_date.isoformat(),
                        source_url=base_url,
                        evidence_text=f"pubDate: {pub_raw}",
                        extraction_method="rss_xml",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )

            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=resolved_title[:490],
                    advertisement_number=guid if guid and guid != link else None,
                    job_category=OpportunityCategory.UPSC,
                    publication_date=pub_date,
                    official_notification_link=link,
                    is_corrigendum=rel_type is not None,
                    relationship_type=rel_type,
                    evidence=evidence,
                )
            )

        return results

