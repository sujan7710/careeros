"""Official government portal monitoring, candidate notice discovery, and PDF archiving."""

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.collectors.base import (
    CollectionResult,
    CollectorError,
    InvalidPayloadError,
    NormalizedOpportunity,
    RawArtifact,
    compute_content_hash,
)
from app.collectors.government.base import BaseGovernmentCollector
from app.collectors.http_client import SafeHttpClient
from app.models.enums import (
    DocumentExtractionStatus,
    GeographicScope,
    OpportunityCategory,
    OpportunityType,
    PayStatus,
    PipelineType,
)
from app.services.pdf_extractor import extract_pdf_text

logger = logging.getLogger(__name__)

# Keywords used conservatively to identify candidate recruitment/exam links.
DEFAULT_NOTICE_KEYWORDS = (
    "notification",
    "recruitment",
    "advertisement",
    "advt",
    "corrigendum",
    "examination",
    "exam",
    "admit card",
    "hall ticket",
    "result",
    "vacancy",
    "vacancies",
    "important notice",
    "calendar",
    "annual planner",
)

ALLOWED_HTML_TYPES = ("text/html", "application/xhtml+xml")
ALLOWED_FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml")
ALLOWED_DOC_TYPES = ("application/pdf", "text/html", "application/xhtml+xml")


@dataclass(slots=True)
class CandidateNoticeLink:
    """Discovered link pointing to a potential government notification or PDF."""

    url: str
    title: str
    is_pdf: bool
    matched_keywords: list[str]


class GovernmentNoticeParser(ABC):
    """Pluggable parser interface for source-specific government portals."""

    @abstractmethod
    def discover_notice_links(
        self, html: str, *, base_url: str, keywords: tuple[str, ...]
    ) -> list[CandidateNoticeLink]:
        """Extract candidate notice links from a fetched official HTML page."""


class GenericKeywordNoticeParser(GovernmentNoticeParser):
    """Conservative anchor scanner discovering candidate recruitment & PDF links."""

    def discover_notice_links(
        self, html: str, *, base_url: str, keywords: tuple[str, ...] = DEFAULT_NOTICE_KEYWORDS
    ) -> list[CandidateNoticeLink]:
        soup = BeautifulSoup(html, "html.parser")
        seen_urls: set[str] = set()
        results: list[CandidateNoticeLink] = []

        for anchor in soup.find_all("a", href=True):
            raw_href = str(anchor["href"]).strip()
            if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue

            full_url = urljoin(base_url, raw_href)
            parsed = urlsplit(full_url)
            if parsed.scheme not in ("http", "https"):
                continue

            text = " ".join(anchor.get_text(" ", strip=True).split())
            lower_text = text.lower()
            lower_path = parsed.path.lower()
            is_pdf = lower_path.endswith(".pdf") or ".pdf" in lower_path

            # Match whole words/phrases against anchor text and URL path (not domain hostname).
            matched = [
                kw
                for kw in keywords
                if re.search(rf"\b{re.escape(kw)}\b", lower_text)
                or re.search(rf"\b{re.escape(kw)}\b", lower_path.replace("-", " ").replace("_", " "))
            ]
            if not matched and not is_pdf:
                continue

            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            title = text or parsed.path.rsplit("/", 1)[-1] or full_url
            results.append(
                CandidateNoticeLink(
                    url=full_url,
                    title=title[:490],
                    is_pdf=is_pdf,
                    matched_keywords=matched,
                )
            )

        return results


def _safe_external_id_from_url(prefix: str, url: str) -> str:
    digest = compute_content_hash(url)[:24]
    return f"{prefix}:{digest}"


def _clean_content_type(header_val: str) -> str:
    return header_val.split(";", 1)[0].strip().lower()


class OfficialGovernmentPortalCollector(BaseGovernmentCollector):
    """Monitors official government portals, discovers notices, and archives PDFs."""

    connector_key = "official_government_portal"

    def __init__(
        self,
        *,
        parser: GovernmentNoticeParser | None = None,
        max_documents_per_check: int = 10,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.parser = parser or GenericKeywordNoticeParser()
        self.max_documents_per_check = max_documents_per_check

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        self.validate_official_source(source_config)
        base_url = str(source_config["base_url"]).strip()
        organization = str(source_config.get("organization") or base_url).strip()
        category_raw = source_config.get("category") or OpportunityCategory.CENTRAL_GOVT.value
        category = (
            category_raw
            if isinstance(category_raw, OpportunityCategory)
            else OpportunityCategory(str(category_raw))
        )
        source_slug = re.sub(r"[^a-z0-9]+", "-", organization.lower()).strip("-") or "govt"
        keywords = tuple(
            str(kw).lower()
            for kw in source_config.get("notice_keywords", DEFAULT_NOTICE_KEYWORDS)
        )
        max_docs = int(source_config.get("max_documents_per_check", self.max_documents_per_check))
        fetch_documents = bool(source_config.get("fetch_documents", True))
        same_domain_only = bool(source_config.get("same_domain_only", True))
        source_host = urlsplit(base_url).netloc.lower()

        client: SafeHttpClient = self.http_client or SafeHttpClient(
            user_agent=self.user_agent,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
            backoff_base_seconds=self.backoff_base_seconds,
            request_delay_seconds=self.request_delay_seconds,
            respect_robots_txt=self.respect_robots_txt,
        )

        # 1. Fetch official source page (respecting robots.txt and rate limits).
        page_resp = await client.get(
            base_url,
            accept="text/html,application/xhtml+xml,application/pdf,*/*",
            check_robots_txt=self.respect_robots_txt,
            robots_policy_url=source_config.get("robots_policy_url"),
            delay_seconds=self.request_delay_seconds,
        )

        page_ct = _clean_content_type(page_resp.content_type)
        warnings = list(page_resp.warnings)
        page_hash = compute_content_hash(page_resp.content)
        artifacts: list[RawArtifact] = []
        opportunities: list[NormalizedOpportunity] = []

        # Support direct OFFICIAL_PDF sources cleanly.
        if page_ct == "application/pdf" or base_url.lower().endswith(".pdf"):
            pdf_result = extract_pdf_text(page_resp.content)
            if pdf_result.error_message:
                warnings.append(pdf_result.error_message)
            artifacts.append(
                RawArtifact(
                    source_url=page_resp.url,
                    source_page_url=base_url,
                    document_title=str(source_config.get("title") or organization),
                    content_type=page_resp.content_type,
                    content_hash=page_hash,
                    body=page_resp.content,
                    http_status=page_resp.status_code,
                    http_etag=page_resp.etag,
                    http_last_modified=page_resp.last_modified,
                    extracted_text=pdf_result.extracted_text,
                    extraction_status=pdf_result.status,
                    headers=page_resp.headers,
                )
            )
            return CollectionResult(
                artifacts=artifacts,
                opportunities=[],
                http_status=page_resp.status_code,
                primary_content_hash=page_hash,
                warnings=warnings,
                request_metadata={
                    "robots_status": page_resp.robots_status,
                    "retries_used": page_resp.retries_used,
                    "direct_pdf": True,
                },
            )

        # Support official RSS/XML recruitment feeds cleanly (e.g., UPSC rss-feed).
        if page_ct in ALLOWED_FEED_TYPES:
            artifacts.append(
                RawArtifact(
                    source_url=page_resp.url,
                    source_page_url=base_url,
                    document_title=f"{organization} — RSS Feed",
                    content_type=page_resp.content_type,
                    content_hash=page_hash,
                    body=page_resp.content,
                    http_status=page_resp.status_code,
                    http_etag=page_resp.etag,
                    http_last_modified=page_resp.last_modified,
                    extraction_status=DocumentExtractionStatus.NOT_APPLICABLE,
                    headers=page_resp.headers,
                )
            )
            return CollectionResult(
                artifacts=artifacts,
                opportunities=[],
                http_status=page_resp.status_code,
                primary_content_hash=page_hash,
                warnings=warnings,
                request_metadata={
                    "robots_status": page_resp.robots_status,
                    "retries_used": page_resp.retries_used,
                    "is_rss_feed": True,
                },
            )

        if page_ct not in ALLOWED_HTML_TYPES:
            raise InvalidPayloadError(
                f"Unexpected content-type '{page_resp.content_type}' from {base_url}",
                http_status=page_resp.status_code,
            )

        # 2. Archive listing page snapshot.
        artifacts.append(
            RawArtifact(
                source_url=page_resp.url,
                source_page_url=base_url,
                document_title=f"{organization} — Listing Page",
                content_type=page_resp.content_type,
                content_hash=page_hash,
                body=page_resp.content,
                http_status=page_resp.status_code,
                http_etag=page_resp.etag,
                http_last_modified=page_resp.last_modified,
                extraction_status=DocumentExtractionStatus.NOT_APPLICABLE,
                headers=page_resp.headers,
            )
        )

        # 3. Extract candidate notice links conservatively.
        links = self.parser.discover_notice_links(
            page_resp.text, base_url=page_resp.url, keywords=keywords
        )
        if same_domain_only:
            links = [
                lnk
                for lnk in links
                if urlsplit(lnk.url).netloc.lower() == source_host
                or urlsplit(lnk.url).netloc.lower().endswith("." + source_host)
            ]

        geo_scope = (
            GeographicScope.TAMIL_NADU
            if category == OpportunityCategory.TNPSC
            else GeographicScope.ALL_INDIA
        )

        # 4. Fetch permitted candidate PDF/HTML notice documents (bounded).
        fetched_count = 0
        for link in links:
            opp_type = (
                OpportunityType.COMPETITIVE_EXAM
                if any(k in link.matched_keywords for k in ("exam", "examination", "calendar", "annual planner"))
                else OpportunityType.GOVT_RECRUITMENT
            )
            doc_hash: str | None = None

            if fetch_documents and fetched_count < max_docs:
                fetched_count += 1
                try:
                    doc_resp = await client.get(
                        link.url,
                        accept="application/pdf,text/html,application/xhtml+xml,*/*",
                        check_robots_txt=self.respect_robots_txt,
                        robots_policy_url=source_config.get("robots_policy_url"),
                        delay_seconds=self.request_delay_seconds,
                    )
                    doc_ct = _clean_content_type(doc_resp.content_type)
                    if doc_ct in ALLOWED_DOC_TYPES or link.is_pdf:
                        doc_hash = compute_content_hash(doc_resp.content)
                        extraction_status = DocumentExtractionStatus.NOT_APPLICABLE
                        extracted_text: str | None = None
                        if doc_ct == "application/pdf" or link.is_pdf:
                            pdf_res = extract_pdf_text(doc_resp.content)
                            extraction_status = pdf_res.status
                            extracted_text = pdf_res.extracted_text
                            if pdf_res.error_message:
                                warnings.append(f"{link.url}: {pdf_res.error_message}")

                        artifacts.append(
                            RawArtifact(
                                source_url=doc_resp.url,
                                source_page_url=page_resp.url,
                                document_title=link.title,
                                content_type=doc_resp.content_type,
                                content_hash=doc_hash,
                                body=doc_resp.content,
                                external_id=_safe_external_id_from_url(source_slug, link.url),
                                http_status=doc_resp.status_code,
                                http_etag=doc_resp.etag,
                                http_last_modified=doc_resp.last_modified,
                                extracted_text=extracted_text,
                                extraction_status=extraction_status,
                                headers=doc_resp.headers,
                            )
                        )
                    else:
                        warnings.append(
                            f"Skipped unsupported document content-type '{doc_resp.content_type}' at {link.url}"
                        )
                except CollectorError as exc:
                    warnings.append(f"Skipped notice document {link.url}: {exc.message}")

            # Emit unverified normalized pointer record ONLY — never fabricate salary/eligibility/deadlines.
            opportunities.append(
                NormalizedOpportunity(
                    external_id=_safe_external_id_from_url(source_slug, link.url),
                    source_url=link.url,
                    pipeline=PipelineType.GOVERNMENT,
                    opportunity_type=opp_type,
                    category=category,
                    title=link.title,
                    organization=organization,
                    state="Tamil Nadu" if category == OpportunityCategory.TNPSC else None,
                    geographic_scope=geo_scope,
                    pay_status=PayStatus.PAY_NOT_DISCLOSED,
                    content_hash=doc_hash or compute_content_hash(f"{link.url}|{link.title}"),
                    metadata_json={
                        "source_page_url": page_resp.url,
                        "is_pdf": link.is_pdf,
                        "matched_keywords": link.matched_keywords,
                        "verification_note": "Auto-discovered candidate notice link; requires source-specific parsing or manual verification.",
                    },
                )
            )

        return CollectionResult(
            artifacts=artifacts,
            opportunities=opportunities,
            http_status=page_resp.status_code,
            primary_content_hash=page_hash,
            warnings=warnings,
            request_metadata={
                "robots_status": page_resp.robots_status,
                "retries_used": page_resp.retries_used,
                "candidate_links_discovered": len(links),
                "documents_fetched": fetched_count,
            },
        )

