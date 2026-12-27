"""Comprehensive security tests for authentication, sessions, CSRF, rate limiting, and API protection."""

import os
import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.auth import User, UserSession
from app.models.enums import (
    ConnectorType,
    FieldVerificationStatus,
    OpportunityCategory,
    OpportunityType,
    PipelineType,
    SourceReviewStatus,
    SourceType,
)
from app.models.government_intelligence import RecruitmentFieldEvidence
from app.models.opportunity import Opportunity
from app.models.source import Source

SETUP_HEADERS = {"X-Setup-Token": os.environ["OWNER_INIT_TOKEN"]}
OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "StrongOwnerPassword!2026"


def _init_owner(anon_client: TestClient) -> dict:
    res = anon_client.post(
        "/api/v1/auth/initialize-owner",
        headers=SETUP_HEADERS,
        json={"email": OWNER_EMAIL, "username": "owner", "password": OWNER_PASSWORD},
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_initialize_owner_requires_setup_token_and_prevents_duplicate(
    anon_client: TestClient, db_session: Session
) -> None:
    # Missing or wrong token rejected
    bad = anon_client.post(
        "/api/v1/auth/initialize-owner",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert bad.status_code == 403

    # Weak password rejected
    weak = anon_client.post(
        "/api/v1/auth/initialize-owner",
        headers=SETUP_HEADERS,
        json={"email": OWNER_EMAIL, "password": "short"},
    )
    assert weak.status_code == 422

    # Valid initialization succeeds and never leaks password_hash
    data = _init_owner(anon_client)
    assert data["user"]["email"] == OWNER_EMAIL
    assert "password_hash" not in data["user"]
    assert "password" not in str(data).lower() or "password_hash" not in data

    # Password stored as Argon2id hash (never plaintext)
    user = db_session.scalars(select(User)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert OWNER_PASSWORD not in user.password_hash

    # Session stored as SHA-256 hash only
    sess = db_session.scalars(select(UserSession)).one()
    assert len(sess.token_hash) == 64

    # Duplicate owner initialization blocked
    dup = anon_client.post(
        "/api/v1/auth/initialize-owner",
        headers=SETUP_HEADERS,
        json={"email": "second@example.com", "password": OWNER_PASSWORD},
    )
    assert dup.status_code == 409


def test_login_logout_invalid_password_unknown_user_and_brute_force(
    anon_client: TestClient,
) -> None:
    _init_owner(anon_client)
    anon_client.cookies.clear()

    # Unknown account -> 401
    unknown = anon_client.post(
        "/api/v1/auth/login",
        json={"identifier": "nobody@example.com", "password": OWNER_PASSWORD},
    )
    assert unknown.status_code == 401

    # Valid login via email
    ok = anon_client.post(
        "/api/v1/auth/login",
        json={"identifier": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert ok.status_code == 200
    csrf = ok.json()["csrf_token"]
    assert anon_client.get("/api/v1/auth/me").status_code == 200

    # Logout without CSRF fails with 403
    assert anon_client.post("/api/v1/auth/logout").status_code == 403

    # Logout with CSRF revokes session
    lo = anon_client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert lo.status_code == 204
    assert anon_client.get("/api/v1/auth/me").status_code == 401

    # Brute-force protection triggers HTTP 429 after 5 failed attempts
    for _ in range(5):
        bad = anon_client.post(
            "/api/v1/auth/login",
            json={"identifier": OWNER_EMAIL, "password": "WrongPassword!999"},
        )
        assert bad.status_code == 401

    blocked = anon_client.post(
        "/api/v1/auth/login",
        json={"identifier": OWNER_EMAIL, "password": "WrongPassword!999"},
    )
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After")


def test_expired_and_revoked_sessions_rejected(
    anon_client: TestClient, db_session: Session
) -> None:
    _init_owner(anon_client)
    sess = db_session.scalars(select(UserSession)).one()

    # Expire session in DB
    sess.expires_at = utc_now() - timedelta(minutes=5)
    db_session.commit()
    assert anon_client.get("/api/v1/auth/me").status_code == 401
    assert anon_client.get("/api/v1/candidate-profile").status_code == 401

    # Restore expiry, then mark revoked
    sess.expires_at = utc_now() + timedelta(hours=1)
    sess.revoked_at = utc_now()
    db_session.commit()
    assert anon_client.get("/api/v1/auth/me").status_code == 401


def test_protected_apis_and_evidence_spoofing_protection(
    anon_client: TestClient, client: TestClient, db_session: Session
) -> None:
    # Unauthenticated calls rejected on all protected routes
    for method, path in (
        ("GET", "/api/v1/candidate-profile"),
        ("GET", "/api/v1/profile"),
        ("GET", "/api/v1/sources"),
        ("GET", "/api/v1/opportunities"),
        ("GET", "/api/v1/dashboard/summary"),
        ("GET", "/api/v1/monitor/status"),
        ("GET", "/api/v1/documents"),
        ("GET", "/api/v1/government-notices"),
        ("GET", "/api/v1/eligibility/evaluations"),
    ):
        assert anon_client.request(method, path).status_code == 401, f"{method} {path}"

    # Setup evidence row
    src = Source(
        name="Auth Evidence Source",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.UPSC,
        base_url="https://www.upsc.gov.in",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
    )
    db_session.add(src)
    db_session.flush()
    opp = Opportunity(
        source_id=src.id,
        external_id="upsc:auth:1",
        source_url="https://www.upsc.gov.in/n1.pdf",
        pipeline=PipelineType.GOVERNMENT,
        opportunity_type=OpportunityType.GOVT_RECRUITMENT,
        category=OpportunityCategory.UPSC,
        title="Auth Test Notice",
        organization="UPSC",
    )
    db_session.add(opp)
    db_session.flush()
    ev = RecruitmentFieldEvidence(
        opportunity_id=opp.id,
        field_name="vacancy_count",
        extracted_value_text="10",
        source_url=opp.source_url,
        page_number=1,
        evidence_text="Total vacancies: 10",
        extraction_method="pdf_text",
        evidence_hash="auth_ev_hash_" + str(uuid.uuid4()),
        verification_status=FieldVerificationStatus.UNVERIFIED,
    )
    db_session.add(ev)
    db_session.commit()

    # Unauthenticated verification rejected
    unauth_verify = anon_client.post(
        f"/api/v1/government-notices/{opp.id}/evidence/{ev.id}/verify",
        json={"new_status": "VERIFIED"},
    )
    assert unauth_verify.status_code == 401

    # Client-supplied reviewer_id rejected (extra="forbid")
    spoof = client.post(
        f"/api/v1/government-notices/{opp.id}/evidence/{ev.id}/verify",
        json={"new_status": "VERIFIED", "reviewer_id": "fake-admin"},
    )
    assert spoof.status_code == 422

    # Authenticated verification succeeds with reviewer derived from session
    me = client.get("/api/v1/auth/me").json()
    ok_verify = client.post(
        f"/api/v1/government-notices/{opp.id}/evidence/{ev.id}/verify",
        json={"new_status": "VERIFIED", "reviewer_notes": "Confirmed PDF"},
    )
    assert ok_verify.status_code == 200
    body = ok_verify.json()
    assert body["reviewer_id"] == me["id"]
    assert body["reviewer_is_authenticated"] is True

