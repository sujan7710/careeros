"""Collector factory mapping ConnectorType / connector_key to implementations."""

from typing import Any

from app.collectors.base import BaseCollector
from app.collectors.government.portal_monitor import OfficialGovernmentPortalCollector
from app.collectors.private_jobs.arbeitnow import ArbeitnowCollector
from app.collectors.private_jobs.ashby import AshbyCollector
from app.collectors.private_jobs.greenhouse import GreenhouseCollector
from app.collectors.private_jobs.himalayas import HimalayasCollector
from app.collectors.private_jobs.jobicy import JobicyCollector
from app.collectors.private_jobs.lever import LeverCollector
from app.collectors.private_jobs.remoteok import RemoteOKCollector
from app.collectors.private_jobs.remotive import RemotiveCollector
from app.collectors.private_jobs.smartrecruiters import SmartRecruitersCollector
from app.models.enums import ConnectorType
from app.models.source import Source


def build_collector_for_source(
    source: Source,
    *,
    user_agent: str,
    default_timeout_seconds: int = 20,
    max_retries: int = 2,
    backoff_base_seconds: float = 1.0,
    respect_robots_txt: bool = True,
    max_gov_documents_per_check: int = 10,
    http_client: Any = None,
) -> BaseCollector:
    """Instantiate the appropriate collector for a configured Source record."""
    timeout = source.request_timeout_seconds or default_timeout_seconds
    delay = float(source.request_delay_seconds or 1.0)
    common: dict[str, Any] = {
        "user_agent": user_agent,
        "timeout_seconds": timeout,
        "respect_robots_txt": respect_robots_txt,
        "max_retries": max_retries,
        "backoff_base_seconds": backoff_base_seconds,
        "request_delay_seconds": delay,
        "http_client": http_client,
    }

    ctype = source.connector_type
    key = (source.connector_key or "").lower()

    if ctype == ConnectorType.GREENHOUSE or key == "greenhouse_public_api":
        return GreenhouseCollector(**common)
    if ctype == ConnectorType.LEVER or key == "lever_public_api":
        return LeverCollector(**common)
    if ctype == ConnectorType.ASHBY or key == "ashby_public_api":
        return AshbyCollector(**common)
    if ctype == ConnectorType.SMARTRECRUITERS or key == "smartrecruiters_public_api":
        return SmartRecruitersCollector(**common)
    if ctype == ConnectorType.REMOTIVE or key == "remotive_public_api":
        return RemotiveCollector(**common)
    if ctype == ConnectorType.JOBICY or key == "jobicy_public_api":
        return JobicyCollector(**common)
    if ctype == ConnectorType.HIMALAYAS or key == "himalayas_public_api":
        return HimalayasCollector(**common)
    if ctype == ConnectorType.ARBEITNOW or key == "arbeitnow_public_api":
        return ArbeitnowCollector(**common)
    if ctype == ConnectorType.REMOTEOK or key == "remoteok_public_api":
        return RemoteOKCollector(**common)
    if ctype in (
        ConnectorType.OFFICIAL_PORTAL,
        ConnectorType.OFFICIAL_PDF,
        ConnectorType.GOVERNMENT_EXAM_CALENDAR,
    ) or key in (
        "official_government_portal",
        "official_pdf",
        "government_exam_calendar",
    ):
        return OfficialGovernmentPortalCollector(
            max_documents_per_check=max_gov_documents_per_check,
            **common,
        )

    raise ValueError(
        f"No collector registered for source '{source.name}' "
        f"(connector_type={ctype}, connector_key={source.connector_key})."
    )

