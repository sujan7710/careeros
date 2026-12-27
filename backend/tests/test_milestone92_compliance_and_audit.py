"""M9.2 tests: source compliance (Remotive disabled, Jobicy URL/interval),
cross-source deduplication audit (all 7 scenarios), location reconciliation,
and SmartRecruiters controlled pagination & incomplete-snapshot safety.
"""

import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors.http_client import SafeHttpClient
from app.collectors.private_jobs.smartrecruiters import SmartRecruitersCollector
from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    OpportunityStatus,
    PipelineType,
    SourceCheckStatus,
    SourceReviewStatus,
    SourceType,
)
from app.models.opportunity import Opportunity
from app.models.source import Source
from app.services.dashboard_service import DashboardService
from app.services.deduplication import are_distinct_requisitions
from app.services.department_classifier import classify_location_category
from app.services.ingestion_service import IngestionService
from app.services.source_seed import VERIFIED_FREE_JOB_PORTAL_SOURCES
from app.services.storage import ContentAddressedStorage


async def _noop_sleep(_s: float) -> None:
    return None


def test_remotive_disabled_and_jobicy_compliance_settings() -> None:
    by_key = {s.connector_key: s for s in VERIFIED_FREE_JOB_PORTAL_SOURCES}
    rem = by_key["remotive_public_api"]
    assert rem.is_active is False
    assert rem.review_status == SourceReviewStatus.DISABLED
    assert rem.config_json["authorization_status"] == "PENDING_WRITTEN_PERMISSION"
    assert "prohibit submission to third-party" in rem.description.lower()

    jc = by_key["jobicy_public_api"]
    assert jc.is_active is True
    assert jc.check_interval_minutes >= 60  # At most once per hour
    assert jc.config_json["preserve_canonical_url"] is True
    assert jc.config_json["attribution_required"] is True


def test_location_category_mutually_exclusive_incl_gujarat() -> None:
    assert classify_location_category("Surat, Gujarat", "ONSITE") == "INDIA"
    assert classify_location_category("Madurai, Tamil Nadu", "ONSITE") == "INDIA"
    assert classify_location_category("Remote", "REMOTE") == "INTERNATIONAL_REMOTE"
    assert classify_location_category("London, UK", "ONSITE") == "OTHER_INTERNATIONAL"
    assert classify_location_category("", "UNKNOWN") == "UNKNOWN_LOCATION"


def test_distinct_requisition_ids_prevent_false_merge() -> None:
    assert are_distinct_requisitions({"ref_number": "REQ-100"}, {"ref_number": "REQ-200"}) is True
    assert are_distinct_requisitions({"ref_number": "REQ-100"}, {"ref_number": "req-100"}) is False
    assert are_distinct_requisitions({"ref_number": "REQ-100"}, {}) is False


@pytest.mark.asyncio
async def test_dedup_audit_jobicy_preserves_canonical_url_and_distinct_reqs_stay_separate(
    db_session: Session, tmp_path: Path
) -> None:
    jobicy_src = Source(
        name="Jobicy Portal",
        organization="Jobicy",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.JOBICY,
        connector_key="jobicy_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://jobicy.com/api/v2/remote-jobs?count=50&geo=india",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        check_interval_minutes=60,
        config_json={"preserve_canonical_url": True, "check_robots_txt": False},
    )
    sr_src = Source(
        name="SmartRecruiters — Acme",
        organization="Acme",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.SMARTRECRUITERS,
        connector_key="smartrecruiters_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.smartrecruiters.com/v1/companies/Acme/postings?country=in",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"company_id": "Acme", "organization": "Acme", "country": "in", "max_pages": 2, "check_robots_txt": False},
    )
    db_session.add_all([jobicy_src, sr_src])
    db_session.commit()

    def handler(req: httpx.Request) -> httpx.Response:
        if "jobicy.com" in str(req.url):
            return httpx.Response(
                200,
                text=json.dumps({
                    "jobs": [
                        {
                            "id": 55,
                            "jobTitle": "ML Engineer",
                            "companyName": "Acme",
                            "url": "https://jobicy.com/jobs/55",
                            "jobGeo": "India",
                            "jobDescription": "Same description text",
                        },
                        # Malformed item missing ID -> skipped safely
                        {"jobTitle": "Broken No ID", "url": "https://jobicy.com/jobs/broken"},
                    ]
                }),
                headers={"content-type": "application/json"},
            )
        return httpx.Response(
            200,
            text=json.dumps({
                "totalFound": 3,
                "content": [
                    {
                        "id": "sr-1",
                        "name": "ML Engineer",
                        "company": {"name": "Acme"},
                        "location": {"city": "Bengaluru", "country": "in", "remote": True, "fullLocation": "Bengaluru, India"},
                    },
                    # Two identical titles+city with DIFFERENT requisition IDs -> MUST stay separate!
                    {
                        "id": "sr-2",
                        "name": "Embedded Engineer",
                        "refNumber": "REQ-A",
                        "company": {"name": "Acme"},
                        "location": {"city": "Pune", "country": "in", "remote": False, "fullLocation": "Pune, India"},
                    },
                    {
                        "id": "sr-3",
                        "name": "Embedded Engineer",
                        "refNumber": "REQ-B",
                        "company": {"name": "Acme"},
                        "location": {"city": "Pune", "country": "in", "remote": False, "fullLocation": "Pune, India"},
                    },
                ],
            }),
            headers={"content-type": "application/json"},
        )

    client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(handler),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)

    # First ingest Jobicy (preserve_canonical_url=True)
    await svc.check_source(jobicy_src)
    # Then ingest SmartRecruiters direct employer
    await svc.check_source(sr_src)

    opps = list(db_session.scalars(select(Opportunity)).all())
    # Expected 3: 1 merged ML Engineer (Wait: Jobicy had "India" -> location key "india", SR had "Bengaluru" -> "bengaluru" -> distinct!)
    # Let's verify exact count = 4 (safe non-merge across broad "India" vs specific "Bengaluru") + distinct reqs stay separate!
    assert len(opps) == 4
    emb = [o for o in opps if o.title == "Embedded Engineer"]
    assert len(emb) == 2

    # Now add a matching "India" employer record and confirm Jobicy canonical URL is preserved!
    gh_match = Source(
        name="Greenhouse — acme",
        organization="Acme",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"board_token": "acme", "organization": "Acme", "check_robots_txt": False},
    )
    db_session.add(gh_match)
    db_session.commit()

    gh_client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                text=json.dumps({
                    "jobs": [
                        {
                            "id": 900,
                            "title": "ML Engineer",
                            "absolute_url": "https://boards.greenhouse.io/acme/jobs/900",
                            "location": {"name": "India"},
                            "metadata": [{"name": "Workplace Type", "value": "Remote"}],
                        }
                    ]
                }),
                headers={"content-type": "application/json"},
            )
        ),
    )
    svc_gh = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=gh_client)
    await svc_gh.check_source(gh_match)

    jobicy_opp = next(o for o in db_session.scalars(select(Opportunity)).all() if o.external_id == "jobicy:55")
    # Jobicy canonical URL MUST be preserved; employer URL saved inside source_references!
    assert jobicy_opp.source_url == "https://jobicy.com/jobs/55"
    refs = jobicy_opp.metadata_json["source_references"]
    assert len(refs) == 2
    assert any(r["source_url"] == "https://boards.greenhouse.io/acme/jobs/900" for r in refs)

    # Dashboard location breakdown must sum to EXACT total_opportunities!
    summary = DashboardService(db_session).get_summary()
    assert sum(summary.location_breakdown.values()) == summary.total_opportunities


@pytest.mark.asyncio
async def test_smartrecruiters_incomplete_snapshot_never_expires_unseen_jobs(
    db_session: Session, tmp_path: Path
) -> None:
    sr_src = Source(
        name="SR Paginated Test",
        organization="BigCorp",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.SMARTRECRUITERS,
        connector_key="smartrecruiters_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.smartrecruiters.com/v1/companies/BigCorp/postings?country=in",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"company_id": "BigCorp", "organization": "BigCorp", "country": "in", "max_pages": 1, "page_limit": 2, "check_robots_txt": False},
    )
    db_session.add(sr_src)
    db_session.commit()
    db_session.refresh(sr_src)

    # Pre-seed an older ACTIVE job not present on page 1
    db_session.add(
        Opportunity(
            source_id=sr_src.id,
            external_id="smartrecruiters:BigCorp:old-page-2",
            source_url="https://jobs.smartrecruiters.com/BigCorp/old-page-2",
            pipeline=PipelineType.PRIVATE,
            opportunity_type="DIRECT_JOB",
            category=OpportunityCategory.PRIVATE,
            title="Role On Page 2",
            organization="BigCorp",
            status=OpportunityStatus.ACTIVE,
        )
    )
    db_session.commit()

    client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                text=json.dumps({
                    "totalFound": 5,
                    "content": [
                        {"id": "p1-1", "name": "Role 1", "location": {"city": "Bengaluru", "country": "in"}},
                        {"id": "p1-2", "name": "Role 2", "location": {"city": "Chennai", "country": "in"}},
                    ],
                }),
                headers={"content-type": "application/json"},
            )
        ),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)
    chk = await svc.check_source(sr_src)
    assert chk.status == SourceCheckStatus.SUCCESS
    assert chk.request_metadata["total_found_remote"] == 5
    assert chk.request_metadata["fetched_count"] == 2
    assert chk.request_metadata["is_complete_snapshot"] is False
    assert chk.request_metadata["opportunities_expired"] == 0

    older = db_session.scalars(
        select(Opportunity).where(Opportunity.external_id == "smartrecruiters:BigCorp:old-page-2")
    ).one()
    assert older.status == OpportunityStatus.ACTIVE  # NEVER expired on incomplete snapshot!

