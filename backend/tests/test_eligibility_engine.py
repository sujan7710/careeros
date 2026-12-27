"""Comprehensive deterministic tests for EligibilityEvaluationService, profile versioning, and evidence verification."""

from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.candidate import CandidateProfile
from app.models.eligibility import (
    CandidateProfileVersion,
    EligibilityEvaluation,
    EvidenceVerificationAction,
)
from app.models.enums import (
    ConnectorType,
    EligibilityRuleType,
    EligibilityStatus,
    FieldVerificationStatus,
    OpportunityCategory,
    OpportunityType,
    PipelineType,
    SourceReviewStatus,
    SourceType,
)
from app.models.government_intelligence import RecruitmentFieldEvidence, RecruitmentPost
from app.models.opportunity import EligibilityRule, Opportunity
from app.models.source import Source
from app.schemas.eligibility import ResolveConflictRequest, VerifyEvidenceRequest
from app.services.eligibility_evaluation_service import (
    CheckResultDraft,
    EligibilityEvaluationService,
    aggregate_overall_status,
    compute_age_on_date,
)
from app.services.evidence_verification_service import EvidenceVerificationService


def _setup_notice_and_post(
    db: Session,
    *,
    min_age: int | None = 21,
    max_age: int | None = 30,
    age_cutoff: date | None = date(2027, 1, 1),
    relaxations: dict | None = None,
    req_degree: str | None = "B.E.",
    req_spec: str | None = "Computer Science",
    nationality: str | None = "Indian",
    domicile: str | None = None,
    deadline: datetime | None = datetime(2027, 2, 1, tzinfo=timezone.utc),
    evidence_status: FieldVerificationStatus = FieldVerificationStatus.VERIFIED,
) -> tuple[Opportunity, RecruitmentPost, list[RecruitmentFieldEvidence]]:
    src = Source(
        name="TNPSC Elig Source",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.TNPSC,
        base_url="https://tnpsc.gov.in",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
    )
    db.add(src)
    db.flush()

    opp = Opportunity(
        source_id=src.id,
        external_id="tnpsc:elig:01",
        source_url="https://tnpsc.gov.in/elig.pdf",
        pipeline=PipelineType.GOVERNMENT,
        opportunity_type=OpportunityType.GOVT_RECRUITMENT,
        category=OpportunityCategory.TNPSC,
        title="Assistant Engineer Exam",
        organization="TNPSC",
        application_deadline_at=deadline,
    )
    db.add(opp)
    db.flush()

    post = RecruitmentPost(
        opportunity_id=opp.id,
        post_name="Assistant Engineer (CS)",
        min_age=min_age,
        max_age=max_age,
        age_cutoff_date=age_cutoff,
        age_relaxations_json=relaxations or {},
        required_degree=req_degree,
        required_specialization=req_spec,
        nationality_requirement=nationality,
        domicile_requirement=domicile,
    )
    db.add(post)
    db.flush()

    ev_age = RecruitmentFieldEvidence(
        opportunity_id=opp.id,
        recruitment_post_id=post.id,
        field_name="age_limit",
        extracted_value_text=f"{min_age}-{max_age}",
        source_url=opp.source_url,
        page_number=2,
        evidence_text=f"Age limit {min_age} to {max_age} years as on {age_cutoff}",
        extraction_method="pdf_text",
        evidence_hash="h_age_" + str(opp.id),
        verification_status=evidence_status,
    )
    ev_qual = RecruitmentFieldEvidence(
        opportunity_id=opp.id,
        recruitment_post_id=post.id,
        field_name="required_degree",
        extracted_value_text=req_degree,
        source_url=opp.source_url,
        page_number=3,
        evidence_text=f"Degree: {req_degree} in {req_spec}",
        extraction_method="pdf_text",
        evidence_hash="h_qual_" + str(opp.id),
        verification_status=evidence_status,
    )
    ev_nat = RecruitmentFieldEvidence(
        opportunity_id=opp.id,
        recruitment_post_id=post.id,
        field_name="nationality_requirement",
        extracted_value_text=nationality,
        source_url=opp.source_url,
        page_number=1,
        evidence_text=f"Nationality: {nationality}",
        extraction_method="pdf_text",
        evidence_hash="h_nat_" + str(opp.id),
        verification_status=evidence_status,
    )
    db.add_all([ev_age, ev_qual, ev_nat])
    db.commit()
    return opp, post, [ev_age, ev_qual, ev_nat]


def _set_profile(db: Session, **kwargs) -> CandidateProfile:
    p = CandidateProfile(profile_key="default", profile_version=1, **kwargs)
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def test_age_birthday_boundary_cases() -> None:
    cutoff = date(2027, 1, 1)
    assert compute_age_on_date(date(1997, 1, 1), cutoff) == 30   # exact 30th birthday
    assert compute_age_on_date(date(1997, 1, 2), cutoff) == 29   # 1 day before 30th
    assert compute_age_on_date(date(1996, 12, 31), cutoff) == 30 # 1 day after 30th
    assert compute_age_on_date(date(2006, 1, 2), cutoff) == 20   # 1 day before 21st


def test_overall_status_aggregation_rules() -> None:
    # INELIGIBLE overrides UNKNOWN
    assert (
        aggregate_overall_status(
            [
                CheckResultDraft("age", EligibilityStatus.INELIGIBLE, "too old"),
                CheckResultDraft("qualification", EligibilityStatus.UNKNOWN, "missing"),
            ]
        )
        == EligibilityStatus.INELIGIBLE
    )
    # Missing mandatory check can never be ELIGIBLE
    assert (
        aggregate_overall_status(
            [
                CheckResultDraft("age", EligibilityStatus.ELIGIBLE, "ok"),
                CheckResultDraft("qualification", EligibilityStatus.UNKNOWN, "missing"),
            ]
        )
        == EligibilityStatus.UNKNOWN
    )
    # NEEDS_REVIEW beats UNKNOWN
    assert (
        aggregate_overall_status(
            [
                CheckResultDraft("age", EligibilityStatus.NEEDS_REVIEW, "conflict"),
                CheckResultDraft("qualification", EligibilityStatus.UNKNOWN, "missing"),
            ]
        )
        == EligibilityStatus.NEEDS_REVIEW
    )
    # All mandatory ELIGIBLE -> ELIGIBLE
    assert (
        aggregate_overall_status(
            [
                CheckResultDraft("age", EligibilityStatus.ELIGIBLE, "ok"),
                CheckResultDraft("qualification", EligibilityStatus.ELIGIBLE, "ok"),
            ]
        )
        == EligibilityStatus.ELIGIBLE
    )


def test_category_age_relaxation_and_missing_category(db_session: Session) -> None:
    opp, post, _ = _setup_notice_and_post(
        db_session,
        max_age=30,
        age_cutoff=date(2027, 1, 1),
        relaxations={"OBC": "+3 years", "SC": "+5 years"},
    )
    # Candidate is 32 on cutoff date — exceeds base max 30
    profile = _set_profile(
        db_session,
        date_of_birth=date(1994, 6, 1),
        category=None,
        degree="B.E.",
        specialization="Computer Science",
        graduation_date=date(2016, 5, 1),
        nationality="Indian",
    )
    svc = EligibilityEvaluationService(db_session)

    # Missing category -> UNKNOWN (never assumes relaxation or general!)
    res1 = svc.evaluate(opportunity_id=opp.id, recruitment_post_id=post.id)
    age_chk1 = [c for c in res1.checks if c.field_name == "age"][0]
    assert age_chk1.status == EligibilityStatus.UNKNOWN
    assert res1.overall_status == EligibilityStatus.UNKNOWN

    # Set category=OBC (+3 -> max 33) -> ELIGIBLE
    profile.category = "OBC"
    db_session.commit()
    res2 = svc.evaluate(opportunity_id=opp.id, recruitment_post_id=post.id)
    age_chk2 = [c for c in res2.checks if c.field_name == "age"][0]
    assert age_chk2.status == EligibilityStatus.ELIGIBLE
    assert res2.overall_status == EligibilityStatus.ELIGIBLE


def test_missing_dob_and_missing_cutoff_return_unknown(db_session: Session) -> None:
    opp, post, _ = _setup_notice_and_post(db_session, age_cutoff=date(2027, 1, 1))
    _set_profile(
        db_session,
        date_of_birth=None,
        degree="B.E.",
        specialization="Computer Science",
        graduation_date=date(2025, 5, 1),
        nationality="Indian",
    )
    svc = EligibilityEvaluationService(db_session)
    res_no_dob = svc.evaluate(opportunity_id=opp.id, recruitment_post_id=post.id)
    assert [c for c in res_no_dob.checks if c.field_name == "age"][0].status == EligibilityStatus.UNKNOWN
    assert res_no_dob.overall_status == EligibilityStatus.UNKNOWN

    post.age_cutoff_date = None
    db_session.commit()
    res_no_cutoff = svc.evaluate(opportunity_id=opp.id, recruitment_post_id=post.id)
    assert [c for c in res_no_cutoff.checks if c.field_name == "age"][0].status == EligibilityStatus.UNKNOWN


def test_degree_equivalence_specialization_and_expected_graduation(db_session: Session) -> None:
    opp, post, _ = _setup_notice_and_post(
        db_session,
        req_degree="B.E.",
        req_spec="Computer Science",
        deadline=datetime(2027, 2, 1, tzinfo=timezone.utc),
    )
    # Candidate has B.Tech (NOT assumed equivalent to B.E.!), IT mismatch, and expected graduation AFTER deadline
    _set_profile(
        db_session,
        date_of_birth=date(2004, 1, 1),
        degree="B.Tech",
        specialization="Information Technology",
        graduation_date=None,
        expected_graduation_date=date(2027, 6, 15),
        nationality="Indian",
    )
    res = EligibilityEvaluationService(db_session).evaluate(
        opportunity_id=opp.id, recruitment_post_id=post.id
    )
    by_field = {c.field_name: c.status for c in res.checks}
    assert by_field["qualification"] == EligibilityStatus.INELIGIBLE
    assert by_field["specialization"] == EligibilityStatus.INELIGIBLE
    assert by_field["degree_completion"] == EligibilityStatus.INELIGIBLE
    assert res.overall_status == EligibilityStatus.INELIGIBLE


def test_cgpa_percentage_domicile_experience_and_certificates(db_session: Session) -> None:
    opp, post, _ = _setup_notice_and_post(db_session, domicile="Tamil Nadu")
    db_session.add_all(
        [
            EligibilityRule(
                opportunity_id=opp.id,
                rule_type=EligibilityRuleType.CGPA_MIN,
                field_name="cgpa",
                value_json={"min_cgpa": 7.5},
                description="Minimum 7.5 CGPA",
                is_mandatory=True,
            ),
            EligibilityRule(
                opportunity_id=opp.id,
                rule_type=EligibilityRuleType.CGPA_MIN,
                field_name="percentage",
                value_json={"min_percentage": 70},
                description="Minimum 70%",
                is_mandatory=True,
            ),
            EligibilityRule(
                opportunity_id=opp.id,
                rule_type=EligibilityRuleType.EXPERIENCE,
                field_name="experience",
                value_json={"min_months": 12},
                description="Minimum 12 months experience",
                is_mandatory=True,
            ),
            EligibilityRule(
                opportunity_id=opp.id,
                rule_type=EligibilityRuleType.SKILL,
                field_name="certificate",
                value_json={"certificate": "GATE CS"},
                description="Valid GATE CS certificate",
                is_mandatory=True,
            ),
        ]
    )
    _set_profile(
        db_session,
        date_of_birth=date(2000, 1, 1),
        nationality="Indian",
        state_of_domicile="Tamil Nadu",
        degree="B.E.",
        specialization="Computer Science",
        graduation_date=date(2022, 6, 1),
        cgpa=Decimal("8.20"),
        percentage=Decimal("78.50"),
        total_experience_months=24,
        certificates=["GATE CS"],
    )
    res = EligibilityEvaluationService(db_session).evaluate(
        opportunity_id=opp.id, recruitment_post_id=post.id
    )
    assert res.overall_status == EligibilityStatus.ELIGIBLE


def test_unverified_and_conflicting_evidence_block_eligible_and_resolve_with_audit(
    client: TestClient, db_session: Session
) -> None:
    opp, post, evs = _setup_notice_and_post(
        db_session, evidence_status=FieldVerificationStatus.UNVERIFIED
    )
    _set_profile(
        db_session,
        date_of_birth=date(2000, 1, 1),
        nationality="Indian",
        degree="B.E.",
        specialization="Computer Science",
        graduation_date=date(2022, 6, 1),
    )

    # Unverified critical requirements -> NEEDS_REVIEW (never ELIGIBLE!)
    eval_unv = EligibilityEvaluationService(db_session).evaluate(
        opportunity_id=opp.id, recruitment_post_id=post.id
    )
    assert eval_unv.overall_status == EligibilityStatus.NEEDS_REVIEW

    # Add conflicting age_limit sibling evidence
    ev_age_orig = evs[0]
    ev_age_orig.verification_status = FieldVerificationStatus.CONFLICTING
    ev_age_alt = RecruitmentFieldEvidence(
        opportunity_id=opp.id,
        recruitment_post_id=post.id,
        field_name="age_limit",
        extracted_value_text="21-35",
        source_url="https://tnpsc.gov.in/corrigendum.pdf",
        page_number=1,
        evidence_text="Revised age limit 21 to 35 years",
        extraction_method="pdf_text",
        evidence_hash="h_age_alt",
        verification_status=FieldVerificationStatus.CONFLICTING,
    )
    db_session.add(ev_age_alt)
    db_session.commit()
    db_session.refresh(ev_age_alt)

    # Resolve conflict explicitly via API (authenticated session derives reviewer!)
    resolve_res = client.post(
        f"/api/v1/government-notices/{opp.id}/evidence/{ev_age_alt.id}/resolve-conflict",
        json={
            "resolution_explanation": "Confirmed revised age limit from official corrigendum PDF.",
        },
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["new_status"] == "VERIFIED"
    assert resolve_res.json()["reviewer_is_authenticated"] is True
    assert str(ev_age_orig.id) in resolve_res.json()["superseded_evidence_ids_json"]

    # Both evidence rows still preserved in DB
    all_age_ev = db_session.scalars(
        select(RecruitmentFieldEvidence).where(
            RecruitmentFieldEvidence.opportunity_id == opp.id,
            RecruitmentFieldEvidence.field_name == "age_limit",
        )
    ).all()
    assert len(all_age_ev) == 2

    # Verify remaining evidence rows via API
    for ev in evs[1:]:
        v_res = client.post(
            f"/api/v1/government-notices/{opp.id}/evidence/{ev.id}/verify",
            json={"new_status": "VERIFIED"},
        )
        assert v_res.status_code == 200
        assert v_res.json()["reviewer_is_authenticated"] is True

    # Audit events & verification actions recorded
    assert len(db_session.scalars(select(EvidenceVerificationAction)).all()) == 3
    assert len(db_session.scalars(select(AuditEvent)).all()) >= 3

    # Re-evaluate -> now ELIGIBLE, and historical NEEDS_REVIEW evaluation stays preserved!
    eval_final = client.post(
        "/api/v1/eligibility/evaluate",
        json={"opportunity_id": str(opp.id), "recruitment_post_id": str(post.id)},
    )
    assert eval_final.status_code == 200
    assert eval_final.json()["overall_status"] == "ELIGIBLE"

    hist = client.get(f"/api/v1/eligibility/posts/{post.id}").json()
    assert hist["total"] == 2
    assert {item["overall_status"] for item in hist["items"]} == {"NEEDS_REVIEW", "ELIGIBLE"}


def test_candidate_profile_patch_and_version_preservation(client: TestClient, db_session: Session) -> None:
    g1 = client.get("/api/v1/candidate-profile")
    assert g1.status_code == 200
    assert g1.json()["profile_version"] == 1
    assert g1.json()["category"] is None
    assert g1.json()["state_of_domicile"] is None

    p1 = client.patch(
        "/api/v1/candidate-profile",
        json={"date_of_birth": "2003-04-10", "state_of_domicile": "Tamil Nadu", "degree": "B.E."},
    )
    assert p1.status_code == 200
    assert p1.json()["profile_version"] == 2

    versions = db_session.scalars(
        select(CandidateProfileVersion).order_by(CandidateProfileVersion.version_number.asc())
    ).all()
    assert len(versions) == 2
    assert versions[0].snapshot_json["date_of_birth"] is None
    assert versions[1].snapshot_json["date_of_birth"] == "2003-04-10"

