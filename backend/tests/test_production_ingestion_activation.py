"""Comprehensive tests for production ingestion activation, TNPSC fallback,
private board expiration, scheduling safeguards, and observability states.
"""

import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors.government.parsers.tnpsc import (
    TnpscExamDashboardParser,
    TnpscNoticeParser,
)
from app.collectors.http_client import SafeHttpClient
from app.collectors.private_jobs.greenhouse import parse_greenhouse_job
from app.collectors.private_jobs.lever import parse_lever_posting
from app.core.config import Settings
from app.database.base import utc_now
from app.models.enums import (
    ConnectorType,
    MonitorRunStatus,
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
from app.services.ingestion_service import IngestionService
from app.services.source_seed import preview_source_seed, seed_sources
from app.services.storage import ContentAddressedStorage
from app.workers.celery_app import celery_app
from app.workers.tasks import monitor_all_enabled_sources_task


async def _noop_sleep(_s: float) -> None:
    return None


def test_seed_sources_activation_rules_and_no_overwrite(db_session: Session) -> None:
    cfg = Settings(
        _env_file=None,
        greenhouse_board_tokens="acme, acme, ",
        lever_site_names="beta, beta",
    )
    preview = preview_source_seed(db_session, settings=cfg)
    assert preview["created"] == 0
    assert preview["would_create"] == 50  # 32 curated gov + 16 disabled job portals + 1 GH + 1 Lever
    assert preview["active_to_create"] == 6  # 4 active gov + acme + beta
    assert preview["needs_review_to_create"] == 27

    first = seed_sources(db_session, settings=cfg)
    assert first["created"] == 50
    assert first["active_created"] == 6
    assert first["needs_review_created"] == 27

    # Verify all 16 closed/partner-only/manual-link job portals are safely disabled
    job_portals = list(
        db_session.scalars(select(Source).where(Source.source_type == SourceType.JOB_PORTAL)).all()
    )
    assert len(job_portals) == 16
    assert all(not p.is_active and p.review_status == SourceReviewStatus.DISABLED for p in job_portals)

    # Verify ONLY verified live government sources are active
    gov_sources = list(
        db_session.scalars(select(Source).where(Source.pipeline == PipelineType.GOVERNMENT)).all()
    )
    active_gov = {
        s.name for s in gov_sources if s.is_active or s.review_status == SourceReviewStatus.ACTIVE
    }
    assert active_gov == {
        "TNPSC Exam Dashboard (Current)",
        "UPSC Active Examinations",
        "UPSC Recruitment Advertisements (RSS)",
        "SBI Careers Official Portal",
    }

    # Archival Notification.aspx source is kept PAUSED & inactive
    archival = next(s for s in gov_sources if s.name == "TNPSC Official Portal")
    assert archival.is_active is False
    assert archival.review_status == SourceReviewStatus.PAUSED

    # Mutate TNPSC config manually -> re-running seed_sources MUST NOT overwrite it
    tnpsc = next(s for s in gov_sources if s.name == "TNPSC Exam Dashboard (Current)")
    tnpsc.is_active = False
    tnpsc.check_interval_minutes = 720
    db_session.commit()

    second = seed_sources(db_session, settings=cfg)
    assert second["created"] == 0
    assert second["existing"] == 50

    db_session.refresh(tnpsc)
    assert tnpsc.is_active is False
    assert tnpsc.check_interval_minutes == 720


def test_tnpsc_parser_handles_missing_pdf_and_malformed_rows() -> None:
    html = """
    <table>
      <tr><th>S No</th><th>Notif No</th><th>Post</th><th>From</th><th>To</th><th>Exam</th></tr>
      <tr><td>1</td><td></td><td></td><td></td><td></td></tr>
      <tr>
        <td>2</td>
        <td>01/2026</td>
        <td>JUNIOR ASSISTANT NOTICE WITHOUT PDF</td>
        <td>10/01/2026</td>
        <td>invalid-date</td>
        <td>TBA</td>
      </tr>
      <tr>
        <td>3</td>
        <td></td>
        <td>SECOND NOTICE WITHOUT ADVT OR PDF</td>
        <td>—</td>
        <td>—</td>
        <td>—</td>
      </tr>
      <tr>
        <td>4</td>
        <td>02/2026</td>
        <td>ASSISTANT ENGINEER <a href="../Document/english/AE_2026.pdf">PDF</a></td>
        <td>01/02/2026</td>
        <td>28/02/2026</td>
        <td>15/05/2026</td>
      </tr>
    </table>
    """
    notices = TnpscNoticeParser().parse_listing(html)
    assert len(notices) == 3

    no_pdf = notices[0]
    assert no_pdf.is_listing_page_fallback is True
    assert no_pdf.application_closing_date is None
    assert no_pdf.examination_date is None
    assert any(ev.field == "official_notification_link" for ev in no_pdf.evidence)

    no_advt = notices[1]
    assert no_advt.is_listing_page_fallback is True
    assert no_advt.advertisement_number is None
    assert no_advt.application_opening_date is None

    with_pdf = notices[2]
    assert with_pdf.is_listing_page_fallback is False
    assert with_pdf.official_notification_link.endswith("AE_2026.pdf")


@pytest.mark.asyncio
async def test_tnpsc_fallback_notices_do_not_collide_in_persistence(
    db_session: Session, tmp_path: Path
) -> None:
    source = Source(
        name="TNPSC Fixture Source",
        organization="TNPSC",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.TNPSC,
        base_url="https://tnpsc.gov.in/English/Notification.aspx",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"parser_key": "tnpsc", "fetch_documents": False},
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    html = """
    <table>
      <tr><td>1</td><td></td><td>FIRST LISTING ONLY NOTICE</td><td>—</td><td>—</td><td>—</td></tr>
      <tr><td>2</td><td></td><td>SECOND LISTING ONLY NOTICE</td><td>—</td><td>—</td><td>—</td></tr>
    </table>
    """
    client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, text=html, headers={"content-type": "text/html"})
        ),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)
    check = await svc.check_source(source)
    assert check.status == SourceCheckStatus.SUCCESS
    assert check.items_discovered == 2
    assert check.items_new == 2

    opps = list(db_session.scalars(select(Opportunity)).all())
    assert len(opps) == 2
    for opp in opps:
        assert opp.metadata_json.get("notification_link_type") == "LISTING_PAGE"
        assert opp.is_verified is False


@pytest.mark.asyncio
async def test_private_board_removal_marks_expired_without_deleting(
    db_session: Session, tmp_path: Path
) -> None:
    source = Source(
        name="Greenhouse Expiry Test",
        organization="TestCorp",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/testcorp/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"board_token": "testcorp", "organization": "TestCorp", "check_robots_txt": False},
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    state = {
        "jobs": [
            {"id": 1, "title": "Role A", "absolute_url": "https://boards.greenhouse.io/testcorp/jobs/1"},
            {"id": 2, "title": "Role B", "absolute_url": "https://boards.greenhouse.io/testcorp/jobs/2"},
        ]
    }
    client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, text=json.dumps(state), headers={"content-type": "application/json"})
        ),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)

    await svc.check_source(source)
    assert len(db_session.scalars(select(Opportunity)).all()) == 2

    # Remove Role B on next successful full snapshot
    state["jobs"] = [
        {"id": 1, "title": "Role A", "absolute_url": "https://boards.greenhouse.io/testcorp/jobs/1"}
    ]
    check2 = await svc.check_source(source)
    assert check2.request_metadata["opportunities_expired"] == 1

    opps = {o.external_id: o for o in db_session.scalars(select(Opportunity)).all()}
    assert len(opps) == 2  # Historical record preserved!
    assert opps["greenhouse:testcorp:1"].status == OpportunityStatus.ACTIVE
    assert opps["greenhouse:testcorp:2"].status == OpportunityStatus.EXPIRED
    assert "removed_from_board_at" in opps["greenhouse:testcorp:2"].metadata_json


@pytest.mark.asyncio
async def test_batch_respects_only_due_and_isolates_failed_source(
    db_session: Session, tmp_path: Path
) -> None:
    src_ok = Source(
        name="OK GH Board",
        organization="OkCorp",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/okcorp/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        check_interval_minutes=1440,
        config_json={"board_token": "okcorp", "organization": "OkCorp", "check_robots_txt": False},
    )
    src_fail = Source(
        name="Failing Lever Board",
        organization="FailCorp",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.LEVER,
        connector_key="lever_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.lever.co/v0/postings/failcorp?mode=json",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        check_interval_minutes=1440,
        config_json={"company_slug": "failcorp", "organization": "FailCorp", "check_robots_txt": False},
    )
    src_not_due = Source(
        name="Recently Checked Board",
        organization="FreshCorp",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/freshcorp/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        check_interval_minutes=1440,
        last_checked_at=utc_now() - timedelta(minutes=10),
        config_json={"board_token": "freshcorp", "organization": "FreshCorp", "check_robots_txt": False},
    )
    db_session.add_all([src_ok, src_fail, src_not_due])
    db_session.commit()

    def handler(req: httpx.Request) -> httpx.Response:
        if "okcorp" in str(req.url):
            return httpx.Response(
                200,
                text=json.dumps({"jobs": [{"id": 7, "title": "Eng", "absolute_url": "https://boards.greenhouse.io/okcorp/jobs/7"}]}),
                headers={"content-type": "application/json"},
            )
        return httpx.Response(503, text="Service Unavailable")

    client = SafeHttpClient(
        user_agent="Test/1.0",
        max_retries=0,
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(handler),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)
    run = await svc.run_monitoring_batch(trigger_type="SCHEDULED", only_due=True)

    assert run.status == MonitorRunStatus.PARTIAL
    assert run.sources_targeted == 2
    assert run.sources_succeeded == 1
    assert run.sources_failed == 1
    assert run.sources_skipped == 1
    assert "Recently Checked Board" in run.summary_json["sources_not_due"]


def test_source_check_endpoint_guards_unreviewed_source(client: TestClient) -> None:
    created = client.post(
        "/api/v1/sources",
        json={
            "name": "Unreviewed Portal",
            "organization": "Test",
            "pipeline": "GOVERNMENT",
            "source_type": "GOVERNMENT_PORTAL",
            "connector_type": "OFFICIAL_PORTAL",
            "category": "UPSC",
            "base_url": "https://www.upsc.gov.in",
            "review_status": "NEEDS_CONNECTOR_REVIEW",
            "is_active": False,
        },
    )
    assert created.status_code == 201
    sid = created.json()["id"]

    blocked = client.post(f"/api/v1/sources/{sid}/check")
    assert blocked.status_code == 409


def test_dashboard_ingestion_states_and_monitor_stats(db_session: Session, client: TestClient) -> None:
    dash = DashboardService(db_session)
    assert dash.get_summary().ingestion_state == "NO_SOURCES_CONFIGURED"

    src = Source(
        name="State Source",
        organization="Org",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/org/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
    )
    db_session.add(src)
    db_session.commit()
    assert dash.get_summary().ingestion_state == "CONFIGURED_NOT_CHECKED"

    src.last_status = SourceCheckStatus.FAILED
    src.last_checked_at = utc_now()
    db_session.commit()
    assert dash.get_summary().ingestion_state == "COLLECTION_FAILED"

    src.last_status = SourceCheckStatus.SUCCESS
    src.last_successful_check_at = utc_now()
    db_session.commit()
    assert dash.get_summary().ingestion_state == "ZERO_RESULTS"

    opp = Opportunity(
        source_id=src.id,
        external_id="greenhouse:org:101",
        source_url="https://boards.greenhouse.io/org/jobs/101",
        pipeline=PipelineType.PRIVATE,
        opportunity_type="DIRECT_JOB",
        category=OpportunityCategory.PRIVATE,
        title="Software Engineer",
        organization="Org",
    )
    db_session.add(opp)
    db_session.commit()
    summary = dash.get_summary()
    assert summary.ingestion_state == "OPPORTUNITIES_AVAILABLE"
    assert summary.sources_succeeded == 1

    mon = client.get("/api/v1/monitor/status")
    assert mon.status_code == 200
    body = mon.json()
    assert body["total_sources"] == 1
    assert body["sources_succeeded"] == 1
    assert "expired_opportunities" in body
    assert "source_errors" in body


def test_private_connectors_explicit_fields_and_celery_overlap_lock() -> None:
    gh = parse_greenhouse_job(
        {
            "id": 1,
            "title": "Engineer",
            "absolute_url": "https://boards.greenhouse.io/a/jobs/1",
            "metadata": [
                {"name": "Workplace Type", "value": "Hybrid"},
                {"name": "Employment Type", "value": "Full-Time"},
            ],
        },
        organization="A",
        board_token="a",
    )
    assert gh.work_mode.value == "HYBRID"
    assert gh.metadata_json["employment_type"] == "Full-Time"

    lv = parse_lever_posting(
        {
            "id": "x1",
            "text": "Analyst",
            "hostedUrl": "https://jobs.lever.co/b/x1",
            "workplaceType": "remote",
        },
        organization="B",
        company_slug="b",
    )
    assert lv.work_mode.value == "REMOTE"

    assert celery_app.conf.timezone == "UTC"
    assert "monitor-due-sources-daily" in celery_app.conf.beat_schedule

    with patch("app.workers.tasks._redis_overlap_lock") as mock_lock:
        mock_lock.return_value.__enter__.return_value = False
        mock_lock.return_value.__exit__.return_value = False
        res = monitor_all_enabled_sources_task.run()
        assert res == {"status": "skipped_overlap"}


@pytest.mark.asyncio
async def test_tnpsc_exam_dashboard_two_stage_and_freshness_expiry(
    db_session: Session, tmp_path: Path
) -> None:
    """Verifies current open notice stays ACTIVE, past deadline + future exam date is EXPIRED,
    missing deadline becomes UNKNOWN (never ACTIVE), RIMC school admission is excluded from
    opportunities while archived in raw_documents, and single failed detail page does not abort.
    """
    index_html = """
    <div id="examlist">
      <a href="index.aspx?notid=open-14">1. COMBINED TECHNICAL SERVICES - 14/2026</a>
      <a href="index.aspx?notid=closed-11">2. COMBINED CIVIL SERVICES GROUP IV - 11/2026</a>
      <a href="index.aspx?notid=rimc-01">3. RASHTRIYA INDIAN MILITARY COLLEGE, DEHRADUN (JANUARY-2027 TERM) - 01/2026</a>
      <a href="index.aspx?notid=nodl-02">4. TECHNICAL NOTICE WITHOUT DEADLINE - 02/2026</a>
      <a href="index.aspx?notid=broken-99">5. BROKEN DETAIL NOTICE - 99/2026</a>
    </div>
    """
    detail_open = """
    <h5>COMBINED TECHNICAL SERVICES - 14/2026</h5>
    <table>
      <tr><td>Notification</td><td>Notification No. 14/2026</td><td><a href="/document/english/cts14.pdf">View</a></td><td>04-12-2026</td></tr>
      <tr><td>Apply Online</td><td>Date of commencement of receiving application : 08.12.2026 Last date and time for submission of online application : 06.01.2099 - 11:59 P.M</td><td><a href="https://apply.tnpscexams.in/secure">Open</a></td><td>08-12-2026</td></tr>
    </table>
    """
    detail_closed_future_exam = """
    <h5>COMBINED CIVIL SERVICES GROUP IV - 11/2026</h5>
    <table>
      <tr><td>Notification</td><td>Notification No. 11/2026</td><td><a href="/document/english/grp4.pdf">View</a></td><td>06-10-2026</td></tr>
      <tr><td>Date of Examination</td><td>Date of Examination : 10/01/2099</td><td></td><td>06-10-2026</td></tr>
      <tr><td>Apply Online</td><td>Date of commencement of receiving application : 06.10.2026 Last date and time for submission of online application : 08.11.2025 - 11:59 P.M</td><td><a href="https://apply.tnpscexams.in/secure">Open</a></td><td>06-10-2026</td></tr>
      <tr><td>Addendum</td><td>Addendum (11A/2026)</td><td><a href="/Document/english/11A.pdf">View</a></td><td>29-10-2026</td></tr>
    </table>
    """
    detail_rimc = """
    <h5>RASHTRIYA INDIAN MILITARY COLLEGE, DEHRADUN (JANUARY-2027 TERM) - 01/2026</h5>
    <table>
      <tr><td>Notification</td><td>Notification No. 01/2026</td><td><a href="/document/english/rimc.pdf">View</a></td><td>13-02-2026</td></tr>
      <tr><td>Date of Examination</td><td>Date of Examination : 07/06/2026</td><td></td><td>13-02-2026</td></tr>
    </table>
    """
    detail_no_deadline = """
    <h5>TECHNICAL NOTICE WITHOUT DEADLINE - 02/2026</h5>
    <table>
      <tr><td>Notification</td><td>Notification No. 02/2026</td><td><a href="/document/english/tech02.pdf">View</a></td><td>15-12-2026</td></tr>
    </table>
    """

    source = Source(
        name="TNPSC Exam Dashboard (Test)",
        organization="TNPSC",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.TNPSC,
        base_url="https://tnpsc.gov.in/web/examdashboard/index.aspx",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"parser_key": "tnpsc_exam_dashboard", "fetch_documents": False},
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    def handler(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "notid=open-14" in u:
            return httpx.Response(200, text=detail_open, headers={"content-type": "text/html"})
        if "notid=closed-11" in u:
            return httpx.Response(200, text=detail_closed_future_exam, headers={"content-type": "text/html"})
        if "notid=rimc-01" in u:
            return httpx.Response(200, text=detail_rimc, headers={"content-type": "text/html"})
        if "notid=nodl-02" in u:
            return httpx.Response(200, text=detail_no_deadline, headers={"content-type": "text/html"})
        if "notid=broken-99" in u:
            return httpx.Response(502, text="Bad Gateway")
        return httpx.Response(200, text=index_html, headers={"content-type": "text/html"})

    client = SafeHttpClient(
        user_agent="Test/1.0",
        max_retries=0,
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(handler),
    )
    svc = IngestionService(db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client)
    check = await svc.check_source(source)

    # 3 employment opportunities persisted, 1 RIMC excluded (archived in raw_documents), 1 HTTP 502 warning
    assert check.status == SourceCheckStatus.PARTIAL
    assert check.items_discovered == 5
    assert check.items_new == 3
    excluded = check.request_metadata["non_employment_excluded"]
    assert len(excluded) == 1
    assert excluded[0]["advertisement_number"] == "01/2026"
    assert excluded[0]["reason"] == "SCHOOL_ADMISSION_EXAM"

    by_advt = {o.advertisement_number: o for o in db_session.scalars(select(Opportunity)).all()}
    assert set(by_advt.keys()) == {"14/2026", "11/2026", "02/2026"}
    assert "01/2026" not in by_advt  # Excluded from employment opportunities feed!

    assert by_advt["14/2026"].status == OpportunityStatus.ACTIVE
    assert by_advt["14/2026"].source_url.endswith("cts14.pdf")
    assert by_advt["14/2026"].published_at is not None

    # Past closing date with FUTURE exam date MUST be EXPIRED (not open!)
    assert by_advt["11/2026"].status == OpportunityStatus.EXPIRED
    assert by_advt["11/2026"].exam_date_at is not None
    assert by_advt["11/2026"].application_deadline_at is not None

    # Missing deadline stays None AND status is UNKNOWN (never implied open!)
    assert by_advt["02/2026"].application_deadline_at is None
    assert by_advt["02/2026"].status == OpportunityStatus.UNKNOWN
    assert by_advt["02/2026"].is_verified is False

    # Dashboard distinguishes open / expired / deadline unknown accurately
    dash = DashboardService(db_session).get_summary()
    assert dash.open_opportunities == 1
    assert dash.expired_opportunities == 1
    assert dash.deadline_unknown_opportunities == 1

    # Direct parser smoke check for index card extraction
    cards = TnpscExamDashboardParser().parse_card_links(index_html)
    assert len(cards) == 5
    assert cards[0]["advertisement_number"] == "14/2026"


def test_monitor_task_trigger_types_manual_and_scheduled() -> None:
    """Verify both MANUAL and SCHEDULED trigger_type values propagate into MonitorRun."""
    from unittest.mock import AsyncMock, MagicMock

    for expected in ("SCHEDULED", "MANUAL"):
        mock_run = MagicMock(
            id="00000000-0000-0000-0000-000000000001",
            trigger_type=expected,
            sources_targeted=0,
            sources_succeeded=0,
            sources_failed=0,
            sources_skipped=0,
            items_discovered=0,
            items_new=0,
            items_modified=0,
        )
        mock_run.status.value = "COMPLETED"
        with (
            patch("app.workers.tasks._redis_overlap_lock") as mock_lock,
            patch("app.workers.tasks.SessionLocal") as mock_session,
            patch("app.workers.tasks.IngestionService") as mock_svc_cls,
        ):
            mock_lock.return_value.__enter__.return_value = True
            mock_lock.return_value.__exit__.return_value = False
            mock_session.return_value.__enter__.return_value = MagicMock()
            mock_session.return_value.__exit__.return_value = False
            mock_svc = mock_svc_cls.return_value
            mock_svc.run_monitoring_batch = AsyncMock(return_value=mock_run)

            res = monitor_all_enabled_sources_task.run(only_due=(expected == "SCHEDULED"), trigger_type=expected)
            assert res["trigger_type"] == expected
            mock_svc.run_monitoring_batch.assert_awaited_once_with(
                trigger_type=expected,
                only_due=(expected == "SCHEDULED"),
            )

    with pytest.raises(ValueError, match="Unsupported trigger_type"):
        monitor_all_enabled_sources_task.run(trigger_type="INVALID")

