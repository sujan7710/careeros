"""Tests for Fresher-First Expansion: experience classifier, application links,
new free portal collectors, fresher-first matching weights, API filters, and alerts.
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.collectors.private_jobs.arbeitnow import parse_arbeitnow_job
from app.collectors.private_jobs.himalayas import parse_himalayas_job
from app.collectors.private_jobs.remoteok import parse_remoteok_job
from app.models.candidate import CandidateProfile
from app.models.enums import (
    ConnectorType,
    EligibilityStatus,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    SourceReviewStatus,
    SourceType,
    WorkMode,
)
from app.models.opportunity import Opportunity
from app.models.source import Source
from app.services.application_links import (
    build_application_link_metadata,
    is_bare_homepage,
)
from app.services.department_classifier import (
    PRIMARY_DEPARTMENTS,
    classify_experience_detailed,
    classify_opportunity,
)
from app.services.match_scoring_service import (
    FRESHER_FIRST_WEIGHTS,
    compute_fresher_first_score,
)
from app.services.source_seed import (
    CURATED_JOB_PORTAL_SOURCES,
    VERIFIED_FREE_JOB_PORTAL_SOURCES,
    VERIFIED_PUBLIC_PRIVATE_SOURCES,
)


def test_experience_classifier_description_overrides_title() -> None:
    # Misleading title says "Associate", description requires 4+ years -> MUST NOT be fresher!
    res = classify_experience_detailed(
        title="Associate Software Engineer",
        description_text="Requirements: Minimum 4+ years of experience in Java and Spring Boot.",
    )
    assert res.experience_category == "EXPERIENCED_3PLUS"
    assert res.is_fresher_friendly is False
    assert res.min_years_required == 4.0


def test_experience_classifier_fresher_grad_year_and_internship_pay() -> None:
    get_role = classify_experience_detailed(
        title="Graduate Engineer Trainee — Mechanical",
        description_text="Hiring 2026 and 2027 batch B.Tech graduates. 0-1 years experience.",
    )
    assert get_role.experience_category in ("FRESHER_0Y", "ENTRY_0_1Y")
    assert get_role.is_fresher_friendly is True
    assert get_role.is_graduate_programme is True
    assert get_role.graduation_years == [2026, 2027]

    paid_intern = classify_experience_detailed(
        title="Data Science Intern",
        description_text="6-month paid internship with monthly stipend of ₹25,000 for 2026 batch.",
    )
    assert paid_intern.experience_category == "INTERNSHIP"
    assert paid_intern.is_internship is True
    assert paid_intern.internship_pay_status == "PAID"

    unpaid_intern = classify_experience_detailed(
        title="Research Intern",
        description_text="This is an unpaid internship with flexible hours.",
    )
    assert unpaid_intern.internship_pay_status == "UNPAID"

    unknown_intern = classify_experience_detailed(
        title="Software Engineering Intern",
        description_text="Work with backend engineers on distributed systems.",
    )
    assert unknown_intern.internship_pay_status == "UNKNOWN"


def test_new_departments_classify_cleanly() -> None:
    assert "Chemical Engineering" in PRIMARY_DEPARTMENTS
    assert "Aerospace Engineering" in PRIMARY_DEPARTMENTS
    assert "Biotechnology / Biomedical" in PRIMARY_DEPARTMENTS
    assert "Research / Education" in PRIMARY_DEPARTMENTS

    chem = classify_opportunity(title="Chemical Process Safety Engineer", location_text="Chennai, India")
    assert chem.primary_department == "Chemical Engineering"
    aero = classify_opportunity(title="Avionics Systems Engineer", location_text="Bengaluru, India")
    assert aero.primary_department == "Aerospace Engineering"
    bio = classify_opportunity(title="Bioinformatics Engineer", location_text="Hyderabad, India")
    assert bio.primary_department == "Biotechnology / Biomedical"


def test_application_links_reject_bare_homepage_and_label_honestly() -> None:
    assert is_bare_homepage("https://example.com/") is True
    assert is_bare_homepage("https://example.com/careers/job/123") is False

    # Bare homepage rejected -> Application Link Unavailable
    bad = build_application_link_metadata(
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        status=OpportunityStatus.ACTIVE,
        source_url="https://example.com/",
        metadata={"is_direct_employer": True},
    )
    assert bad["application_url"] is None
    assert bad["application_link_status"] == "HOMEPAGE_REJECTED"
    assert bad["application_button_label"] == "Application Link Unavailable"

    # Direct employer -> Apply on Company Website
    direct = build_application_link_metadata(
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        status=OpportunityStatus.ACTIVE,
        source_url="https://boards.greenhouse.io/acme/jobs/42",
        metadata={"is_direct_employer": True},
    )
    assert direct["application_button_label"] == "Apply on Company Website"

    # Attribution-bound portal -> Apply on Job Portal & preserves canonical URL
    portal = build_application_link_metadata(
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        status=OpportunityStatus.ACTIVE,
        source_url="https://himalayas.app/companies/acme/jobs/dev?utm_source=api",
        metadata={
            "preserve_canonical_url": True,
            "application_url": "https://acme.com/apply/dev",
        },
    )
    assert portal["application_url"] == "https://himalayas.app/companies/acme/jobs/dev?utm_source=api"
    assert portal["application_button_label"] == "Apply on Job Portal"

    # Government -> Apply Through Official Notification
    gov = build_application_link_metadata(
        pipeline=PipelineType.GOVERNMENT,
        opportunity_type=OpportunityType.GOVT_RECRUITMENT,
        status=OpportunityStatus.ACTIVE,
        source_url="https://sbi.bank.in/web/careers/current-openings",
    )
    assert gov["application_button_label"] == "Apply Through Official Notification"

    # Closed -> Application Closed
    closed = build_application_link_metadata(
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        status=OpportunityStatus.EXPIRED,
        source_url="https://boards.greenhouse.io/acme/jobs/42",
    )
    assert closed["application_button_label"] == "Application Closed"
    assert closed["application_link_status"] == "CLOSED"


def test_new_free_portal_parsers_preserve_attribution() -> None:
    him = parse_himalayas_job(
        {
            "title": "Junior Python Developer",
            "companyName": "Acme Remote",
            "locationRestrictions": ["India"],
            "employmentType": "Full Time",
            "seniority": ["Entry-level"],
            "applicationLink": "https://himalayas.app/companies/acme/jobs/jr-py?utm_source=api",
            "guid": "https://himalayas.app/companies/acme/jobs/jr-py",
            "minSalary": 800000,
            "maxSalary": 1000000,
            "currency": "INR",
            "pubDate": 1798000000,
            "expiryDate": 1803000000,
        }
    )
    assert him.external_id.startswith("himalayas:")
    assert him.metadata_json["preserve_canonical_url"] is True
    assert him.pay_status == PayStatus.DISCLOSED
    assert him.application_deadline_at is not None

    arb = parse_arbeitnow_job(
        {
            "slug": "graduate-data-analyst-berlin-1",
            "company_name": "Data GmbH",
            "title": "Graduate Data Analyst",
            "remote": True,
            "url": "https://www.arbeitnow.com/jobs/data-gmbh/graduate-data-analyst-berlin-1",
            "location": "Berlin",
            "tags": ["Data"],
            "job_types": ["Full Time"],
            "created_at": 1798000000,
        }
    )
    assert arb.external_id.startswith("arbeitnow:")
    assert arb.work_mode == WorkMode.REMOTE
    assert arb.metadata_json["preserve_canonical_url"] is True

    rok = parse_remoteok_job(
        {
            "id": "999001",
            "company": "Cloud Inc",
            "position": "Entry Level DevOps Engineer",
            "location": "Worldwide",
            "url": "https://remoteOK.com/remote-jobs/entry-devops-999001",
            "tags": ["devops"],
            "date": "2026-12-26T01:40:21+00:00",
            "salary_min": 0,
            "salary_max": 0,
        }
    )
    assert rok.external_id == "remoteok:999001"
    assert rok.pay_status == PayStatus.PAY_NOT_DISCLOSED
    assert rok.metadata_json["attribution"] == "Remote OK (https://remoteok.com)"


def test_fresher_first_weights_and_eligibility_override() -> None:
    assert sum(FRESHER_FIRST_WEIGHTS.values()) == 100
    assert FRESHER_FIRST_WEIGHTS["fresher_eligibility"] == 25
    assert FRESHER_FIRST_WEIGHTS["skill_relevance"] == 20
    assert FRESHER_FIRST_WEIGHTS["source_reliability"] == 5

    profile = CandidateProfile(
        degree="B.Tech",
        specialization="Computer Science",
        total_experience_months=0,
        preferred_locations=["All India"],
    )
    fresher_opp = Opportunity(
        title="Software Engineer Trainee",
        organization="Acme",
        department="Computer Science / IT",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        work_mode=WorkMode.REMOTE,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        status=OpportunityStatus.ACTIVE,
        source_url="https://acme.example/jobs/1",
        metadata_json={
            "experience_category": "FRESHER_0Y",
            "is_fresher_friendly": True,
            "is_direct_employer": True,
            "required_skills": ["python", "sql"],
        },
    )
    senior_opp = Opportunity(
        title="Associate Staff Engineer",
        organization="Acme",
        department="Computer Science / IT",
        pipeline=PipelineType.PRIVATE,
        opportunity_type=OpportunityType.DIRECT_JOB,
        category=OpportunityCategory.PRIVATE,
        work_mode=WorkMode.REMOTE,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        status=OpportunityStatus.ACTIVE,
        source_url="https://acme.example/jobs/2",
        metadata_json={
            "experience_category": "EXPERIENCED_3PLUS",
            "min_years_required": 5.0,
            "is_fresher_friendly": False,
            "is_direct_employer": True,
            "required_skills": ["python", "sql"],
        },
    )
    s_fresher = compute_fresher_first_score(
        profile=profile,
        confirmed_skills={"python", "sql"},
        opportunity=fresher_opp,
        eligibility_status=EligibilityStatus.ELIGIBLE,
    )
    s_senior = compute_fresher_first_score(
        profile=profile,
        confirmed_skills={"python", "sql"},
        opportunity=senior_opp,
        eligibility_status=EligibilityStatus.UNKNOWN,
    )
    assert s_fresher["eligibility_override"] is False
    assert s_senior["eligibility_override"] is True
    assert (s_fresher["score"] or 0) > (s_senior["score"] or 0)


def test_source_seed_keeps_blocked_indian_portals_disabled() -> None:
    by_name = {s.name: s for s in CURATED_JOB_PORTAL_SOURCES}
    for portal in ("Internshala", "Unstop", "LinkedIn Jobs", "Naukri.com", "Indeed India"):
        assert portal in by_name
        assert by_name[portal].is_active is False
        assert by_name[portal].review_status == SourceReviewStatus.DISABLED
        assert by_name[portal].connector_type == ConnectorType.MANUAL_LINK_ONLY

    free_names = {s.name for s in VERIFIED_FREE_JOB_PORTAL_SOURCES}
    assert "Himalayas Remote Jobs API" in free_names
    assert "Arbeitnow Job Board API" in free_names
    assert "RemoteOK Remote Jobs API" in free_names

    company_names = {s.name for s in VERIFIED_PUBLIC_PRIVATE_SOURCES}
    for expected in (
        "Ashby — sarvam",
        "Greenhouse — zscaler",
        "Greenhouse — razorpay",
        "SmartRecruiters — Sutherland (India)",
        "SmartRecruiters — Freshworks (India)",
    ):
        assert expected in company_names

