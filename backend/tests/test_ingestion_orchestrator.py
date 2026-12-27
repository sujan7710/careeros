"""Tests for IngestionService orchestration, dedup, versioning, failure safety, and seeding."""

import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors.http_client import SafeHttpClient
from app.core.config import Settings
from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    OpportunityStatus,
    PipelineType,
    SourceCheckStatus,
    SourceReviewStatus,
    SourceType,
)
from app.models.opportunity import NotificationVersion, Opportunity
from app.models.source import RawDocument, Source
from app.services.ingestion_service import IngestionService
from app.services.source_seed import seed_sources
from app.services.storage import ContentAddressedStorage


async def _noop_sleep(_s: float) -> None:
    return None


def _make_gh_source(db: Session) -> Source:
    source = Source(
        name="Test Greenhouse Source",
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
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def test_source_seed_is_idempotent(db_session: Session) -> None:
    cfg = Settings(
        _env_file=None,
        greenhouse_board_tokens="acme",
        lever_site_names="beta",
    )
    first = seed_sources(db_session, settings=cfg)
    assert first["created"] > 0
    total_after_first = first["created"]

    second = seed_sources(db_session, settings=cfg)
    assert second["created"] == 0
    assert second["existing"] == total_after_first


@pytest.mark.asyncio
async def test_duplicate_document_and_opportunity_prevented_and_updates_detected(
    db_session: Session, tmp_path: Path
) -> None:
    source = _make_gh_source(db_session)
    storage = ContentAddressedStorage(tmp_path / "raw")

    payload_v1 = {
        "jobs": [
            {
                "id": 42,
                "title": "Backend Engineer",
                "absolute_url": "https://boards.greenhouse.io/testcorp/jobs/42",
                "location": {"name": "Bengaluru"},
                "updated_at": "2026-12-01T10:00:00Z",
                "content": "<p>Version 1</p>",
            }
        ]
    }
    payload_v2 = {
        "jobs": [
            {
                "id": 42,
                "title": "Senior Backend Engineer",
                "absolute_url": "https://boards.greenhouse.io/testcorp/jobs/42",
                "location": {"name": "Chennai"},
                "updated_at": "2026-12-02T10:00:00Z",
                "content": "<p>Version 2</p>",
            }
        ]
    }
    current_payload = {"data": payload_v1}

    client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                text=json.dumps(current_payload["data"]),
                headers={"content-type": "application/json"},
            )
        ),
    )
    service = IngestionService(db_session, storage=storage, http_client=client)

    # Run 1: initial discovery
    check1 = await service.check_source(source)
    assert check1.status == SourceCheckStatus.SUCCESS
    assert check1.items_discovered == 1
    assert check1.items_new == 1
    assert check1.duration_ms is not None
    assert source.last_successful_check_at is not None

    opp = db_session.scalars(select(Opportunity)).one()
    first_seen = opp.first_seen_at
    assert opp.title == "Backend Engineer"

    # Run 2: identical payload -> duplicate doc & duplicate opportunity prevented
    check2 = await service.check_source(source)
    assert check2.status == SourceCheckStatus.SUCCESS
    assert check2.items_new == 0
    assert check2.items_modified == 0
    assert len(db_session.scalars(select(RawDocument)).all()) == 1
    assert len(db_session.scalars(select(Opportunity)).all()) == 1

    # Run 3: changed payload -> new RawDocument version + opportunity updated in place
    current_payload["data"] = payload_v2
    check3 = await service.check_source(source)
    assert check3.status == SourceCheckStatus.SUCCESS
    assert check3.items_modified == 1

    docs = db_session.scalars(
        select(RawDocument).order_by(RawDocument.version_number.asc())
    ).all()
    assert len(docs) == 2
    assert docs[0].is_latest is False
    assert docs[1].is_latest is True
    assert docs[1].parent_document_id == docs[0].id
    assert docs[1].version_number == 2

    opps = db_session.scalars(select(Opportunity)).all()
    assert len(opps) == 1
    assert opps[0].title == "Senior Backend Engineer"
    assert opps[0].location_text == "Chennai"
    assert opps[0].first_seen_at == first_seen
    assert opps[0].current_version_number == 2


@pytest.mark.asyncio
async def test_failed_source_check_does_not_close_existing_opportunities(
    db_session: Session, tmp_path: Path
) -> None:
    source = _make_gh_source(db_session)
    storage = ContentAddressedStorage(tmp_path / "raw")

    mode = {"fail": False}

    def handler(_r: httpx.Request) -> httpx.Response:
        if mode["fail"]:
            return httpx.Response(500, text="Server Error")
        return httpx.Response(
            200,
            text=json.dumps(
                {
                    "jobs": [
                        {
                            "id": 99,
                            "title": "Platform Engineer",
                            "absolute_url": "https://boards.greenhouse.io/testcorp/jobs/99",
                        }
                    ]
                }
            ),
            headers={"content-type": "application/json"},
        )

    client = SafeHttpClient(
        user_agent="Test/1.0",
        max_retries=0,
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(handler),
    )
    service = IngestionService(db_session, storage=storage, http_client=client)

    ok_check = await service.check_source(source)
    assert ok_check.status == SourceCheckStatus.SUCCESS
    assert len(db_session.scalars(select(Opportunity)).all()) == 1

    # Now fail the check
    mode["fail"] = True
    fail_check = await service.check_source(source)
    assert fail_check.status == SourceCheckStatus.FAILED
    assert fail_check.http_status == 500
    assert fail_check.error_message is not None

    # Existing opportunity MUST remain ACTIVE and untouched.
    opp = db_session.scalars(select(Opportunity)).one()
    assert opp.status == OpportunityStatus.ACTIVE


@pytest.mark.asyncio
async def test_govt_opportunity_creates_append_only_notification_versions(
    db_session: Session, tmp_path: Path
) -> None:
    source = Source(
        name="Test Govt Portal",
        organization="Test Commission",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.SSC,
        base_url="https://example.gov.in/",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        config_json={"fetch_documents": False},
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    title_state = {"text": "Recruitment Notice v1"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(
            200,
            text=f'<html><body><a href="/notice/1">{title_state["text"]}</a></body></html>',
            headers={"content-type": "text/html"},
        )

    client = SafeHttpClient(
        user_agent="Test/1.0",
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
        transport=httpx.MockTransport(handler),
    )
    service = IngestionService(
        db_session, storage=ContentAddressedStorage(tmp_path / "raw"), http_client=client
    )

    await service.check_source(source)
    title_state["text"] = "Recruitment Notice v1 Corrigendum"
    await service.check_source(source)

    versions = db_session.scalars(
        select(NotificationVersion).order_by(NotificationVersion.version_number.asc())
    ).all()
    assert len(versions) == 2
    assert versions[0].version_type.value == "INITIAL"
    assert versions[1].version_type.value == "REVISION"

