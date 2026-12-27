"""Tests for Application Link Verification Engine, SSRF/redirect guards,
and 4-tier Fresher Eligibility Confidence matching.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.collectors.base import RobotsDisallowedError
from app.collectors.http_client import SafeFetchResponse
from app.models.candidate import CandidateProfile
from app.models.enums import (
    EligibilityStatus,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    WorkMode,
)
from app.models.opportunity import Opportunity
from app.services.application_link_verifier import (
    classify_response_body,
    verify_application_link,
)
from app.services.match_scoring_service import compute_fresher_first_score


def test_classify_response_body_distinguishes_all_outcomes() -> None:
    # 404 -> APPLICATION_CLOSED
    st, _ = classify_response_body(
        http_status=404,
        body_text="",
        title="Software Engineer",
        organization="Acme",
        application_deadline_at=None,
        opportunity_status=OpportunityStatus.ACTIVE,
    )
    assert st == "APPLICATION_CLOSED"

    # Past deadline -> APPLICATION_CLOSED even on HTTP 200
    st, _ = classify_response_body(
        http_status=200,
        body_text="<html><body>Software Engineer Acme Apply Now</body></html>",
        title="Software Engineer",
        organization="Acme",
        application_deadline_at=datetime.now(timezone.utc) - timedelta(days=2),
        opportunity_status=OpportunityStatus.ACTIVE,
    )
    assert st == "APPLICATION_CLOSED"

    # Explicit closed wording on HTTP 200 -> APPLICATION_CLOSED
    st, _ = classify_response_body(
        http_status=200,
        body_text="<html><body>This position has been filled and is no longer accepting applications.</body></html>",
        title="Software Engineer",
        organization="Acme",
        application_deadline_at=None,
        opportunity_status=OpportunityStatus.ACTIVE,
    )
    assert st == "APPLICATION_CLOSED"

    # Generic SPA shell / soft 404 HTTP 200 without matching title -> HTTP_REACHABLE (NOT verified!)
    st, _ = classify_response_body(
        http_status=200,
        body_text="<html><body>Loading application...</body></html>",
        title="Python Data Engineer",
        organization="Acme",
        application_deadline_at=None,
        opportunity_status=OpportunityStatus.ACTIVE,
    )
    assert st == "HTTP_REACHABLE"

    # Matching title without explicit Apply button -> DESTINATION_VERIFIED
    st, _ = classify_response_body(
        http_status=200,
        body_text="<html><body><h1>Python Data Engineer</h1><p>Acme Corp</p></body></html>",
        title="Python Data Engineer",
        organization="Acme",
        application_deadline_at=None,
        opportunity_status=OpportunityStatus.ACTIVE,
    )
    assert st == "DESTINATION_VERIFIED"

    # Matching title + Apply Now -> APPLICATION_OPEN
    st, _ = classify_response_body(
        http_status=200,
        body_text="<html><body><h1>Python Data Engineer</h1><button>Apply Now</button></body></html>",
        title="Python Data Engineer",
        organization="Acme",
        application_deadline_at=None,
        opportunity_status=OpportunityStatus.ACTIVE,
    )
    assert st == "APPLICATION_OPEN"


@pytest.mark.asyncio
async def test_verify_application_link_blocks_ssrf_and_homepages() -> None:
    ssrf_res = await verify_application_link(
        application_url="http://169.254.169.254/latest/meta-data/",
        title="Cloud Engineer",
        organization="AWS",
    )
    assert ssrf_res.application_link_status == "VERIFICATION_UNAVAILABLE"
    assert ssrf_res.application_link_verification_method == "SSRF_BLOCKED"

    home_res = await verify_application_link(
        application_url="https://example.com/",
        title="Software Engineer",
        organization="Example",
    )
    assert home_res.application_link_status == "HOMEPAGE_REJECTED"
    assert home_res.application_url is None


@pytest.mark.asyncio
async def test_verify_application_link_redirect_to_homepage_and_robots() -> None:
    class _RedirectHomeClient:
        async def get(self, url, **kwargs):
            return SafeFetchResponse(
                url="https://example.com/",
                status_code=200,
                content=b"<html>Welcome</html>",
                text="<html>Welcome</html>",
                content_type="text/html",
                headers={},
            )

    res = await verify_application_link(
        application_url="https://example.com/jobs/expired-123",
        title="Graduate Engineer",
        organization="Example",
        http_client=_RedirectHomeClient(),
    )
    assert res.application_link_status == "HOMEPAGE_REJECTED"

    class _RobotsClient:
        async def get(self, url, **kwargs):
            raise RobotsDisallowedError("Disallowed by robots.txt")

    r2 = await verify_application_link(
        application_url="https://example.com/jobs/456",
        title="Graduate Engineer",
        organization="Example",
        http_client=_RobotsClient(),
    )
    assert r2.application_link_status == "VERIFICATION_UNAVAILABLE"
    assert r2.application_link_verification_method == "ROBOTS_SKIPPED"


def test_fresher_matching_caps_unknown_and_checks_grad_year() -> None:
    profile = CandidateProfile(
        degree="B.Tech",
        specialization="Computer Science",
        total_experience_months=0,
        expected_graduation_date=date(2026, 5, 1),
        preferred_locations=["All India"],
    )

    unknown_opp = Opportunity(
        title="Backend Developer",
        organization="Acme",
        department="Computer Science / IT",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        work_mode=WorkMode.REMOTE,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        status=OpportunityStatus.ACTIVE,
        source_url="https://acme.example/jobs/10",
        description_text="Looking for B.Tech Computer Science graduate with Python and SQL.",
        metadata_json={"experience_category": "UNKNOWN", "required_skills": ["python", "sql"]},
    )
    u_res = compute_fresher_first_score(
        profile=profile,
        confirmed_skills={"python", "sql"},
        opportunity=unknown_opp,
        eligibility_status=EligibilityStatus.UNKNOWN,
    )
    assert u_res["eligibility_confidence"] == "ELIGIBILITY_UNKNOWN"
    assert (u_res["score"] or 0) <= 60.0

    mismatch_opp = Opportunity(
        title="Graduate Engineer Trainee",
        organization="Acme",
        department="Computer Science / IT",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        work_mode=WorkMode.REMOTE,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        status=OpportunityStatus.ACTIVE,
        source_url="https://acme.example/jobs/11",
        metadata_json={
            "experience_category": "FRESHER_0Y",
            "is_fresher_friendly": True,
            "graduation_years": [2027],
            "required_skills": ["python"],
        },
    )
    m_res = compute_fresher_first_score(
        profile=profile,
        confirmed_skills={"python"},
        opportunity=mismatch_opp,
    )
    assert m_res["eligibility_confidence"] == "NOT_ELIGIBLE"
    assert m_res["eligibility_override"] is True
    assert (m_res["score"] or 0) <= 20.0

    confirmed_opp = Opportunity(
        title="Software Engineering Intern",
        organization="Acme",
        department="Computer Science / IT",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.INTERNSHIP,
        category=OpportunityCategory.PRIVATE,
        work_mode=WorkMode.REMOTE,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        status=OpportunityStatus.ACTIVE,
        source_url="https://acme.example/jobs/12",
        description_text="Hiring B.Tech Computer Science 2026 batch with Python and SQL.",
        metadata_json={
            "experience_category": "INTERNSHIP",
            "is_fresher_friendly": True,
            "is_internship": True,
            "graduation_years": [2026],
            "required_skills": ["python", "sql"],
        },
    )
    c_res = compute_fresher_first_score(
        profile=profile,
        confirmed_skills={"python", "sql"},
        opportunity=confirmed_opp,
    )
    assert c_res["eligibility_confidence"] == "CONFIRMED_ELIGIBLE"
    assert c_res["graduation_year_match"] is True
    assert (c_res["score"] or 0) >= 85.0
