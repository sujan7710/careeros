"""SSC official notice parser (fixture-ready; live homepage is a client-side JS SPA).

Live audit on 2026-12-26:
- https://ssc.gov.in/ returned HTTP 200 with 0 static <a> anchors and 7 <script> tags.
- https://ssc.gov.in/robots.txt returned HTTP 404.
- Keep source NEEDS_CONNECTOR_REVIEW until an authorized public JSON feed or permitted rendering strategy is verified.
"""

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.collectors.government.parsers.base import GovernmentPortalParser
from app.collectors.government.parsers.common import detect_relationship_type, parse_indian_date
from app.models.enums import FieldVerificationStatus, OpportunityCategory
from app.schemas.government_notice import EvidenceRecord, StructuredRecruitmentExtraction


class SscNoticeParser(GovernmentPortalParser):
    portal_key = "ssc"
    portal_name = "Staff Selection Commission (SSC)"
    official_listing_url = "https://ssc.gov.in/"
    structure_status = "SPA_NEEDS_REVIEW"

    def parse_listing(
        self, payload: str, *, base_url: str = "https://ssc.gov.in/"
    ) -> list[StructuredRecruitmentExtraction]:
        """Parse static notice markup (e.g., notice cards/rows) when provided by fixture or renderer."""
        soup = BeautifulSoup(payload, "html.parser")
        results: list[StructuredRecruitmentExtraction] = []

        for row in soup.find_all(["tr", "li"]):
            anchor = row.find("a", href=True)
            if not anchor:
                continue
            title = " ".join(anchor.get_text(" ", strip=True).split())
            if not title or len(title) < 6:
                continue
            href = urljoin(base_url, str(anchor["href"]).strip())
            row_text = " ".join(row.get_text(" ", strip=True).split())
            pub_date = parse_indian_date(row_text)
            rel_type = detect_relationship_type(title)

            evidence = [
                EvidenceRecord(
                    field="recruitment_title",
                    value=title,
                    source_url=base_url,
                    evidence_text=row_text[:400],
                    extraction_method="html_list",
                    verification_status=FieldVerificationStatus.UNVERIFIED,
                )
            ]
            if pub_date:
                evidence.append(
                    EvidenceRecord(
                        field="publication_date",
                        value=pub_date.isoformat(),
                        source_url=base_url,
                        evidence_text=row_text[:400],
                        extraction_method="html_list",
                        verification_status=FieldVerificationStatus.UNVERIFIED,
                    )
                )

            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=title[:490],
                    job_category=OpportunityCategory.SSC,
                    publication_date=pub_date,
                    official_notification_link=href,
                    is_corrigendum=rel_type is not None,
                    relationship_type=rel_type,
                    evidence=evidence,
                )
            )
        return results

