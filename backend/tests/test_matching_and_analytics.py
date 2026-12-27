"""Milestone 7 tests: deterministic matching, history, recommendations, feedback, skill demand, funnel, deadlines, and assistant tools."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.analytics import (
    ApplicationStatusHistory,
    JobMatchHistory,
    RecommendationFeedback,
    RecommendationRecord,
)
from app.models.auth import User
from app.models.candidate import CandidateProfile, CandidateSkill
from app.models.enums import (
    ApplicationStatus,
    ApplicationType,
    DeadlineUrgency,
    EligibilityStatus,
    GeographicScope,
    OpportunityCategory,
    OpportunityType,
    PayStatus,
    PipelineType,
    RecommendationFeedbackType,
    RecommendationStatus,
    SourceType,
    WorkMode,
)
from app.models.opportunity import Opportunity
from app.models.source import Source
from app.models.tracking import Application
from app.services.assistant_tools import CareerToolRegistry
from app.services.deadline_intelligence_service import classify_urgency
from app.services.match_scoring_service import (
    DEFAULT_SCORING_WEIGHTS,
    MatchScoringService,
    validate_weights,
)


def _seed_source(db: Session, pipeline: PipelineType = PipelineType.PRIVATE, category: OpportunityCategory = OpportunityCategory.PRIVATE) -> Source:
    src = Source(
        name=f"M7Src-{uuid.uuid4().hex[:6]}",
        pipeline=pipeline,
        source_type=SourceType.PRIVATE_JOB_BOARD if pipeline == PipelineType.PRIVATE else SourceType.GOVERNMENT_PORTAL,
        category=category,
        connector_key="test",
        base_url="https://example.com/jobs",
    )
    db.add(src)
    db.flush()
    return src


def _seed_opp(
    db: Session,
    src: Source,
    *,
    title: str = "Python Backend Engineer",
    description: str | None = "Required:\n- Python, PostgreSQL, Docker\nPreferred:\n- Kubernetes\n2 years experience",
    pipeline: PipelineType = PipelineType.PRIVATE,
    pay_status: PayStatus = PayStatus.DISCLOSED,
    comp_min: Decimal | None = Decimal("800000"),
    comp_max: Decimal | None = Decimal("1200000"),
    geo: GeographicScope = GeographicScope.TAMIL_NADU,
    state: str | None = "Tamil Nadu",
    work_mode: WorkMode = WorkMode.HYBRID,
    deadline_days: int | None = 5,
    is_verified: bool = True,
) -> Opportunity:
    now = datetime.now(timezone.utc)
    opp = Opportunity(
        source_id=src.id,
        external_id=f"m7-{uuid.uuid4().hex[:8]}",
        source_url="https://example.com/job/1",
        pipeline=pipeline,
        opportunity_type=OpportunityType.DIRECT_JOB if pipeline == PipelineType.PRIVATE else OpportunityType.GOVT_RECRUITMENT,
        category=src.category,
        title=title,
        organization="Example Org",
        description_text=description,
        pay_status=pay_status,
        compensation_min_annual=comp_min,
        compensation_max_annual=comp_max,
        geographic_scope=geo,
        state=state,
        country="India",
        work_mode=work_mode,
        application_deadline_at=(now + timedelta(days=deadline_days)) if deadline_days is not None else None,
        is_verified=is_verified,
    )
    db.add(opp)
    db.commit()
    db.refresh(opp)
    return opp


def test_scoring_weights_and_determinism_and_unknowns(db_session: Session) -> None:
    assert sum(DEFAULT_SCORING_WEIGHTS.values()) == 100
    with pytest.raises(ValueError):
        validate_weights({"skill_relevance": 50})
    with pytest.raises(ValueError):
        bad = dict(DEFAULT_SCORING_WEIGHTS)
        bad["skill_relevance"] = 99
        validate_weights(bad)

    src = _seed_source(db_session)
    opp = _seed_opp(
        db_session,
        src,
        description="Required:\n- Python, SQL\nPreferred:\n- Docker\nB.E. Computer Science\n2 years experience",
    )
    prof = CandidateProfile(
        profile_key="default",
        degree="B.E.",
        specialization="Computer Science",
        total_experience_months=24,
        preferred_locations=["Tamil Nadu"],
        preferred_roles=["Backend Engineer"],
        min_compensation_annual=Decimal("600000"),
    )
    scorer = MatchScoringService()
    r1 = scorer.score(profile=prof, confirmed_skills={"Python", "SQL", "Docker"}, opportunity=opp, eligibility_status=EligibilityStatus.INELIGIBLE)
    r2 = scorer.score(profile=prof, confirmed_skills={"Python", "SQL", "Docker"}, opportunity=opp, eligibility_status=EligibilityStatus.INELIGIBLE)
    assert r1.total_score == r2.total_score
    assert r1.total_score is not None and r1.total_score >= Decimal("90.00")
    assert r1.coverage_pct == Decimal("100.00")
    assert r1.eligibility_status == EligibilityStatus.INELIGIBLE  # Relevance != Eligibility!

    # Unknown candidate/gov data marked UNKNOWN (never guessed as 0 or CTC)
    gov_src = _seed_source(db_session, PipelineType.GOVERNMENT, OpportunityCategory.TNPSC)
    gov_opp = _seed_opp(
        db_session,
        gov_src,
        title="TNPSC Officer",
        description=None,
        pipeline=PipelineType.GOVERNMENT,
        pay_status=PayStatus.PAY_NOT_DISCLOSED,
        comp_min=None,
        comp_max=None,
        geo=GeographicScope.UNKNOWN,
        state=None,
        work_mode=WorkMode.UNKNOWN,
    )
    blank_prof = CandidateProfile(profile_key="blank", preferred_locations=[], preferred_roles=[], min_compensation_annual=None)
    unk = scorer.score(profile=blank_prof, confirmed_skills=set(), opportunity=gov_opp)
    assert unk.total_score is None
    assert unk.coverage_pct == Decimal("0.00")
    assert unk.confidence == "INSUFFICIENT_DATA"
    assert "compensation_compatibility" in unk.unknown_factors


def test_deadline_urgency_boundaries() -> None:
    ref = date(2026, 12, 26)
    assert classify_urgency(date(2026, 12, 25), reference_date=ref) == DeadlineUrgency.EXPIRED
    assert classify_urgency(date(2026, 12, 26), reference_date=ref) == DeadlineUrgency.CRITICAL
    assert classify_urgency(date(2026, 12, 27), reference_date=ref) == DeadlineUrgency.CRITICAL
    assert classify_urgency(date(2026, 12, 29), reference_date=ref) == DeadlineUrgency.HIGH
    assert classify_urgency(date(2027, 1, 2), reference_date=ref) == DeadlineUrgency.MEDIUM
    assert classify_urgency(date(2027, 1, 5), reference_date=ref) == DeadlineUrgency.LOW


def test_matching_history_recommendations_feedback_and_isolation(client, db_session: Session) -> None:
    # Seed profile with confirmed skills
    client.put(
        "/api/v1/profile",
        json={
            "full_name": "Test Candidate",
            "degree": "B.E.",
            "specialization": "Computer Science",
            "preferred_locations": ["Tamil Nadu", "All India"],
            "preferred_roles": ["Backend Engineer"],
            "min_compensation_annual": 600000,
            "total_experience_months": 24,
            "skills": [
                {"name": "Python", "category": "Languages", "proficiency": "ADVANCED", "years_experience": 2},
                {"name": "PostgreSQL", "category": "Databases", "proficiency": "INTERMEDIATE", "years_experience": 1},
            ],
        },
    )

    src = _seed_source(db_session)
    o1 = _seed_opp(db_session, src, title="Python Backend Engineer", deadline_days=2)
    o2 = _seed_opp(db_session, src, title="Java Mobile Developer", description="Required:\n- Java, Kotlin", deadline_days=20)
    o3 = _seed_opp(db_session, src, title="Data Platform Engineer", description="Required:\n- Python, Kubernetes, Docker", deadline_days=10)

    # Calculate matches
    calc = client.post("/api/v1/matching/recalculate", json={"only_stale": False})
    assert calc.status_code == 200
    assert calc.json()["calculated"] == 3

    # Ranking: o1 (Python+Backend+Tamil Nadu) > o2 (Java+Kotlin)
    m_list = client.get("/api/v1/matching").json()
    assert m_list["total"] == 3
    ids_in_order = [it["opportunity_id"] for it in m_list["items"]]
    assert ids_in_order[0] == str(o1.id)

    # Recalculating stale-only skips fresh records
    skip = client.post("/api/v1/matching/recalculate", json={"only_stale": True})
    assert skip.json()["skipped_fresh"] == 3

    # Changing opportunity version triggers recalculation & history snapshot
    o1.current_version_number = 2
    db_session.commit()
    recalc = client.post("/api/v1/matching/recalculate", json={"only_stale": True})
    assert recalc.json()["calculated"] == 1
    hist = db_session.scalars(select(JobMatchHistory).where(JobMatchHistory.opportunity_id == o1.id)).all()
    assert len(hist) == 2

    # Recommendations generation & idempotency
    g1 = client.post("/api/v1/recommendations/generate")
    assert g1.status_code == 200
    assert g1.json()["created"] >= 1
    g2 = client.post("/api/v1/recommendations/generate")
    assert g2.json()["created"] == 0

    recs = client.get("/api/v1/recommendations").json()["items"]
    target_rec = recs[0]
    assert client.post(f"/api/v1/recommendations/{target_rec['id']}/view").json()["status"] == "VIEWED"

    # Feedback upsert is idempotent & NOT_INTERESTED auto-dismisses
    fb1 = client.post(f"/api/v1/recommendations/{target_rec['id']}/feedback", json={"feedback_type": "USEFUL", "comment": "Great"})
    assert fb1.status_code == 200
    fb2 = client.post(f"/api/v1/recommendations/{target_rec['id']}/feedback", json={"feedback_type": "NOT_INTERESTED", "comment": "Changed mind"})
    assert fb2.status_code == 200
    assert fb1.json()["id"] == fb2.json()["id"]
    assert client.get(f"/api/v1/recommendations/{target_rec['id']}").json()["status"] == "DISMISSED"

    # Skill demand analytics grounded in real records
    sd = client.get("/api/v1/analytics/skills").json()
    assert sd["sample_size"] == 3
    assert sd["insufficient_data"] is False
    skills_by_name = {s["skill"]: s for s in sd["top_skills"]}
    assert skills_by_name["Python"]["required_count"] == 2
    assert skills_by_name["Python"]["candidate_has_confirmed"] is True

    # Application analytics + real status transition history
    app_r = client.post(
        "/api/v1/applications",
        json={
            "organization": "Example Org",
            "title": "Python Backend Engineer",
            "application_type": "PRIVATE_JOB",
            "opportunity_id": str(o1.id),
        },
    )
    app_id = app_r.json()["id"]
    client.patch(f"/api/v1/applications/{app_id}", json={"status": "SUBMITTED"})
    funnel = client.get("/api/v1/analytics/applications/funnel").json()
    assert funnel["total_applications"] == 1
    assert funnel["transition_history_records"] == 2  # initial INTERESTED + SUBMITTED

    # Unified career dashboard endpoint
    dash = client.get("/api/v1/analytics/dashboard")
    assert dash.status_code == 200
    assert dash.json()["opportunity_intelligence"]["total_active_opportunities"] == 3

    # Deadline priorities respect real dates
    dp = client.get("/api/v1/analytics/deadlines").json()
    assert dp["counts_by_urgency"]["HIGH"] >= 1

    # Cross-user isolation on recommendations
    other = User(email="other_m7@example.com", username="other_m7", password_hash=hash_password("Pass!123456"), is_active=True)
    db_session.add(other)
    db_session.commit()
    other_rec = RecommendationRecord(
        user_id=other.id,
        rec_type="JOB_OPPORTUNITY",
        fingerprint=uuid.uuid4().hex * 2,
        title="Private Other Rec",
        description="desc",
        reason="reason",
    )
    db_session.add(other_rec)
    db_session.commit()
    assert client.get(f"/api/v1/recommendations/{other_rec.id}").status_code == 404
    assert client.post(f"/api/v1/recommendations/{other_rec.id}/dismiss").status_code == 404

    # M7 read-only tools work through CareerToolRegistry
    owner = db_session.scalars(select(User).where(User.email == "owner@example.com")).first()
    reg = CareerToolRegistry(db_session, owner)
    assert reg.run_tool("get_top_matches", {"limit": 3})["ok"] is True
    assert reg.run_tool("explain_opportunity_match", {"opportunity_id": str(o1.id)})["ok"] is True
    assert reg.run_tool("get_personalized_recommendations", {"limit": 3})["ok"] is True
    assert reg.run_tool("get_skill_demand_insights", {})["ok"] is True
    assert reg.run_tool("get_application_analytics", {})["ok"] is True
    assert reg.run_tool("get_deadline_priorities", {})["ok"] is True


def test_unauthenticated_m7_endpoints_rejected(anon_client) -> None:
    assert anon_client.get("/api/v1/matching").status_code == 401
    assert anon_client.get("/api/v1/recommendations").status_code == 401
    assert anon_client.get("/api/v1/analytics/dashboard").status_code == 401
    assert anon_client.get("/api/v1/analytics/skills").status_code == 401
    assert anon_client.get("/api/v1/analytics/deadlines").status_code == 401

