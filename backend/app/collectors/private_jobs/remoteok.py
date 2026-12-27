"""Free public Remote OK JSON API collector (JOB_PORTAL pipeline).

Official public endpoint (zero API key required):
  https://remoteok.com/api

Compliance per Remote OK API Terms (embedded in response index 0):
- Must preserve canonical Remote OK URL and credit Remote OK as source.
- Must NOT use the Remote OK logo.
- Index 0 is a legal notice object and is skipped safely.
"""

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.collectors.base import (
    BaseCollector,
    CollectionResult,
    InvalidPayloadError,
    NormalizedOpportunity,
    RawArtifact,
    compute_content_hash,
)
from app.collectors.http_client import SafeHttpClient
from app.models.enums import (
    DocumentExtractionStatus,
    OpportunityCategory,
    OpportunityType,
    PayStatus,
    PipelineType,
    WorkMode,
)


def parse_remoteok_job(job: dict[str, Any]) -> NormalizedOpportunity:
    if not isinstance(job, dict) or not job.get("id"):
        raise InvalidPayloadError("Remote OK job item is missing 'id'.")
    job_id = str(job["id"]).strip()
    source_url = str(job.get("url") or job.get("apply_url") or "").strip()
    if not source_url:
        raise InvalidPayloadError(f"Remote OK job {job_id} is missing 'url'.")

    title = str(job.get("position") or "").strip() or "Untitled Role"
    company = str(job.get("company") or "").strip() or "Unknown Employer"
    location = str(job.get("location") or "").strip() or "Remote"

    published_at = None
    date_raw = job.get("date")
    if isinstance(date_raw, str) and date_raw.strip():
        try:
            dt = datetime.fromisoformat(date_raw.strip().replace("Z", "+00:00"))
            published_at = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except ValueError:
            published_at = None

    pay_status = PayStatus.PAY_NOT_DISCLOSED
    comp_min: Decimal | None = None
    comp_max: Decimal | None = None
    try:
        lo_v = int(job.get("salary_min") or 0)
        hi_v = int(job.get("salary_max") or 0)
        if lo_v > 0 or hi_v > 0:
            comp_min = Decimal(lo_v) if lo_v > 0 else None
            comp_max = Decimal(hi_v) if hi_v > 0 else None
            pay_status = PayStatus.DISCLOSED
    except (TypeError, ValueError):
        pay_status = PayStatus.PAY_NOT_DISCLOSED

    tags = job.get("tags")
    dept = (
        str(tags[0]).strip()
        if isinstance(tags, list) and tags and isinstance(tags[0], str)
        else None
    )

    return NormalizedOpportunity(
        external_id=f"remoteok:{job_id}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=company,
        department=dept,
        description_text=job.get("description") if isinstance(job.get("description"), str) else None,
        location_text=location[:295],
        work_mode=WorkMode.REMOTE,
        pay_status=pay_status,
        pay_currency="USD" if pay_status == PayStatus.DISCLOSED else None,
        compensation_min_annual=comp_min,
        compensation_max_annual=comp_max,
        published_at=published_at,
        content_hash=compute_content_hash(json.dumps(job, sort_keys=True, default=str)),
        metadata_json={
            "attribution": "Remote OK (https://remoteok.com)",
            "preserve_canonical_url": True,
            "source_category": "JOB_PORTAL",
            "is_direct_employer": False,
            "source_department": dept,
            "tags": tags if isinstance(tags, list) else [],
            "application_url": source_url,
        },
    )


class RemoteOKCollector(BaseCollector):
    """Collects public remote jobs from https://remoteok.com/api."""

    connector_key = "remoteok_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        url = str(source_config.get("base_url") or "https://remoteok.com/api").strip()
        max_items = min(max(int(source_config.get("max_items", 100)), 1), 150)

        client: SafeHttpClient = self.http_client or SafeHttpClient(
            user_agent=self.user_agent,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
            backoff_base_seconds=self.backoff_base_seconds,
            request_delay_seconds=self.request_delay_seconds,
            respect_robots_txt=self.respect_robots_txt,
        )
        resp = await client.get(
            url,
            accept="application/json",
            check_robots_txt=bool(source_config.get("check_robots_txt", False)),
            delay_seconds=self.request_delay_seconds,
        )
        try:
            payload = json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise InvalidPayloadError(
                f"Remote OK returned invalid JSON: {exc}",
                http_status=resp.status_code,
            ) from exc

        if not isinstance(payload, list):
            raise InvalidPayloadError(
                "Remote OK response was not a JSON array.",
                http_status=resp.status_code,
            )

        body_hash = compute_content_hash(resp.content)
        opportunities: list[NormalizedOpportunity] = []
        warnings = list(resp.warnings)
        job_items = [x for x in payload if isinstance(x, dict) and x.get("id")]
        for idx, job in enumerate(job_items[:max_items]):
            try:
                opportunities.append(parse_remoteok_job(job))
            except InvalidPayloadError as exc:
                warnings.append(f"Skipped Remote OK job at index {idx}: {exc.message}")

        return CollectionResult(
            artifacts=[
                RawArtifact(
                    source_url=resp.url,
                    source_page_url=url,
                    document_title="Remote OK Public API",
                    content_type=resp.content_type,
                    content_hash=body_hash,
                    body=resp.content,
                    http_status=resp.status_code,
                    extraction_status=DocumentExtractionStatus.NOT_APPLICABLE,
                    headers=resp.headers,
                )
            ],
            opportunities=opportunities,
            http_status=resp.status_code,
            primary_content_hash=body_hash,
            warnings=warnings,
            request_metadata={
                "total_found_remote": len(job_items),
                "fetched_count": len(opportunities),
                "is_complete_snapshot": False,
            },
        )

