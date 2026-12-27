"""Free public Jobicy remote jobs API collector (JOB_PORTAL pipeline).

Terms & attribution:
- Official endpoint: https://jobicy.com/api/v2/remote-jobs?count=50&geo=india
- Free public tier requires NO API key (7-day rolling window, attribution required).
- Includes explicit `expiryDate` which provides reliable expiry evidence.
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


def _parse_iso_dt(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    cleaned = raw.strip()
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def parse_jobicy_job(job: dict[str, Any]) -> NormalizedOpportunity:
    """Map one Jobicy API job item to NormalizedOpportunity preserving attribution & expiry."""
    if not isinstance(job, dict) or not job.get("id"):
        raise InvalidPayloadError("Jobicy job item is missing required field 'id'.")

    job_id = str(job["id"])
    source_url = str(job.get("url") or "").strip()
    if not source_url:
        raise InvalidPayloadError(f"Jobicy job {job_id} is missing 'url'.")

    title = str(job.get("jobTitle") or "").strip() or "Untitled Role"
    company = str(job.get("companyName") or "").strip() or "Unknown Employer"
    geo = str(job.get("jobGeo") or "").strip() or "Remote"
    industries = job.get("jobIndustry")
    dept = (
        str(industries[0]).strip()
        if isinstance(industries, list) and industries and isinstance(industries[0], str)
        else None
    )
    job_types = job.get("jobType")
    emp_type = (
        ", ".join(str(x) for x in job_types if x)
        if isinstance(job_types, list)
        else (str(job_types) if isinstance(job_types, str) else None)
    )
    pub_dt = _parse_iso_dt(job.get("pubDate"))
    expiry_dt = _parse_iso_dt(job.get("expiryDate"))

    return NormalizedOpportunity(
        external_id=f"jobicy:{job_id}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=company,
        department=dept,
        description_text=(
            job.get("jobDescription")
            if isinstance(job.get("jobDescription"), str)
            else None
        ),
        location_text=geo[:295],
        work_mode=WorkMode.REMOTE,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        published_at=pub_dt,
        application_deadline_at=expiry_dt,
        content_hash=compute_content_hash(json.dumps(job, sort_keys=True, default=str)),
        metadata_json={
            "attribution": "Jobicy (https://jobicy.com)",
            "preserve_canonical_url": True,
            "source_category": "JOB_PORTAL",
            "is_direct_employer": False,
            "source_department": dept,
            "employment_type": emp_type,
            "experience_level_raw": str(job.get("jobLevel") or "").strip() or None,
            "application_url": source_url,
        },
    )


class JobicyCollector(BaseCollector):
    """Collects public remote jobs from https://jobicy.com/api/v2/remote-jobs."""

    connector_key = "jobicy_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        url = str(
            source_config.get("base_url")
            or "https://jobicy.com/api/v2/remote-jobs?count=50&geo=india"
        ).strip()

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
                f"Jobicy returned invalid JSON: {exc}", http_status=resp.status_code
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise InvalidPayloadError(
                "Jobicy response did not contain a 'jobs' list.", http_status=resp.status_code
            )

        body_hash = compute_content_hash(resp.content)
        artifact = RawArtifact(
            source_url=resp.url,
            source_page_url=url,
            document_title="Jobicy Public Remote Jobs Feed",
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
                warnings.append(f"Skipped malformed Jobicy item at index {idx}")
                continue
            opportunities.append(parse_jobicy_job(item))

        return CollectionResult(
            artifacts=[artifact],
            opportunities=opportunities,
            http_status=resp.status_code,
            primary_content_hash=body_hash,
            warnings=warnings,
            request_metadata={"robots_status": resp.robots_status, "url": resp.url},
        )

