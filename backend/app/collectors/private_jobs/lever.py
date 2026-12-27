"""Public Lever postings API collector (private-sector pipeline)."""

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


def _map_lever_workplace_type(raw_value: Any) -> WorkMode:
    if not isinstance(raw_value, str):
        return WorkMode.UNKNOWN
    lowered = raw_value.strip().lower()
    if lowered == "remote":
        return WorkMode.REMOTE
    if lowered == "hybrid":
        return WorkMode.HYBRID
    if lowered in ("onsite", "on-site"):
        return WorkMode.ONSITE
    return WorkMode.UNKNOWN


def parse_lever_posting(
    posting: dict[str, Any], *, organization: str, company_slug: str
) -> NormalizedOpportunity:
    """Map a single Lever public postings API item to NormalizedOpportunity."""
    if not isinstance(posting, dict) or not posting.get("id"):
        raise InvalidPayloadError("Lever posting item is missing required field 'id'.")

    posting_id = str(posting["id"])
    hosted_url = str(posting.get("hostedUrl") or "").strip()
    apply_url = str(posting.get("applyUrl") or "").strip()
    source_url = hosted_url or apply_url
    if not source_url:
        raise InvalidPayloadError(f"Lever posting {posting_id} is missing 'hostedUrl'/'applyUrl'.")

    categories = posting.get("categories")
    if not isinstance(categories, dict):
        categories = {}

    created_ms = posting.get("createdAt")
    published_at = None
    if isinstance(created_ms, (int, float)) and created_ms > 0:
        published_at = datetime.fromtimestamp(created_ms / 1000.0, tz=timezone.utc)

    workplace_raw = posting.get("workplaceType")
    work_mode = _map_lever_workplace_type(workplace_raw)
    department = categories.get("team") or categories.get("department")
    location = categories.get("location")
    commitment = categories.get("commitment")
    title = str(posting.get("text") or "").strip() or "Untitled Role"

    return NormalizedOpportunity(
        external_id=f"lever:{company_slug}:{posting_id}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=organization,
        department=department.strip() if isinstance(department, str) and department.strip() else None,
        description_text=(
            posting.get("descriptionPlain")
            if isinstance(posting.get("descriptionPlain"), str)
            else None
        ),
        location_text=location.strip() if isinstance(location, str) and location.strip() else None,
        country=None,
        work_mode=work_mode,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        published_at=published_at,
        content_hash=compute_content_hash(json.dumps(posting, sort_keys=True, default=str)),
        metadata_json={
            "company_slug": company_slug,
            "workplace_type": workplace_raw if isinstance(workplace_raw, str) else None,
            "employment_type": commitment if isinstance(commitment, str) else None,
            "all_locations": categories.get("allLocations")
            if isinstance(categories.get("allLocations"), list)
            else [],
            "application_url": apply_url or source_url,
        },
    )


def validate_site_name(site_name: str) -> str:
    cleaned = site_name.strip()
    if not cleaned or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", cleaned):
        raise ValueError(f"Invalid Lever site_name/company_slug: {site_name!r}")
    return cleaned


class LeverCollector(BaseCollector):
    """Collects public job postings from api.lever.co/v0/postings/{company}."""

    connector_key = "lever_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        company_slug = validate_site_name(
            str(source_config.get("company_slug") or source_config.get("site_name") or "")
        )
        organization = str(source_config.get("organization") or company_slug).strip()

        url = f"https://api.lever.co/v0/postings/{company_slug}?mode=json"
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
                f"Lever returned invalid JSON for site '{company_slug}': {exc}",
                http_status=resp.status_code,
            ) from exc

        if not isinstance(payload, list):
            raise InvalidPayloadError(
                f"Lever response for site '{company_slug}' must be a JSON list.",
                http_status=resp.status_code,
            )

        body_hash = compute_content_hash(resp.content)
        artifact = RawArtifact(
            source_url=resp.url,
            source_page_url=url,
            document_title=f"Lever Site: {organization} ({company_slug})",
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
        for idx, item in enumerate(payload):
            if not isinstance(item, dict) or not item.get("id") or not (
                item.get("hostedUrl") or item.get("applyUrl")
            ):
                warnings.append(f"Skipped malformed Lever posting entry at index {idx}")
                continue
            opportunities.append(
                parse_lever_posting(item, organization=organization, company_slug=company_slug)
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
