"""Public Greenhouse job-board API collector (private-sector pipeline)."""

import json
import re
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


def _infer_work_mode_from_explicit_field(raw_value: Any) -> WorkMode:
    """Map only explicit workplace type values; never guess from job title or prose."""
    if not isinstance(raw_value, str):
        return WorkMode.UNKNOWN
    lowered = raw_value.strip().lower()
    if lowered in ("remote", "fully remote"):
        return WorkMode.REMOTE
    if lowered in ("hybrid",):
        return WorkMode.HYBRID
    if lowered in ("on-site", "onsite", "in-person", "office"):
        return WorkMode.ONSITE
    return WorkMode.UNKNOWN


def _extract_employment_type(job: dict[str, Any]) -> str | None:
    metadata = job.get("metadata")
    if isinstance(metadata, list):
        for entry in metadata:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip().lower()
            if name in ("employment type", "job type", "commitment"):
                value = entry.get("value")
                if isinstance(value, str) and value.strip():
                    return value.strip()
    return None


def _extract_workplace_type(job: dict[str, Any]) -> tuple[str | None, WorkMode]:
    metadata = job.get("metadata")
    if isinstance(metadata, list):
        for entry in metadata:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip().lower()
            if name in ("workplace type", "work mode", "location type"):
                raw_val = entry.get("value")
                if isinstance(raw_val, str) and raw_val.strip():
                    return raw_val.strip(), _infer_work_mode_from_explicit_field(raw_val)
    return None, WorkMode.UNKNOWN


def parse_greenhouse_job(
    job: dict[str, Any], *, organization: str, board_token: str
) -> NormalizedOpportunity:
    """Map a single Greenhouse public API job payload to NormalizedOpportunity."""
    if not isinstance(job, dict) or not job.get("id"):
        raise InvalidPayloadError("Greenhouse job item is missing required field 'id'.")

    job_id = str(job["id"])
    source_url = str(job.get("absolute_url") or "").strip()
    if not source_url:
        raise InvalidPayloadError(f"Greenhouse job {job_id} is missing 'absolute_url'.")

    location_obj = job.get("location")
    location_name = (
        location_obj.get("name").strip()
        if isinstance(location_obj, dict) and isinstance(location_obj.get("name"), str)
        else None
    )

    updated_raw = job.get("updated_at") or job.get("first_published")
    published_at = None
    if isinstance(updated_raw, str):
        try:
            published_at = datetime.fromisoformat(updated_raw.replace("Z", "+00:00")).astimezone(
                timezone.utc
            )
        except ValueError:
            published_at = None

    raw_departments = job.get("departments")
    departments = [
        d["name"].strip()
        for d in (raw_departments if isinstance(raw_departments, list) else [])
        if isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"].strip()
    ]

    workplace_raw, work_mode = _extract_workplace_type(job)
    employment_type = _extract_employment_type(job)
    title = str(job.get("title") or "").strip() or "Untitled Role"

    return NormalizedOpportunity(
        external_id=f"greenhouse:{board_token}:{job_id}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=organization,
        department=departments[0] if departments else None,
        description_text=job.get("content") if isinstance(job.get("content"), str) else None,
        location_text=location_name or None,
        country=None,
        work_mode=work_mode,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        published_at=published_at,
        content_hash=compute_content_hash(json.dumps(job, sort_keys=True, default=str)),
        metadata_json={
            "board_token": board_token,
            "departments": departments,
            "workplace_type": workplace_raw,
            "employment_type": employment_type,
            "application_url": source_url,
        },
    )


def validate_board_token(token: str) -> str:
    cleaned = token.strip()
    if not cleaned or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", cleaned):
        raise ValueError(f"Invalid Greenhouse board_token: {token!r}")
    return cleaned


class GreenhouseCollector(BaseCollector):
    """Collects public job postings from boards-api.greenhouse.io."""

    connector_key = "greenhouse_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        board_token = validate_board_token(str(source_config.get("board_token") or ""))
        organization = str(source_config.get("organization") or board_token).strip()

        url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"
        client: SafeHttpClient = self.http_client or SafeHttpClient(
            user_agent=self.user_agent,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
            backoff_base_seconds=self.backoff_base_seconds,
            request_delay_seconds=self.request_delay_seconds,
            respect_robots_txt=self.respect_robots_txt,
        )

        # Greenhouse public board JSON API is explicitly intended for programmatic access;
        # still honor robots_policy_url if configured or global setting.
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
                f"Greenhouse returned invalid JSON for board '{board_token}': {exc}",
                http_status=resp.status_code,
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise InvalidPayloadError(
                f"Greenhouse response for board '{board_token}' did not contain a 'jobs' list.",
                http_status=resp.status_code,
            )

        body_hash = compute_content_hash(resp.content)
        artifact = RawArtifact(
            source_url=resp.url,
            source_page_url=url,
            document_title=f"Greenhouse Board: {organization} ({board_token})",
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
        for idx, job in enumerate(payload["jobs"]):
            if not isinstance(job, dict) or not job.get("id") or not job.get("absolute_url"):
                warnings.append(f"Skipped malformed Greenhouse job entry at index {idx}")
                continue
            opportunities.append(
                parse_greenhouse_job(job, organization=organization, board_token=board_token)
            )

        return CollectionResult(
            artifacts=[artifact],
            opportunities=opportunities,
            http_status=resp.status_code,
            primary_content_hash=body_hash,
            warnings=warnings,
            request_metadata={
                "robots_status": resp.robots_status,
                "retries_used": resp.retries_used,
                "url": resp.url,
            },
        )
