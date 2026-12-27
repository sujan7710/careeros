"""Public SmartRecruiters postings API collector (company careers pipeline).

Endpoint (official public posting API, zero API key required):
  https://api.smartrecruiters.com/v1/companies/{company_id}/postings?limit=100&offset=0&country=in
"""

import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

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


def validate_company_id(company_id: str) -> str:
    cleaned = company_id.strip()
    if not cleaned or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", cleaned):
        raise ValueError(f"Invalid SmartRecruiters company_id: {company_id!r}")
    return cleaned


def parse_smartrecruiters_posting(
    posting: dict[str, Any], *, organization: str, company_id: str
) -> NormalizedOpportunity:
    """Map one SmartRecruiters posting API object to NormalizedOpportunity."""
    if not isinstance(posting, dict) or not posting.get("id"):
        raise InvalidPayloadError("SmartRecruiters posting is missing required field 'id'.")

    posting_id = str(posting["id"])
    source_url = f"https://jobs.smartrecruiters.com/{company_id}/{posting_id}"

    loc = posting.get("location") if isinstance(posting.get("location"), dict) else {}
    full_loc = str(loc.get("fullLocation") or "").strip()
    if not full_loc:
        parts = [str(loc.get(k) or "").strip() for k in ("city", "region", "country")]
        full_loc = ", ".join(p for p in parts if p)
    country_code = str(loc.get("country") or "").strip().lower()
    country_name = "India" if country_code == "in" else (country_code.upper() or None)

    if loc.get("remote") is True:
        work_mode = WorkMode.REMOTE
    elif loc.get("hybrid") is True:
        work_mode = WorkMode.HYBRID
    elif loc.get("remote") is False and loc.get("hybrid") is False:
        work_mode = WorkMode.ONSITE
    else:
        work_mode = WorkMode.UNKNOWN

    released = posting.get("releasedDate")
    published_at = None
    if isinstance(released, str):
        try:
            published_at = datetime.fromisoformat(released.replace("Z", "+00:00")).astimezone(
                timezone.utc
            )
        except ValueError:
            published_at = None

    dept_obj = posting.get("department") if isinstance(posting.get("department"), dict) else {}
    func_obj = posting.get("function") if isinstance(posting.get("function"), dict) else {}
    emp_obj = posting.get("typeOfEmployment") if isinstance(posting.get("typeOfEmployment"), dict) else {}
    exp_obj = posting.get("experienceLevel") if isinstance(posting.get("experienceLevel"), dict) else {}
    industry_obj = posting.get("industry") if isinstance(posting.get("industry"), dict) else {}

    dept_label = str(dept_obj.get("label") or func_obj.get("label") or "").strip() or None
    emp_label = str(emp_obj.get("label") or "").strip() or None
    exp_label = str(exp_obj.get("label") or "").strip() or None
    company_obj = posting.get("company") if isinstance(posting.get("company"), dict) else {}
    org_name = str(company_obj.get("name") or organization).strip() or organization
    title = str(posting.get("name") or "").strip() or "Untitled Role"

    return NormalizedOpportunity(
        external_id=f"smartrecruiters:{company_id}:{posting_id}",
        source_url=source_url,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=org_name,
        department=dept_label,
        location_text=full_loc[:295] or None,
        country=country_name,
        work_mode=work_mode,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        published_at=published_at,
        content_hash=compute_content_hash(json.dumps(posting, sort_keys=True, default=str)),
        metadata_json={
            "company_id": company_id,
            "source_department": dept_label,
            "employment_type": emp_label,
            "experience_level_raw": exp_label,
            "industry": str(industry_obj.get("label") or "").strip() or None,
            "ref_number": posting.get("refNumber"),
            "application_url": source_url,
            "source_category": "COMPANY_CAREERS",
            "is_direct_employer": True,
        },
    )


class SmartRecruitersCollector(BaseCollector):
    """Collects public company job postings from api.smartrecruiters.com."""

    connector_key = "smartrecruiters_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        company_id = validate_company_id(
            str(source_config.get("company_id") or source_config.get("board_token") or "")
        )
        organization = str(source_config.get("organization") or company_id).strip()
        country = str(source_config.get("country") or "").strip().lower()
        limit = min(max(int(source_config.get("page_limit", 100)), 1), 100)
        max_pages = min(max(int(source_config.get("max_pages", 2)), 1), 10)

        client: SafeHttpClient = self.http_client or SafeHttpClient(
            user_agent=self.user_agent,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
            backoff_base_seconds=self.backoff_base_seconds,
            request_delay_seconds=self.request_delay_seconds,
            respect_robots_txt=self.respect_robots_txt,
        )

        artifacts: list[RawArtifact] = []
        opportunities: list[NormalizedOpportunity] = []
        warnings: list[str] = []
        primary_hash: str | None = None
        last_status = 200
        total_found = 0

        for page_idx in range(max_pages):
            params: dict[str, str | int] = {"limit": limit, "offset": page_idx * limit}
            if country:
                params["country"] = country
            url = f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings?{urlencode(params)}"
            resp = await client.get(
                url,
                accept="application/json",
                check_robots_txt=bool(source_config.get("check_robots_txt", self.respect_robots_txt)),
                robots_policy_url=source_config.get("robots_policy_url"),
                delay_seconds=self.request_delay_seconds,
            )
            last_status = resp.status_code
            warnings.extend(resp.warnings)

            try:
                payload = json.loads(resp.text)
            except json.JSONDecodeError as exc:
                raise InvalidPayloadError(
                    f"SmartRecruiters returned invalid JSON for '{company_id}': {exc}",
                    http_status=resp.status_code,
                ) from exc

            if not isinstance(payload, dict) or not isinstance(payload.get("content"), list):
                raise InvalidPayloadError(
                    f"SmartRecruiters response for '{company_id}' did not contain a 'content' list.",
                    http_status=resp.status_code,
                )

            body_hash = compute_content_hash(resp.content)
            if primary_hash is None:
                primary_hash = body_hash
            artifacts.append(
                RawArtifact(
                    source_url=resp.url,
                    source_page_url=url,
                    document_title=f"SmartRecruiters Board: {organization} ({company_id}) p{page_idx + 1}",
                    content_type=resp.content_type,
                    content_hash=body_hash,
                    body=resp.content,
                    http_status=resp.status_code,
                    http_etag=resp.etag,
                    http_last_modified=resp.last_modified,
                    extraction_status=DocumentExtractionStatus.NOT_APPLICABLE,
                    headers=resp.headers,
                )
            )

            items = payload["content"]
            total_found = int(payload.get("totalFound") or len(items))
            for idx, posting in enumerate(items):
                if not isinstance(posting, dict) or not posting.get("id"):
                    warnings.append(f"Skipped malformed SmartRecruiters posting at offset {page_idx * limit + idx}")
                    continue
                opportunities.append(
                    parse_smartrecruiters_posting(posting, organization=organization, company_id=company_id)
                )

            if len(items) < limit or (page_idx + 1) * limit >= total_found:
                break

        return CollectionResult(
            artifacts=artifacts,
            opportunities=opportunities,
            http_status=last_status,
            primary_content_hash=primary_hash,
            warnings=warnings,
            request_metadata={
                "total_found_remote": total_found,
                "fetched_count": len(opportunities),
                "pages_fetched": len(artifacts),
                "country_filter": country or None,
                "is_complete_snapshot": len(opportunities) >= total_found,
            },
        )

