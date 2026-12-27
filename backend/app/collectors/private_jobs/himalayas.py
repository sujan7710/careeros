"""Free public Himalayas remote jobs API collector (JOB_PORTAL pipeline).

Official public endpoint (zero API key required):
  https://himalayas.app/jobs/api?limit=50&offset=0

Attribution & compliance:
- Preserves Himalayas canonical `applicationLink` / `guid` URL (with `?utm_source=api`).
- Uses explicit `expiryDate` for reliable expiry detection.
- Never invents compensation when `minSalary`/`maxSalary` are missing.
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


def _epoch_or_iso(raw: Any) -> datetime | None:
    if isinstance(raw, (int, float)) and raw > 0:
        try:
            return datetime.fromtimestamp(float(raw), tz=timezone.utc)
        except (OSError, ValueError, OverflowError):
            return None
    if isinstance(raw, str) and raw.strip():
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def parse_himalayas_job(job: dict[str, Any]) -> NormalizedOpportunity:
    if not isinstance(job, dict):
        raise InvalidPayloadError("Himalayas job entry must be a dict.")
    guid = str(job.get("guid") or "").strip()
    app_link = str(job.get("applicationLink") or guid).strip()
    if not app_link:
        raise InvalidPayloadError("Himalayas job is missing 'guid' and 'applicationLink'.")

    ext_slug = (guid or app_link).rstrip("/").split("/")[-1][:180]
    title = str(job.get("title") or "").strip() or "Untitled Role"
    company = str(job.get("companyName") or "").strip() or "Unknown Employer"

    loc_restrictions = job.get("locationRestrictions")
    if isinstance(loc_restrictions, list) and loc_restrictions:
        loc_text = ", ".join(str(x).strip() for x in loc_restrictions[:6] if x)
    else:
        loc_text = "Remote (Worldwide)"

    seniority_raw = job.get("seniority")
    exp_raw = (
        ", ".join(str(x).strip() for x in seniority_raw if x)
        if isinstance(seniority_raw, list)
        else (str(seniority_raw).strip() if isinstance(seniority_raw, str) else None)
    )
    emp_type = str(job.get("employmentType") or "").strip() or None
    cats = job.get("categories")
    dept = (
        str(cats[0]).strip()
        if isinstance(cats, list) and cats and isinstance(cats[0], str)
        else None
    )

    min_sal = job.get("minSalary")
    max_sal = job.get("maxSalary")
    currency = str(job.get("currency") or "").strip().upper() or None
    pay_status = PayStatus.PAY_NOT_DISCLOSED
    comp_min: Decimal | None = None
    comp_max: Decimal | None = None
    # Only record plausible annual salary figures; avoid hourly micro-rates misleading as annual CTC.
    try:
        lo_f = float(min_sal) if min_sal is not None else None
        hi_f = float(max_sal) if max_sal is not None else None
        if (lo_f is not None and lo_f >= 1000) or (hi_f is not None and hi_f >= 1000):
            comp_min = Decimal(str(min_sal)) if lo_f is not None and lo_f >= 1000 else None
            comp_max = Decimal(str(max_sal)) if hi_f is not None and hi_f >= 1000 else None
            pay_status = PayStatus.DISCLOSED
    except (TypeError, ValueError):
        pay_status = PayStatus.PAY_NOT_DISCLOSED

    return NormalizedOpportunity(
        external_id=f"himalayas:{ext_slug}",
        source_url=app_link,
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title=title,
        organization=company,
        department=dept,
        description_text=job.get("description") if isinstance(job.get("description"), str) else None,
        location_text=loc_text[:295],
        work_mode=WorkMode.REMOTE,
        pay_status=pay_status,
        pay_currency=currency if pay_status == PayStatus.DISCLOSED else None,
        compensation_min_annual=comp_min,
        compensation_max_annual=comp_max,
        published_at=_epoch_or_iso(job.get("pubDate")),
        application_deadline_at=_epoch_or_iso(job.get("expiryDate")),
        content_hash=compute_content_hash(json.dumps(job, sort_keys=True, default=str)),
        metadata_json={
            "attribution": "Himalayas (https://himalayas.app)",
            "preserve_canonical_url": True,
            "source_category": "JOB_PORTAL",
            "is_direct_employer": False,
            "source_department": dept,
            "employment_type": emp_type,
            "experience_level_raw": exp_raw,
            "application_url": app_link,
            "location_restrictions": loc_restrictions if isinstance(loc_restrictions, list) else [],
        },
    )


class HimalayasCollector(BaseCollector):
    """Collects public remote jobs from https://himalayas.app/jobs/api."""

    connector_key = "himalayas_public_api"

    async def collect(self, source_config: dict[str, Any]) -> CollectionResult:
        # Himalayas public API caps each response at 20 items; paginate using returned len(jobs)
        limit = min(max(int(source_config.get("page_limit", 20)), 1), 50)
        max_pages = min(max(int(source_config.get("max_pages", 5)), 1), 10)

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
        total_remote = 0
        offset = 0

        for page_idx in range(max_pages):
            url = f"https://himalayas.app/jobs/api?limit={limit}&offset={offset}"
            resp = await client.get(
                url,
                accept="application/json",
                check_robots_txt=bool(source_config.get("check_robots_txt", False)),
                delay_seconds=self.request_delay_seconds,
            )
            last_status = resp.status_code
            warnings.extend(resp.warnings)

            try:
                payload = json.loads(resp.text)
            except json.JSONDecodeError as exc:
                raise InvalidPayloadError(
                    f"Himalayas returned invalid JSON: {exc}",
                    http_status=resp.status_code,
                ) from exc

            jobs = payload.get("jobs") if isinstance(payload, dict) else None
            if not isinstance(jobs, list):
                raise InvalidPayloadError(
                    "Himalayas API response did not contain a 'jobs' list.",
                    http_status=resp.status_code,
                )
            total_remote = int(payload.get("totalCount") or len(jobs))
            if not jobs:
                break
            body_hash = compute_content_hash(resp.content)
            if primary_hash is None:
                primary_hash = body_hash
            artifacts.append(
                RawArtifact(
                    source_url=resp.url,
                    source_page_url=url,
                    document_title=f"Himalayas Remote Jobs API p{page_idx + 1}",
                    content_type=resp.content_type,
                    content_hash=body_hash,
                    body=resp.content,
                    http_status=resp.status_code,
                    extraction_status=DocumentExtractionStatus.NOT_APPLICABLE,
                    headers=resp.headers,
                )
            )
            for idx, job in enumerate(jobs):
                try:
                    opportunities.append(parse_himalayas_job(job))
                except InvalidPayloadError as exc:
                    warnings.append(f"Skipped Himalayas job at offset {offset + idx}: {exc.message}")
            offset += len(jobs)
            if total_remote and offset >= total_remote:
                break

        return CollectionResult(
            artifacts=artifacts,
            opportunities=opportunities,
            http_status=last_status,
            primary_content_hash=primary_hash,
            warnings=warnings,
            request_metadata={
                "total_found_remote": total_remote,
                "fetched_count": len(opportunities),
                "pages_fetched": len(artifacts),
                # Partial rolling window — never expire unseen jobs automatically
                "is_complete_snapshot": False,
            },
        )

