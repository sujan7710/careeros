"""Free public Remotive remote jobs API collector (JOB_PORTAL pipeline).

Terms & attribution:
- Official endpoint: https://remotive.com/api/remote-jobs
- Free with NO API key required.
- Attribution required: keep original Remotive URL and cite source as "Remotive".
- Never syndicate Remotive jobs to third-party mass aggregators (LinkedIn/Google Jobs).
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


def parse_remotive_job(job: dict[str, Any]) -> NormalizedOpportunity:
    """Map one Remotive API job entry to NormalizedOpportunity preserving attribution."""
    if not isinstance(job, dict) or not job.get("id"):
        raise InvalidPayloadError("Remotive job item is missing required field 'id'.")

    job_id = str(job["id"])
    source_url = str(job.get("url") or "").strip()
    if not source_url:
        raise InvalidPayloadError(f"Remotive job {job_id} is missing 'url'.")

    pub_raw = job.get("publication_date")
    published_at = None
    if isinstance(pub_raw, str):
        try:
            published_at = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
        except ValueError:
            published_at = None

    salary_raw = str(job.get("salary") or "").strip() or None
    req_loc = str(job.get("candidate_required_location") or "").strip() or "Remote"
    title = str(job.get("title") or "").strip() or "Untitled Role"
    company = str(job.get("company_name") or "").strip() or "Unknown Employer"
    cat = str(job.get("category") or "").strip() or None
    emp_type = str(job.get("job_type") or "").strip() or None

    return NormalizedOpportunity(
        external_id=f"remotive:{job_id}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=company,
        department=cat,
        description_text=job.get("description") if isinstance(job.get("description"), str) else None,
        location_text=req_loc[:295],
        work_mode=WorkMode.REMOTE,
        # Keep salary raw string transparently without fabricating parsed INR annual figures.
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        compensation_raw=salary_raw,
        published_at=published_at,
        content_hash=compute_content_hash(json.dumps(job, sort_keys=True, default=str)),
        metadata_json={
            "attribution": "Remotive (https://remotive.com)",
            "preserve_canonical_url": True,
            "source_category": "JOB_PORTAL",
            "is_direct_employer": False,
            "source_department": cat,
            "employment_type": emp_type,
            "tags": job.get("tags") if isinstance(job.get("tags"), list) else [],
            "application_url": source_url,
        },
    )


class RemotiveCollector(BaseCollector):
    """Collects public remote jobs from https://remotive.com/api/remote-jobs."""

    connector_key = "remotive_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        limit = min(max(int(source_config.get("limit", 100)), 1), 200)
        url = str(source_config.get("base_url") or f"https://remotive.com/api/remote-jobs?limit={limit}").strip()
        if "?" not in url:
            url = f"{url}?limit={limit}"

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
            check_robots_txt=bool(source_config.get("check_robots_txt", self.respect_robots_txt)),
            robots_policy_url=source_config.get("robots_policy_url"),
            delay_seconds=self.request_delay_seconds,
        )

        try:
            payload = json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise InvalidPayloadError(
                f"Remotive returned invalid JSON: {exc}", http_status=resp.status_code
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise InvalidPayloadError(
                "Remotive response did not contain a 'jobs' list.", http_status=resp.status_code
            )

        body_hash = compute_content_hash(resp.content)
        artifact = RawArtifact(
            source_url=resp.url,
            source_page_url=url,
            document_title="Remotive Public Remote Jobs Feed",
            content_type=resp.content_type,
            content_hash=body_hash,
            body=resp.content,
            http_status=resp.status_code,
            http_etag=resp.etag,
            http_last_modified=resp.last_modified,
            extraction_status=DocumentExtractionStatus.NOT_APPLICABLE,
            headers=resp.headers,
        )

        warnings = list(resp.warnings)
        opportunities: list[NormalizedOpportunity] = []
        for idx, item in enumerate(payload["jobs"]):
            if not isinstance(item, dict) or not item.get("id") or not item.get("url"):
                warnings.append(f"Skipped malformed Remotive item at index {idx}")
                continue
            opportunities.append(parse_remotive_job(item))

        return CollectionResult(
            artifacts=[artifact],
            opportunities=opportunities,
            http_status=resp.status_code,
            primary_content_hash=body_hash,
            warnings=warnings,
            request_metadata={"robots_status": resp.robots_status, "url": resp.url},
        )

