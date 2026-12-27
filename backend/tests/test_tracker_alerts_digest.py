"""Comprehensive Milestone 4B tests: Applications CRUD, Alerts engine, Daily Digest, and Redis rate limiter."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import redis
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rate_limiter import RateLimiterUnavailableError, RedisLoginRateLimiter
from app.models.auth import User
from app.models.eligibility import EligibilityEvaluation
from app.models.enums import (
    ConnectorType,
    EligibilityStatus,
    FieldVerificationStatus,
    NotificationRelationshipType,
    OpportunityCategory,
    OpportunityType,
    PipelineType,
    SourceReviewStatus,
    SourceType,
)
from app.models.government_intelligence import NotificationRelationship
from app.models.opportunity import Opportunity
from app.models.source import Source
from app.models.tracking import Alert, DailyDigest


def _reset_redis_prefix(prefix: str) -> None:
    try:
        r = redis.from_url("redis://localhost:6379/0", socket_connect_timeout=1)
        keys = r.keys(f"{prefix}*")
        if keys:
            r.delete(*keys)
    except Exception:
        pass


def test_applications_crud_transitions_filters_and_summary(
    client: TestClient, db_session: Session
) -> None:
    today = date(2026, 12, 26)
    # 1. Create manual application (no linked opportunity)
    create_res = client.post(
        "/api/v1/applications",
        json={
            "organization": "Acme Corp",
            "title": "Backend Engineer",
            "application_type": "PRIVATE_JOB",
            "status": "INTERESTED",
            "application_deadline": (today + timedelta(days=2)).isoformat(),
            "exam_date": (today + timedelta(days=7)).isoformat(),
            "notes": "Focus on Python & SQL",
        },
    )
    assert create_res.status_code == 201, create_res.text
    app_id = create_res.json()["id"]

    # 2. Invalid linked opportunity rejected
    bad_link = client.post(
        "/api/v1/applications",
        json={
            "opportunity_id": str(uuid.uuid4()),
            "organization": "Ghost",
            "title": "Ghost Role",
        },
    )
    assert bad_link.status_code == 404

    # 3. Valid status transition INTERESTED -> READY_TO_APPLY -> REJECTED -> invalid back to APPLIED
    assert (
        client.patch(f"/api/v1/applications/{app_id}", json={"status": "READY_TO_APPLY"}).status_code
        == 200
    )
    assert (
        client.patch(f"/api/v1/applications/{app_id}", json={"status": "ELIGIBILITY_REVIEW"}).status_code
        == 200
    )
    assert (
        client.patch(f"/api/v1/applications/{app_id}", json={"status": "REJECTED"}).status_code
        == 200
    )
    invalid = client.patch(f"/api/v1/applications/{app_id}", json={"status": "APPLIED"})
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    # 4. Filters, pagination, and summary (no double counting)
    lst = client.get("/api/v1/applications", params={"application_type": "PRIVATE_JOB", "search": "Acme"})
    assert lst.status_code == 200
    assert lst.json()["total"] == 1

    summary = client.get("/api/v1/applications/summary").json()
    assert summary["total"] == 1
    assert summary["rejected"] == 1
    assert summary["interested"] == 0

    # 5. Delete works
    assert client.delete(f"/api/v1/applications/{app_id}").status_code == 204
    assert client.get(f"/api/v1/applications/{app_id}").status_code == 404


def test_alerts_generation_dedup_corrigendum_and_eligibility_change(
    client: TestClient, db_session: Session
) -> None:
    ref_day = date(2026, 12, 26)
    owner = db_session.scalars(select(User)).one()

    # Tracked app with deadline in 3 days, fee in 1 day, exam in 7 days, interview today
    client.post(
        "/api/v1/applications",
        json={
            "organization": "TNPSC",
            "title": "Group II Exam",
            "application_type": "GOVERNMENT_EXAM",
            "status": "READY_TO_APPLY",
            "application_deadline": (ref_day + timedelta(days=3)).isoformat(),
            "fee_payment_deadline": (ref_day + timedelta(days=1)).isoformat(),
            "exam_date": (ref_day + timedelta(days=7)).isoformat(),
            "interview_date": ref_day.isoformat(),
        },
    )

    # Setup opportunity + unverified corrigendum + eligibility regression
    src = Source(
        name="Alert Test Src",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.TNPSC,
        base_url="https://tnpsc.gov.in",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
    )
    db_session.add(src)
    db_session.flush()
    opp = Opportunity(
        source_id=src.id,
        external_id="tnpsc:alert:1",
        source_url="https://tnpsc.gov.in/n.pdf",
        pipeline=PipelineType.GOVERNMENT,
        opportunity_type=OpportunityType.GOVT_RECRUITMENT,
        category=OpportunityCategory.TNPSC,
        title="AE Recruitment",
        organization="TNPSC",
    )
    db_session.add(opp)
    db_session.flush()

    db_session.add(
        NotificationRelationship(
            original_opportunity_id=opp.id,
            relationship_type=NotificationRelationshipType.CORRIGENDUM,
            title="Corrigendum Draft",
            verification_status=FieldVerificationStatus.UNVERIFIED,
        )
    )
    # Create profile via API then add 2 evaluations: ELIGIBLE -> INELIGIBLE
    profile_id = uuid.UUID(client.get("/api/v1/candidate-profile").json()["id"])
    db_session.add_all(
        [
            EligibilityEvaluation(
                profile_id=profile_id,
                profile_version_number=1,
                opportunity_id=opp.id,
                overall_status=EligibilityStatus.ELIGIBLE,
                rules_engine_version="1.0.0",
                profile_snapshot_json={},
            ),
            EligibilityEvaluation(
                profile_id=profile_id,
                profile_version_number=2,
                opportunity_id=opp.id,
                overall_status=EligibilityStatus.INELIGIBLE,
                rules_engine_version="1.0.0",
                profile_snapshot_json={},
            ),
        ]
    )
    db_session.commit()

    # First generation creates 7 alerts (4 reminders + 1 unverified review corrigendum + 1 eligibility change + 1 new govt opportunity notification)
    g1 = client.post("/api/v1/alerts/generate", json={"reference_date": ref_day.isoformat()}).json()
    assert g1["created_count"] == 7

    # Second generation is 100% idempotent (0 new duplicates!)
    g2 = client.post("/api/v1/alerts/generate", json={"reference_date": ref_day.isoformat()}).json()
    assert g2["created_count"] == 0
    assert g2["skipped_duplicates"] == 7

    alerts = client.get("/api/v1/alerts").json()["items"]
    corr = [a for a in alerts if a["alert_type"] == "CORRIGENDUM"][0]
    assert "Unverified" in corr["title"]

    # Read & Dismiss
    aid = corr["id"]
    assert client.post(f"/api/v1/alerts/{aid}/read").json()["status"] == "READ"
    assert client.post(f"/api/v1/alerts/{aid}/dismiss").json()["status"] == "DISMISSED"

    # Ownership check: alert belongs to authenticated owner
    assert db_session.scalars(select(Alert)).first().user_id == owner.id


def test_daily_digest_generation_and_idempotency(
    client: TestClient, db_session: Session
) -> None:
    d1 = client.post("/api/v1/digest/generate", json={"digest_date": "2026-12-26"})
    assert d1.status_code == 200
    d1_id = d1.json()["id"]
    assert d1.json()["timezone"] == "Asia/Kolkata"
    assert d1.json()["delivery_status"] == "IN_APP_ONLY"

    # Repeat call returns exact same persisted snapshot ID
    d2 = client.post("/api/v1/digest/generate", json={"digest_date": "2026-12-26"})
    assert d2.status_code == 200
    assert d2.json()["id"] == d1_id

    hist = client.get("/api/v1/digest/history").json()
    assert hist["total"] == 1
    assert len(db_session.scalars(select(DailyDigest)).all()) == 1


def test_redis_atomic_rate_limiter_concurrent_and_fail_closed() -> None:
    prefix = "careeros:test:rl:"
    _reset_redis_prefix(prefix)

    # 1. Fail-closed raises when Redis is unreachable in production policy
    class _BrokenRedis:
        def eval(self, *_args, **_kwargs):
            raise RedisConnectionError("simulated outage")

    broken = RedisLoginRateLimiter(
        redis_url="redis://invalid:6379/0",
        fail_closed=True,
        redis_client=_BrokenRedis(),
    )
    try:
        broken.check_allowed("127.0.0.1:owner")
        assert False, "Expected RateLimiterUnavailableError"
    except RateLimiterUnavailableError:
        pass

    # 2. Multi-worker shared state against live Redis 7
    worker_a = RedisLoginRateLimiter(
        redis_url="redis://localhost:6379/0",
        max_attempts=5,
        window_seconds=60,
        fail_closed=True,
        key_prefix=prefix,
    )
    worker_b = RedisLoginRateLimiter(
        redis_url="redis://localhost:6379/0",
        max_attempts=5,
        window_seconds=60,
        fail_closed=True,
        key_prefix=prefix,
    )
    key = "10.0.0.1:shared@example.com"
    try:
        # 5 concurrent failures across two worker instances
        with ThreadPoolExecutor(max_workers=5) as pool:
            futs = [
                pool.submit((worker_a if i % 2 == 0 else worker_b).record_failure, key)
                for i in range(5)
            ]
            for f in futs:
                f.result()

        allowed, retry_after = worker_b.check_allowed(key)
        assert allowed is False
        assert retry_after >= 1

        # Distinct IP/identifier remains unaffected
        other_ok, _ = worker_a.check_allowed("10.0.0.2:other@example.com")
        assert other_ok is True
    finally:
        worker_a.reset(key)
        _reset_redis_prefix(prefix)

