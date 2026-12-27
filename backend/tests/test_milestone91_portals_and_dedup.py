"""M9.1 tests: SmartRecruiters, Remotive, Jobicy connectors, cross-source deduplication,
source-reference merging, direct-employer URL preference, and core-engineering taxonomy.
"""

import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors.http_client import SafeHttpClient
from app.collectors.private_jobs.jobicy import parse_jobicy_job
from app.collectors.private_jobs.remotive import parse_remotive_job
from app.collectors.private_jobs.smartrecruiters import parse_smartrecruiters_posting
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
from app.services.deduplication import compute_dedup_fingerprint
from app.services.department_classifier import classify_opportunity
from app.services.ingestion_service import IngestionService
from app.services.storage import ContentAddressedStorage


async def _noop_sleep(_s: float) -> None:
    return None


def test_core_engineering_taxonomy_specializations() -> None:
    vlsi = classify_opportunity(title="Physical Design Verification Engineer VLSI")
    assert vlsi.primary_department == "Semiconductor / VLSI"
    assert "VLSI" in vlsi.specialization

    auto = classify_opportunity(title="Powertrain Calibration Automotive Engineer")
    assert auto.primary_department == "Automotive Engineering"
    assert "Automotive" in auto.specialization

    mfg = classify_opportunity(title="Plant Manufacturing Engineer")
    assert mfg.primary_department == "Manufacturing / Production"
    assert "Manufacturing" in mfg.specialization

    elec = classify_opportunity(title="PLC SCADA Controls Engineer")
    assert elec.primary_department == "Electrical Engineering"

    civil = classify_opportunity(title="Structural Engineer")
    assert civil.primary_department == "Civil Engineering"

    # Must NOT misclassify software solutions architecture as Civil Engineering
    sw_arch = classify_opportunity(title="Principal Solutions Architecture Lead")
    assert sw_arch.primary_department != "Civil Engineering"


def test_dedup_fingerprint_conservatism() -> None:
    fp_a = compute_dedup_fingerprint(
        organization="Acme Technologies Pvt Ltd",
        title="Senior Backend Engineer (Remote)",
        location_text="Bangalore, India",
    )
    fp_b = compute_dedup_fingerprint(
        organization="Acme",
        title="Senior Backend Engineer",
        location_text="Bengaluru",
    )
    assert fp_a is not None and fp_a == fp_b

    # Different city -> MUST NOT merge
    fp_chennai = compute_dedup_fingerprint(
        organization="Acme",
        title="Senior Backend Engineer",
        location_text="Chennai, India",
    )
    assert fp_a != fp_chennai

    # Different seniority -> MUST NOT merge
    fp_junior = compute_dedup_fingerprint(
        organization="Acme",
        title="Junior Backend Engineer",
        location_text="Bengaluru, India",
    )
    assert fp_a != fp_junior


def test_new_connector_parsers() -> None:
    sr = parse_smartrecruiters_posting(
        {
            "id": "sr-1",
            "name": "ADAS Automotive Engineer",
            "company": {"name": "Bosch Group"},
            "location": {"city": "bengaluru", "country": "in", "remote": False, "hybrid": True, "fullLocation": "Bengaluru, India"},
            "releasedDate": "2026-12-20T05:00:00Z",
            "typeOfEmployment": {"label": "Full-time"},
        },
        organization="Bosch Group",
        company_id="BoschGroup",
    )
    assert sr.external_id == "smartrecruiters:BoschGroup:sr-1"
    assert sr.source_url == "https://jobs.smartrecruiters.com/BoschGroup/sr-1"
    assert sr.work_mode.value == "HYBRID"
    assert sr.country == "India"

    rem = parse_remotive_job(
        {
            "id": 99,
            "title": "Python Developer",
            "company_name": "Acme Inc",
            "url": "https://remotive.com/remote-jobs/99",
            "candidate_required_location": "Worldwide",
            "publication_date": "2026-12-22T00:00:00",
        }
    )
    assert rem.external_id == "remotive:99"
    assert rem.metadata_json["attribution"] == "Remotive (https://remotive.com)"
    assert rem.work_mode.value == "REMOTE"

    jc = parse_jobicy_job(
        {
            "id": 77,
            "jobTitle": "ML Engineer",
            "companyName": "DataCo",
            "url": "https://jobicy.com/jobs/77",
            "jobGeo": "India",
            "pubDate": "2026-12-20T00:00:00Z",
            "expiryDate": "2025-01-01T00:00:00Z",
        }
    )
    assert jc.external_id == "jobicy:77"
    assert jc.application_deadline_at is not None


@pytest.mark.asyncio
async def test_cross_source_dedup_merges_and_prefers_direct_employer_url(
    db_session: Session, tmp_path: Path
) -> None:
    portal_src = Source(
        name="Remotive Portal",
        organization="Remotive",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.REMOTIVE,
        connector_key="remotive_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://remotive.com/api/remote-jobs",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"check_robots_txt": False},
    )
    employer_src = Source(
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
    db_session.add_all([portal_src, employer_src])
    db_session.commit()

    def handler(req: httpx.Request) -> httpx.Response:
        if "remotive.com" in str(req.url):
            return httpx.Response(
                200,
                text=json.dumps({
                    "jobs": [
                        {
                            "id": 1001,
                            "title": "Senior Backend Engineer",
                            "company_name": "Acme Inc.",
                            "url": "https://remotive.com/remote-jobs/1001",
                            "candidate_required_location": "Remote",
                        }
                    ]
                }),
                headers={"content-type": "application/json"},
            )
        return httpx.Response(
            200,
            text=json.dumps({
                "jobs": [
                    {
                        "id": 5001,
                        "title": "Senior Backend Engineer (Remote)",
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/5001",
                        "location": {"name": "Remote"},
                    },
                    {
                        "id": 5002,
                        "title": "Senior Backend Engineer",
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/5002",
                        "location": {"name": "Chennai, India"},
                    },
                ]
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

    # First ingest from third-party portal
    c1 = await svc.check_source(portal_src)
    assert c1.status == SourceCheckStatus.SUCCESS
    assert c1.items_new == 1

    # Then ingest from direct employer career board
    c2 = await svc.check_source(employer_src)
    assert c2.status == SourceCheckStatus.SUCCESS

    opps = list(db_session.scalars(select(Opportunity)).all())
    # 2 unique vacancies: Remote merged across both sources, Chennai kept separate!
    assert len(opps) == 2

    remote_opp = next(o for o in opps if "remote" in (o.location_text or "").lower())
    # Remotive has preserve_canonical_url=True so its canonical URL stays preserved,
    # while the direct employer URL is retained inside source_references!
    assert remote_opp.source_url == "https://remotive.com/remote-jobs/1001"
    refs = remote_opp.metadata_json["source_references"]
    assert len(refs) == 2
    assert {r["source_type"] for r in refs} == {"JOB_PORTAL", "COMPANY_CAREERS"}
    assert any(r["source_url"] == "https://boards.greenhouse.io/acme/jobs/5001" for r in refs)

    chennai_opp = next(o for o in opps if "chennai" in (o.location_text or "").lower())
    assert len(chennai_opp.metadata_json["source_references"]) == 1
    assert chennai_opp.status == OpportunityStatus.ACTIVE

