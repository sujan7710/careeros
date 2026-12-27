"""Free public Arbeitnow job board API collector (JOB_PORTAL pipeline).

Official public endpoint (zero API key required):
  https://www.arbeitnow.com/api/job-board-api

Covers international/European & remote roles including entry-level/graduate roles.
Preserves canonical Arbeitnow listing URL and attribution.
"""

import json
from datetime import datetime, timezone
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


def parse_arbeitnow_job(job: dict[str, Any]) -> NormalizedOpportunity:
    if not isinstance(job, dict) or not job.get("slug"):
        raise InvalidPayloadError("Arbeitnow job item is missing 'slug'.")
    slug = str(job["slug"]).strip()
    source_url = str(job.get("url") or "").strip()
    if not source_url:
        raise InvalidPayloadError(f"Arbeitnow job {slug} is missing 'url'.")

    title = str(job.get("title") or "").strip() or "Untitled Role"
    company = str(job.get("company_name") or "").strip() or "Unknown Employer"
    location = str(job.get("location") or "").strip() or None
    work_mode = WorkMode.REMOTE if job.get("remote") is True else WorkMode.UNKNOWN

    created = job.get("created_at")
    published_at = None
    if isinstance(created, (int, float)) and created > 0:
        try:
            published_at = datetime.fromtimestamp(float(created), tz=timezone.utc)
        except (OSError, ValueError, OverflowError):
            published_at = None

    job_types = job.get("job_types")
    emp_type = (
        ", ".join(str(x).strip() for x in job_types if x)
        if isinstance(job_types, list)
        else None
    )
    tags = job.get("tags")
    dept = (
        str(tags[0]).strip()
        if isinstance(tags, list) and tags and isinstance(tags[0], str)
        else None
    )

    return NormalizedOpportunity(
        external_id=f"arbeitnow:{slug[:200]}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=company,
        department=dept,
        description_text=job.get("description") if isinstance(job.get("description"), str) else None,
        location_text=location[:295] if location else None,
        work_mode=work_mode,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        published_at=published_at,
        content_hash=compute_content_hash(json.dumps(job, sort_keys=True, default=str)),
        metadata_json={
            "attribution": "Arbeitnow (https://www.arbeitnow.com)",
            "preserve_canonical_url": True,
            "source_category": "JOB_PORTAL",
            "is_direct_employer": False,
            "source_department": dept,
            "employment_type": emp_type,
            "tags": tags if isinstance(tags, list) else [],
            "application_url": source_url,
        },
    )


class ArbeitnowCollector(BaseCollector):
    """Collects public jobs from https://www.arbeitnow.com/api/job-board-api."""

    connector_key = "arbeitnow_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        url = str(
            source_config.get("base_url") or "https://www.arbeitnow.com/api/job-board-api"
        ).strip()
        max_items = min(max(int(source_config.get("max_items", 100)), 1), 300)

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
                f"Arbeitnow returned invalid JSON: {exc}",
                http_status=resp.status_code,
            ) from exc

        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise InvalidPayloadError(
                "Arbeitnow response did not contain a 'data' list.",
                http_status=resp.status_code,
            )

        body_hash = compute_content_hash(resp.content)
        opportunities: list[NormalizedOpportunity] = []
        warnings = list(resp.warnings)
        for idx, job in enumerate(data[:max_items]):
            try:
                opportunities.append(parse_arbeitnow_job(job))
            except InvalidPayloadError as exc:
                warnings.append(f"Skipped Arbeitnow job at index {idx}: {exc.message}")

        return CollectionResult(
            artifacts=[
                RawArtifact(
                    source_url=resp.url,
                    source_page_url=url,
                    document_title="Arbeitnow Public Job Board API",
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
                "total_found_remote": len(data),
                "fetched_count": len(opportunities),
                "is_complete_snapshot": False,
            },
        )

