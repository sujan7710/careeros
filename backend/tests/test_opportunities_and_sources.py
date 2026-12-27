"""Tests for sources, opportunities, dashboard summary, and database constraints."""

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.enums import (
    GeographicScope,
    NotificationVersionType,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    SourceCheckStatus,
    SourceType,
)
from app.models.opportunity import NotificationVersion, Opportunity
from app.models.source import Source, SourceCheck


def test_empty_state_endpoints(client: TestClient) -> None:
    sources_res = client.get("/api/v1/sources")
    assert sources_res.status_code == 200
    assert sources_res.json()["total"] == 0
    assert sources_res.json()["items"] == []

    opps_res = client.get("/api/v1/opportunities")
    assert opps_res.status_code == 200
    assert opps_res.json()["total"] == 0
    assert opps_res.json()["items"] == []

    dash_res = client.get("/api/v1/dashboard/summary")
    assert dash_res.status_code == 200
    dash = dash_res.json()
    assert dash["total_opportunities"] == 0
    assert dash["private_opportunities"] == 0
    assert dash["government_opportunities"] == 0
    assert dash["upcoming_deadlines_7d"] == 0
    assert dash["applications_tracked"] == 0
    assert dash["latest_source_activity"] == []
    assert len(dash["category_breakdown"]) == len(OpportunityCategory)


def test_filtered_opportunities_and_dashboard_counts(
    client: TestClient, db_session: Session
) -> None:
    now = utc_now()
    gh_source = Source(
        name="Example Greenhouse Board",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        category=OpportunityCategory.PRIVATE,
        connector_key="greenhouse_public_api",
        base_url="https://boards-api.greenhouse.io",
        last_checked_at=now,
        last_status=SourceCheckStatus.SUCCESS,
    )
    govt_source = Source(
        name="TNPSC Official Portal",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        category=OpportunityCategory.TNPSC,
        connector_key="tnpsc_portal",
        base_url="https://www.tnpsc.gov.in",
    )
    db_session.add_all([gh_source, govt_source])
    db_session.flush()

    check = SourceCheck(
        source_id=gh_source.id,
        started_at=now - timedelta(minutes=2),
        completed_at=now,
        status=SourceCheckStatus.SUCCESS,
        http_status=200,
        items_discovered=1,
        items_new=1,
    )
    private_opp = Opportunity(
        source_id=gh_source.id,
        external_id="gh:test:1",
        source_url="https://boards.greenhouse.io/example/jobs/1",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title="Backend Engineer (Python)",
        organization="Example Corp",
        geographic_scope=GeographicScope.ALL_INDIA,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        status=OpportunityStatus.ACTIVE,
        application_deadline_at=now + timedelta(days=5),
    )
    govt_opp = Opportunity(
        source_id=govt_source.id,
        external_id="tnpsc:2026:01",
        source_url="https://www.tnpsc.gov.in/notice/01",
        pipeline=PipelineType.GOVERNMENT,
        opportunity_type=OpportunityType.COMPETITIVE_EXAM,
        category=OpportunityCategory.TNPSC,
        title="Combined Civil Services Examination",
        organization="TNPSC",
        state="Tamil Nadu",
        geographic_scope=GeographicScope.TAMIL_NADU,
        pay_status=PayStatus.DISCLOSED,
        pay_level="Level 22",
        status=OpportunityStatus.ACTIVE,
        application_deadline_at=now + timedelta(days=20),
        exam_date_at=now + timedelta(days=90),
    )
    db_session.add_all([check, private_opp, govt_opp])
    db_session.flush()

    version = NotificationVersion(
        opportunity_id=govt_opp.id,
        version_number=1,
        version_type=NotificationVersionType.INITIAL,
        title="Initial Notification",
        source_url="https://www.tnpsc.gov.in/notice/01",
    )
    db_session.add(version)
    db_session.commit()

    # Dashboard metrics
    summary = client.get("/api/v1/dashboard/summary").json()
    assert summary["total_opportunities"] == 2
    assert summary["private_opportunities"] == 1
    assert summary["government_opportunities"] == 1
    assert summary["competitive_exams"] == 1
    assert summary["upcoming_deadlines_7d"] == 1
    assert summary["upcoming_deadlines_30d"] == 2
    assert summary["total_sources"] == 2
    assert len(summary["latest_source_activity"]) == 1

    # Filter by category
    res_tnpsc = client.get("/api/v1/opportunities", params={"category": "TNPSC"}).json()
    assert res_tnpsc["total"] == 1
    assert res_tnpsc["items"][0]["pay_level"] == "Level 22"

    # Undisclosed salary remains visible
    res_pay = client.get(
        "/api/v1/opportunities", params={"pay_status": "PAY_NOT_DISCLOSED"}
    ).json()
    assert res_pay["total"] == 1
    assert res_pay["items"][0]["compensation_min_annual"] is None

    # Detail includes notification versions
    detail = client.get(f"/api/v1/opportunities/{govt_opp.id}").json()
    assert len(detail["notification_versions"]) == 1
    assert detail["notification_versions"][0]["version_type"] == "INITIAL"

    # Non-existent opportunity returns structured 404
    missing = client.get(f"/api/v1/opportunities/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"


def test_duplicate_opportunity_same_source_prevented(db_session: Session) -> None:
    source = Source(
        name="Duplicate Test Source",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        category=OpportunityCategory.PRIVATE,
        connector_key="test_connector",
        base_url="https://example.com",
    )
    db_session.add(source)
    db_session.flush()

    opp1 = Opportunity(
        source_id=source.id,
        external_id="dup-001",
        source_url="https://example.com/jobs/1",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title="Software Engineer",
        organization="Example",
    )
    opp2 = Opportunity(
        source_id=source.id,
        external_id="dup-001",
        source_url="https://example.com/jobs/1",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        title="Software Engineer Duplicate",
        organization="Example",
    )
    db_session.add_all([opp1, opp2])
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

