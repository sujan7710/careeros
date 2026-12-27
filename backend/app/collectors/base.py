"""Shared collector interfaces, normalized DTOs, and provenance helpers."""

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.models.enums import (
    DocumentExtractionStatus,
    GeographicScope,
    OpportunityCategory,
    OpportunityType,
    PayStatus,
    PipelineType,
    WorkMode,
)


def compute_content_hash(content: str | bytes) -> str:
    """Compute deterministic SHA-256 hex digest for source provenance tracking."""
    raw = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(raw).hexdigest()


@dataclass(slots=True)
class RawArtifact:
    """Immutable fetched payload prior to normalization and persistence."""

    source_url: str
    content_type: str
    content_hash: str
    body: str | bytes
    external_id: str | None = None
    source_page_url: str | None = None
    document_title: str | None = None
    http_status: int | None = None
    http_etag: str | None = None
    http_last_modified: str | None = None
    extracted_text: str | None = None
    extraction_status: DocumentExtractionStatus = DocumentExtractionStatus.NOT_APPLICABLE
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class NormalizedOpportunity:
    """Common normalized contract shared by both private and government pipelines.

    Rules:
    - Never invent salary figures. Leave compensation fields None and set
      pay_status=PayStatus.PAY_NOT_DISCLOSED unless explicitly stated by source.
    - Never invent experience requirements, remote status, or deadlines.
    - Always preserve source_url and external_id for deduplication and provenance.
    """

    external_id: str
    source_url: str
    pipeline: PipelineType
    opportunity_type: OpportunityType
    category: OpportunityCategory
    title: str
    organization: str
    department: str | None = None
    advertisement_number: str | None = None
    summary: str | None = None
    description_text: str | None = None
    location_text: str | None = None
    state: str | None = None
    country: str | None = "India"
    work_mode: WorkMode = WorkMode.UNKNOWN
    geographic_scope: GeographicScope = GeographicScope.UNKNOWN
    pay_status: PayStatus = PayStatus.PAY_NOT_DISCLOSED
    pay_currency: str | None = None
    compensation_min_annual: Decimal | None = None
    compensation_max_annual: Decimal | None = None
    pay_level: str | None = None
    basic_pay: Decimal | None = None
    allowances_info: str | None = None
    compensation_raw: str | None = None
    published_at: datetime | None = None
    application_start_at: datetime | None = None
    application_deadline_at: datetime | None = None
    fee_payment_deadline_at: datetime | None = None
    exam_date_at: datetime | None = None
    vacancies_count: int | None = None
    eligibility_summary: str | None = None
    content_hash: str | None = None
    metadata_json: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class CollectionResult:
    """Result envelope emitted by any source collector run."""

    artifacts: list[RawArtifact] = field(default_factory=list)
    opportunities: list[NormalizedOpportunity] = field(default_factory=list)
    http_status: int | None = None
    primary_content_hash: str | None = None
    warnings: list[str] = field(default_factory=list)
    request_metadata: dict[str, Any] = field(default_factory=dict)


class CollectorError(Exception):
    """Base error raised by collectors or safe HTTP fetching."""

    def __init__(self, message: str, *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.http_status = http_status


class RobotsDisallowedError(CollectorError):
    """Raised when a target path is disallowed by robots.txt."""


class AccessRestrictedError(CollectorError):
    """Raised on HTTP 401/403 without attempting any bypass."""


class RateLimitExceededError(CollectorError):
    """Raised when HTTP 429 persists after bounded retries."""


class InvalidPayloadError(CollectorError):
    """Raised when a provider returns malformed or unexpected JSON/HTML."""


class BaseCollector(ABC):
    """Abstract base class for respectful, rate-limited source collectors."""

    connector_key: str

    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: int = 20,
        respect_robots_txt: bool = True,
        max_retries: int = 2,
        backoff_base_seconds: float = 1.0,
        request_delay_seconds: float = 1.0,
        http_client: Any = None,
    ) -> None:
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.respect_robots_txt = respect_robots_txt
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        self.request_delay_seconds = request_delay_seconds
        self.http_client = http_client

    @abstractmethod
    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        """Fetch raw source artifacts and normalize them without persisting."""
