"""Milestone 9 tests: department taxonomy, Ashby connector, UPSC separation,
SBI banking parser, source registry opt-in, department filtering, and metrics.
"""

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors.government.parsers.banking import SbiCareersParser
from app.collectors.government.parsers.upsc import UpscActiveExamsParser, UpscRssFeedParser
from app.collectors.http_client import SafeHttpClient
from app.collectors.private_jobs.ashby import parse_ashby_job
from app.core.config import Settings
from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    SourceCheckStatus,
    SourceReviewStatus,
    SourceType,
)
from app.models.opportunity import Opportunity
from app.models.source import Source
from app.services.dashboard_service import DashboardService
from app.services.department_classifier import (
    PRIMARY_DEPARTMENTS,
    classify_banking_role,
    classify_opportunity,
    classify_upsc_notice_kind,
)
from app.services.ingestion_service import IngestionService
from app.services.source_seed import (
    VERIFIED_PUBLIC_PRIVATE_SOURCES,
    seed_sources,
)
from app.services.storage import ContentAddressedStorage


async def _noop_sleep(_s: float) -> None:
    return None


def test_department_taxonomy_distinguishes_tech_specializations_and_other_sectors() -> None:
    assert len(PRIMARY_DEPARTMENTS) == 21
    assert "Chemical Engineering" in PRIMARY_DEPARTMENTS
    assert "Biotechnology / Biomedical" in PRIMARY_DEPARTMENTS
    assert "Aerospace Engineering" in PRIMARY_DEPARTMENTS
    assert "Research / Education" in PRIMARY_DEPARTMENTS

    da = classify_opportunity(
        title="Data Analyst",
        description_text="Requires SQL, Python, Tableau, and Bachelor's Degree.",
        location_text="Bengaluru, India",
    )
    assert da.primary_department == "Data Science / Data Analytics / AI / ML"
    assert da.specialization == "Data Analyst"
    assert "SQL" in da.required_skills and "Tableau" in da.required_skills
    assert da.qualification == "Bachelor's Degree"
    assert da.is_india_relevant is True
    assert da.is_international_remote is False

    py_dev = classify_opportunity(
        title="Senior Python Developer",
        description_text="Build APIs with FastAPI and PostgreSQL.",
        location_text="Remote",
        work_mode="REMOTE",
    )
    assert py_dev.primary_department == "Computer Science / IT"
    assert py_dev.specialization == "Python Developer"
    assert py_dev.experience_level == "SENIOR"
    assert "FastAPI" in py_dev.required_skills
    assert py_dev.is_international_remote is True

    ml = classify_opportunity(title="Machine Learning Engineer", description_text="PyTorch models")
    assert ml.primary_department == "Data Science / Data Analytics / AI / ML"
    assert ml.specialization == "Machine Learning Engineer"
    assert "PyTorch" in ml.required_skills

    # Distinct specializations across non-CS departments (17-dept taxonomy)
    assert classify_opportunity(title="VLSI Design Engineer").primary_department == "Semiconductor / VLSI"
    assert classify_opportunity(title="Embedded Firmware Engineer").primary_department == "Electronics / ECE"
    assert classify_opportunity(title="Power Systems Engineer").primary_department == "Electrical Engineering"
    assert classify_opportunity(title="Automotive Powertrain Engineer").primary_department == "Automotive Engineering"
    assert classify_opportunity(title="Plant Manufacturing Engineer").primary_department == "Manufacturing / Production"
    assert classify_opportunity(title="Mechanical CAD Engineer").primary_department == "Mechanical Engineering"
    assert classify_opportunity(title="Structural Civil Engineer").primary_department == "Civil Engineering"
    assert classify_opportunity(title="Chartered Accountant").primary_department == "Finance / Accounting"
    assert classify_opportunity(title="Talent Acquisition Recruiter").primary_department == "HR"
    assert classify_opportunity(title="Supply Chain Operations Manager").primary_department == "Management / Operations"
    assert classify_opportunity(title="Account Executive Sales").primary_department == "Sales / Marketing"
    assert classify_opportunity(title="UX Product Designer").primary_department == "Design / Product"
    assert classify_opportunity(title="Corporate Legal Counsel").primary_department == "Legal / Compliance"
    assert classify_opportunity(title="Clinical Research Analyst").primary_department == "Healthcare / Life Sciences"

    # Ambiguous title with no source dept stays Other / UNKNOWN (never fabricated)
    unk = classify_opportunity(title="Coordinator")
    assert unk.primary_department == "Other"
    assert unk.experience_level == "UNKNOWN"
    assert unk.qualification is None


def test_banking_and_upsc_classifiers() -> None:
    assert classify_banking_role("Recruitment of Probationary Officers (PO/MT)") == "PO"
    assert classify_banking_role("CRP CSA Clerk Recruitment") == "CLERK"
    assert classify_banking_role("Engagement of Specialist Cadre Officer CRPD/SCO/2026-27/37") == "SO"
    assert classify_banking_role("RBI Officers in Grade B") == "GRADE_B"
    assert classify_banking_role("RBI Assistant Recruitment") == "ASSISTANT"

    assert classify_upsc_notice_kind("Civil Services (Preliminary) Examination 2027") == "COMPETITIVE_EXAM"
    assert classify_upsc_notice_kind("Advertisement No. 16 - 2026", source_hint="DIRECT_RECRUITMENT") == "DIRECT_RECRUITMENT"
    assert classify_upsc_notice_kind("Annual Examination Calendar 2027") == "EXAM_SCHEDULE"
    assert classify_upsc_notice_kind("Final Result - Engineering Services 2026") == "RESULT_OR_INFO"


def test_ashby_parser_compensation_and_remote_classification() -> None:
    item = {
        "id": "ash-1",
        "title": "Applied AI Engineer",
        "department": "Engineering",
        "location": "Remote",
        "isRemote": True,
        "employmentType": "FullTime",
        "publishedAt": "2026-12-20T12:00:00Z",
        "jobUrl": "https://jobs.ashbyhq.com/example/ash-1",
        "descriptionPlain": "Python and PyTorch systems.",
        "compensation": {
            "compensationTierSummary": "$180K - $240K",
            "summaryComponents": [
                {
                    "compensationType": "Salary",
                    "minValue": 180000,
                    "maxValue": 240000,
                    "currencyCode": "USD",
                    "interval": "1 year",
                }
            ],
        },
    }
    opp = parse_ashby_job(item, organization="ExampleAI", org_slug="example")
    assert opp.external_id == "ashby:example:ash-1"
    assert opp.pay_status == PayStatus.DISCLOSED
    assert opp.pay_currency == "USD"
    assert str(opp.compensation_min_annual) == "180000"
    assert opp.work_mode.value == "REMOTE"

    # Without compensation -> PAY_NOT_DISCLOSED (never invented)
    no_comp = parse_ashby_job(
        {"id": "ash-2", "title": "Accountant", "jobUrl": "https://jobs.ashbyhq.com/example/ash-2"},
        organization="ExampleAI",
        org_slug="example",
    )
    assert no_comp.pay_status == PayStatus.PAY_NOT_DISCLOSED
    assert no_comp.compensation_min_annual is None


@pytest.mark.asyncio
async def test_ashby_ingestion_classifies_department_and_expires_removed_jobs(
    db_session: Session, tmp_path: Path
) -> None:
    source = Source(
        name="Ashby — example",
        organization="ExampleAI",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.ASHBY,
        connector_key="ashby_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.ashbyhq.com/posting-api/job-board/example?includeCompensation=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"org_slug": "example", "organization": "ExampleAI", "check_robots_txt": False},
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    payload = {
        "jobs": [
            {
                "id": "j1",
                "title": "Data Analyst",
                "location": "Bengaluru, India",
                "jobUrl": "https://jobs.ashbyhq.com/example/j1",
                "descriptionPlain": "SQL and Power BI",
            },
            {
                "id": "j2",
                "title": "Python Developer",
                "location": "Remote",
                "isRemote": True,
                "jobUrl": "https://jobs.ashbyhq.com/example/j2",
                "descriptionPlain": "Python FastAPI",
            },
        ]
    }
    client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, text=json.dumps(payload), headers={"content-type": "application/json"})
        ),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)
    check1 = await svc.check_source(source)
    assert check1.status == SourceCheckStatus.SUCCESS
    assert check1.items_new == 2

    opps = {o.external_id: o for o in db_session.scalars(select(Opportunity)).all()}
    assert opps["ashby:example:j1"].department == "Data Science / Data Analytics / AI / ML"
    assert opps["ashby:example:j1"].metadata_json["specialization"] == "Data Analyst"
    assert opps["ashby:example:j1"].metadata_json["is_india_relevant"] is True
    assert opps["ashby:example:j2"].department == "Computer Science / IT"
    assert opps["ashby:example:j2"].metadata_json["specialization"] == "Python Developer"
    assert opps["ashby:example:j2"].metadata_json["is_international_remote"] is True

    # Remove j2 on HTTP 200 snapshot -> marked EXPIRED without deletion
    payload["jobs"] = [payload["jobs"][0]]
    check2 = await svc.check_source(source)
    assert check2.request_metadata["opportunities_expired"] == 1
    db_session.refresh(opps["ashby:example:j2"])
    assert opps["ashby:example:j2"].status == OpportunityStatus.EXPIRED


@pytest.mark.asyncio
async def test_upsc_rss_and_sbi_careers_ingestion(db_session: Session, tmp_path: Path) -> None:
    rss_xml = """<?xml version="1.0" encoding="utf-8"?>
    <rss version="2.0"><channel>
      <title>UPSC</title>
      <item>
        <title>UPSC</title>
        <link>https://www.upsc.gov.in/uploads/2026/12/AdvtNo-16-2026-Engl-241226.pdf</link>
        <guid>Advertisement No. 16 - 2026</guid>
        <pubDate>Thu, 24 Dec 2026 17:00:00 +0000</pubDate>
        <description>Advertisement No. 16 - 2026</description>
      </item>
      <item>
        <pubDate>Thu, 01 Jan 1970 00:00:00 +0000</pubDate>
        <description>Advertisement No. 16 - 2026</description>
      </item>
    </channel></rss>"""

    upsc_src = Source(
        name="UPSC RSS Test",
        organization="UPSC",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.NOTIFICATION_FEED,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.UPSC,
        base_url="https://www.upsc.gov.in/rss-feed/",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"parser_key": "upsc_rss_feed", "fetch_documents": False},
    )
    sbi_html = """
    <div>
      <div>
        ENGAGEMENT OF SPECIALIST CADRE OFFICER ON FIXED TERM EMPLOYMENT BASIS (FTE)
        (Apply Online from 22.12.2026 TO 11.01.2099)
        ADVERTISEMENT NO: CRPD/SCO/2026-27/37
        LAST DATE TO APPLY : 11-01-2099
        <a href="/documents/77530/22122026_ADVT_SCO_37.pdf">English</a>
        <a href="https://recruitment.sbi.bank.in/crpd-sco-2026-27-37/apply">Apply Now</a>
      </div>
    </div>
    """
    sbi_src = Source(
        name="SBI Careers Test",
        organization="State Bank of India (SBI)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.BANKING,
        base_url="https://sbi.bank.in/web/careers/current-openings",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"parser_key": "sbi_careers", "fetch_documents": False},
    )
    db_session.add_all([upsc_src, sbi_src])
    db_session.commit()

    def handler(req: httpx.Request) -> httpx.Response:
        if "rss-feed" in str(req.url):
            return httpx.Response(200, text=rss_xml, headers={"content-type": "application/rss+xml; charset=utf-8"})
        return httpx.Response(200, text=sbi_html, headers={"content-type": "text/html"})

    client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(handler),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)

    chk_upsc = await svc.check_source(upsc_src)
    assert chk_upsc.status == SourceCheckStatus.SUCCESS
    assert chk_upsc.items_new == 1  # Stub item without link skipped!

    chk_sbi = await svc.check_source(sbi_src)
    assert chk_sbi.status == SourceCheckStatus.SUCCESS
    assert chk_sbi.items_new == 1

    opps = list(db_session.scalars(select(Opportunity)).all())
    upsc_opp = next(o for o in opps if o.category == OpportunityCategory.UPSC)
    assert upsc_opp.metadata_json["upsc_notice_kind"] == "DIRECT_RECRUITMENT"
    assert upsc_opp.status == OpportunityStatus.UNKNOWN  # No closing date in RSS -> UNKNOWN!

    sbi_opp = next(o for o in opps if o.category == OpportunityCategory.BANKING)
    assert sbi_opp.advertisement_number == "CRPD/SCO/2026-27/37"
    assert sbi_opp.metadata_json["banking_role_category"] == "SO"
    assert sbi_opp.status == OpportunityStatus.ACTIVE


def test_department_filter_and_dashboard_breakdowns_and_opt_in_seed(
    db_session: Session, client: TestClient
) -> None:
    cfg = Settings(_env_file=None)
    res_default = seed_sources(db_session, settings=cfg)
    assert res_default["created"] > 0
    # Default seed does NOT auto-activate ANY private company boards or free portals!
    priv_default = list(
        db_session.scalars(select(Source).where(Source.pipeline == PipelineType.PRIVATE)).all()
    )
    assert all(not s.is_active for s in priv_default)
    assert len(priv_default) == 12  # 12 disabled MANUAL_LINK_ONLY / NEEDS_PARTNER_ACCESS private portals

    # Opt-in flag seeds the verified public company boards + 2 free public job portals
    from app.services.source_seed import VERIFIED_FREE_JOB_PORTAL_SOURCES

    res_opt_in = seed_sources(db_session, settings=cfg, include_verified_private=True)
    assert res_opt_in["created"] == (
        len(VERIFIED_PUBLIC_PRIVATE_SOURCES) + len(VERIFIED_FREE_JOB_PORTAL_SOURCES)
    )

    gh_src = db_session.scalars(
        select(Source).where(Source.connector_type == ConnectorType.GREENHOUSE)
    ).first()
    assert gh_src is not None
    db_session.add_all(
        [
            Opportunity(
                source_id=gh_src.id,
                external_id="gh:t:1",
                source_url="https://example.com/1",
                pipeline=PipelineType.PRIVATE,
                opportunity_type=OpportunityType.DIRECT_JOB,
                category=OpportunityCategory.PRIVATE,
                title="Python Developer",
                organization="Org",
                department="Computer Science / IT",
            ),
            Opportunity(
                source_id=gh_src.id,
                external_id="gh:t:2",
                source_url="https://example.com/2",
                pipeline=PipelineType.PRIVATE,
                opportunity_type=OpportunityType.DIRECT_JOB,
                category=OpportunityCategory.PRIVATE,
                title="Data Analyst",
                organization="Org",
                department="Data Science / Data Analytics / AI / ML",
            ),
        ]
    )
    db_session.commit()

    api_res = client.get("/api/v1/opportunities", params={"department": "Computer Science / IT"})
    assert api_res.status_code == 200
    assert api_res.json()["total"] == 1
    assert api_res.json()["items"][0]["title"] == "Python Developer"

    summary = DashboardService(db_session).get_summary()
    dept_map = {d.department: d.count for d in summary.department_breakdown}
    assert dept_map["Computer Science / IT"] == 1
    assert dept_map["Data Science / Data Analytics / AI / ML"] == 1
    assert len(summary.source_breakdown) == 1

