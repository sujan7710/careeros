"""Public Ashby job-board API collector (private-sector pipeline).

Endpoint (documented public JSON posting API, zero API key required):
  https://api.ashbyhq.com/posting-api/job-board/{org_slug}?includeCompensation=true
"""

import json
import re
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


def validate_ashby_slug(slug: str) -> str:
    cleaned = slug.strip()
    if not cleaned or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", cleaned):
        raise ValueError(f"Invalid Ashby organization slug: {slug!r}")
    return cleaned


def _extract_ashby_compensation(job: dict[str, Any]) -> tuple[PayStatus, str | None, Decimal | None, Decimal | None, str | None]:
    comp = job.get("compensation")
    if not isinstance(comp, dict):
        return PayStatus.PAY_NOT_DISCLOSED, None, None, None, None
    summary = comp.get("compensationTierSummary")
    raw_summary = summary.strip() if isinstance(summary, str) and summary.strip() else None
    tiers = comp.get("summaryComponents")
    if not isinstance(tiers, list):
        return PayStatus.PAY_NOT_DISCLOSED, None, None, None, raw_summary

    for component in tiers:
        if not isinstance(component, dict):
            continue
        if str(component.get("compensationType") or "").lower() not in ("salary", ""):
            continue
        lo = component.get("minValue")
        hi = component.get("maxValue")
        currency = component.get("currencyCode")
        interval = str(component.get("interval") or "").lower()
        # Only expose annual figures cleanly without guessing monthly/hourly conversion.
        if interval in ("1 year", "yearly", "annual", "per year") and (lo is not None or hi is not None):
            try:
                lo_dec = Decimal(str(lo)) if lo is not None else None
                hi_dec = Decimal(str(hi)) if hi is not None else None
                return (
                    PayStatus.DISCLOSED,
                    str(currency).upper() if currency else None,
                    lo_dec,
                    hi_dec,
                    raw_summary,
                )
            except Exception:
                continue
    return PayStatus.PAY_NOT_DISCLOSED, None, None, None, raw_summary


def parse_ashby_job(
    job: dict[str, Any], *, organization: str, org_slug: str
) -> NormalizedOpportunity:
    """Map a single Ashby public posting API job to NormalizedOpportunity."""
    if not isinstance(job, dict) or not job.get("id"):
        raise InvalidPayloadError("Ashby job item is missing required field 'id'.")

    job_id = str(job["id"])
    source_url = str(job.get("jobUrl") or job.get("applyUrl") or "").strip()
    if not source_url:
        raise InvalidPayloadError(f"Ashby job {job_id} is missing 'jobUrl'/'applyUrl'.")

    location_raw = job.get("location")
    location_text = location_raw.strip() if isinstance(location_raw, str) and location_raw.strip() else None
    secondary = job.get("secondaryLocations")
    secondary_locs = [
        str(s.get("location")).strip()
        for s in (secondary if isinstance(secondary, list) else [])
        if isinstance(s, dict) and s.get("location")
    ]
    all_locations = ([location_text] if location_text else []) + secondary_locs

    workplace_raw = job.get("workplaceType")
    if isinstance(workplace_raw, str):
        wl = workplace_raw.strip().lower()
        if wl == "remote":
            work_mode = WorkMode.REMOTE
        elif wl == "hybrid":
            work_mode = WorkMode.HYBRID
        elif wl in ("onsite", "on-site"):
            work_mode = WorkMode.ONSITE
        else:
            work_mode = WorkMode.UNKNOWN
    elif job.get("isRemote") is True:
        work_mode = WorkMode.REMOTE
    else:
        work_mode = WorkMode.UNKNOWN

    published_raw = job.get("publishedAt")
    published_at = None
    if isinstance(published_raw, str):
        try:
            published_at = datetime.fromisoformat(published_raw.replace("Z", "+00:00")).astimezone(
                timezone.utc
            )
        except ValueError:
            published_at = None

    pay_status, pay_currency, comp_min, comp_max, comp_raw = _extract_ashby_compensation(job)
    dept_raw = job.get("department") or job.get("team")
    dept_str = dept_raw.strip() if isinstance(dept_raw, str) and dept_raw.strip() else None
    emp_raw = job.get("employmentType")
    emp_str = emp_raw.strip() if isinstance(emp_raw, str) and emp_raw.strip() else None
    title = str(job.get("title") or "").strip() or "Untitled Role"
    desc = job.get("descriptionPlain") or job.get("descriptionHtml")

    return NormalizedOpportunity(
        external_id=f"ashby:{org_slug}:{job_id}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=organization,
        department=dept_str,
        description_text=desc if isinstance(desc, str) else None,
        location_text=", ".join(all_locations)[:295] if all_locations else None,
        country=None,
        work_mode=work_mode,
        pay_status=pay_status,
        pay_currency=pay_currency,
        compensation_min_annual=comp_min,
        compensation_max_annual=comp_max,
        compensation_raw=comp_raw,
        published_at=published_at,
        content_hash=compute_content_hash(json.dumps(job, sort_keys=True, default=str)),
        metadata_json={
            "org_slug": org_slug,
            "source_department": dept_str,
            "workplace_type": workplace_raw if isinstance(workplace_raw, str) else None,
            "employment_type": emp_str,
            "all_locations": all_locations,
            "application_url": str(job.get("applyUrl") or source_url),
        },
    )


class AshbyCollector(BaseCollector):
    """Collects public job postings from api.ashbyhq.com/posting-api/job-board/{org}."""

    connector_key = "ashby_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        org_slug = validate_ashby_slug(
            str(source_config.get("org_slug") or source_config.get("board_token") or "")
        )
        organization = str(source_config.get("organization") or org_slug).strip()
        url = f"https://api.ashbyhq.com/posting-api/job-board/{org_slug}?includeCompensation=true"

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
                f"Ashby returned invalid JSON for org '{org_slug}': {exc}",
                http_status=resp.status_code,
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise InvalidPayloadError(
                f"Ashby response for org '{org_slug}' did not contain a 'jobs' list.",
                http_status=resp.status_code,
            )

        body_hash = compute_content_hash(resp.content)
        artifact = RawArtifact(
            source_url=resp.url,
            source_page_url=url,
            document_title=f"Ashby Board: {organization} ({org_slug})",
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
            if not isinstance(job, dict) or not job.get("id") or not (
                job.get("jobUrl") or job.get("applyUrl")
            ):
                warnings.append(f"Skipped malformed Ashby job entry at index {idx}")
                continue
            opportunities.append(
                parse_ashby_job(job, organization=organization, org_slug=org_slug)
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

