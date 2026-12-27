"""IBPS official recruitment parser (fixture-ready; live endpoint unreachable during audit).

Live audit on 2026-12-26:
- https://www.ibps.in/ and /robots.txt failed with ConnectError from this environment.
- Keep source NEEDS_CONNECTOR_REVIEW until authorized reachability and official markup are verified.
"""

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.collectors.government.parsers.base import GovernmentPortalParser
from app.collectors.government.parsers.common import detect_relationship_type, parse_indian_date
from app.models.enums import FieldVerificationStatus, OpportunityCategory
from app.schemas.government_notice import EvidenceRecord, StructuredRecruitmentExtraction


class IbpsNoticeParser(GovernmentPortalParser):
    portal_key = "ibps"
    portal_name = "Institute of Banking Personnel Selection (IBPS)"
    official_listing_url = "https://www.ibps.in/"
    structure_status = "UNREACHABLE_AUDIT"

    def parse_listing(
        self, payload: str, *, base_url: str = "https://www.ibps.in/"
    ) -> list[StructuredRecruitmentExtraction]:
        soup = BeautifulSoup(payload, "html.parser")
        results: list[StructuredRecruitmentExtraction] = []

        for anchor in soup.find_all("a", href=True):
            title = " ".join(anchor.get_text(" ", strip=True).split())
            if not title:
                continue
            href = urljoin(base_url, str(anchor["href"]).strip())
            lower_title = title.lower()
            if not any(
                kw in lower_title
                for kw in ("crp", "notification", "recruitment", "corrigendum", "addendum", "exam", "calendar")
            ):
                continue
            parent_text = " ".join(anchor.parent.get_text(" ", strip=True).split()) if anchor.parent else title
            pub_date = parse_indian_date(parent_text)
            rel_type = detect_relationship_type(title)

            results.append(
                StructuredRecruitmentExtraction(
                    organization=self.portal_name,
                    recruitment_title=title[:490],
                    job_category=OpportunityCategory.BANKING,
                    publication_date=pub_date,
                    official_notification_link=href,
                    is_corrigendum=rel_type is not None,
                    relationship_type=rel_type,
                    evidence=[
                        EvidenceRecord(
                            field="recruitment_title",
                            value=title,
                            source_url=base_url,
                            evidence_text=parent_text[:400],
                            extraction_method="html_anchor",
                            verification_status=FieldVerificationStatus.UNVERIFIED,
                        )
                    ],
                )
            )
        return results

