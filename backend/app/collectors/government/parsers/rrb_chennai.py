"""RRB Chennai official notice parser (fixture-ready; live endpoint unreachable during audit).

Live audit on 2026-12-26:
- https://www.rrbchennai.gov.in/ and /robots.txt failed with ConnectError from this environment.
- Keep source NEEDS_CONNECTOR_REVIEW until authorized reachability and official markup are verified.
"""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.collectors.government.parsers.base import GovernmentPortalParser
from app.collectors.government.parsers.common import detect_relationship_type, parse_indian_date
from app.models.enums import FieldVerificationStatus, OpportunityCategory
from app.schemas.government_notice import EvidenceRecord, StructuredRecruitmentExtraction


class RrbChennaiNoticeParser(GovernmentPortalParser):
    portal_key = "rrb_chennai"
    portal_name = "Railway Recruitment Board Chennai"
    official_listing_url = "https://www.rrbchennai.gov.in/"
    structure_status = "UNREACHABLE_AUDIT"

    def parse_listing(
        self, payload: str, *, base_url: str = "https://www.rrbchennai.gov.in/"
    ) -> list[StructuredRecruitmentExtraction]:
        soup = BeautifulSoup(payload, "html.parser")
        results: list[StructuredRecruitmentExtraction] = []

        for row in soup.find_all(["tr", "li"]):
            anchor = row.find("a", href=True)
            if not anchor:
                continue
            title = " ".join(anchor.get_text(" ", strip=True).split())
            if not title:
                continue
            href = urljoin(base_url, str(anchor["href"]).strip())
            row_text = " ".join(row.get_text(" ", strip=True).split())
            cen_match = re.search(r"\b(CEN\s*(?:No\.?)?\s*\d{2}/\d{4})\b", row_text, re.I)
            cen_no = " ".join(cen_match.group(1).split()) if cen_match else None
            pub_date = parse_indian_date(row_text)
            rel_type = detect_relationship_type(title)

            evidence = [
                EvidenceRecord(
                    field="recruitment_title",
                    value=title,
                    source_url=base_url,
                    evidence_text=row_text[:400],
                    extraction_method="html_row",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            ]
            if cen_no:
                evidence.append(
                    EvidenceRecord(
                        field="advertisement_number",
                        value=cen_no,
                        source_url=base_url,
                        evidence_text=row_text[:400],
                        extraction_method="html_row",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )

            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=title[:490],
                    advertisement_number=cen_no,
                    job_category=OpportunityCategory.RAILWAYS,
                    publication_date=pub_date,
                    official_notification_link=href,
                    is_corrigendum=rel_type is not None,
                    relationship_type=rel_type,
                    evidence=evidence,
                )
            )
        return results

