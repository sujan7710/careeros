"""Base interfaces for official Indian government recruitment and exam monitors."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.collectors.base import BaseCollector
from app.models.enums import NotificationVersionType, OpportunityCategory


@dataclass(slots=True)
class GovernmentNoticeMetadata:
    """Metadata envelope for official notices, corrigenda, admit cards, and results."""

    category: OpportunityCategory
    notice_type: NotificationVersionType
    official_url: str
    pdf_url: str | None = None
    advertisement_number: str | None = None
    published_at: datetime | None = None
    title: str | None = None


class BaseGovernmentCollector(BaseCollector):
    """Base contract for official government portal and exam calendar collectors.

    Implementations MUST:
    - Only fetch permitted public pages and official PDFs.
    - Respect robots.txt, site terms, and rate limits.
    - Never bypass CAPTCHAs, authentication, or anti-bot controls.
    - Emit immutable raw artifacts so corrigenda and revisions preserve history.
    """

    def validate_official_source(self, source_config: dict[str, Any]) -> None:
        base_url = source_config.get("base_url")
        if not base_url or not str(base_url).startswith(("https://", "http://")):
            raise ValueError("Government collector source_config requires a valid 'base_url'.")

