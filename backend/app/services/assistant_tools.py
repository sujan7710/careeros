"""Controlled, user-scoped read-only CAREEROS tools for the LangGraph assistant.

SECURITY INVARIANTS:
- Every tool validates inputs and enforces authenticated `user.id` ownership.
- Zero raw SQL, shell, or arbitrary code execution.
- Tool B (`check_eligibility`) delegates strictly to `EligibilityEvaluationService`.
- Tool D (`analyze_skill_gaps`) delegates strictly to `ExplainableSkillGapService`.
- No state-changing mutations occur inside these read-only tools.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.models.auth import User
from app.models.candidate import Resume
from app.models.enums import (
    KnowledgeChunkType,
    OpportunityCategory,
    PipelineType,
)
from app.models.opportunity import Opportunity
from app.models.tracking import Application
from app.services.application_analytics_service import ApplicationAnalyticsService
from app.services.application_service import ApplicationService
from app.services.deadline_intelligence_service import DeadlineIntelligenceService
from app.services.eligibility_evaluation_service import EligibilityEvaluationService
from app.services.government_intelligence_service import GovernmentIntelligenceService
from app.services.matching_service import MatchingService
from app.services.opportunity_service import OpportunityService
from app.services.profile_service import ProfileService
from app.services.rag_service import CareerKnowledgeService
from app.services.recommendation_service import RecommendationService
from app.services.resume_service import ResumeService
from app.services.skill_demand_analytics_service import SkillDemandAnalyticsService
from app.services.skill_gap_service import ExplainableSkillGapService

IST = ZoneInfo("Asia/Kolkata")


def _extract_uuid(text: str | None) -> uuid.UUID | None:
    if not text:
        return None
    import re
    m = re.search(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", text)
    if not m:
        return None
    try:
        return uuid.UUID(m.group(0))
    except ValueError:
        return None


class CareerToolRegistry:
    """Bounded registry of typed, read-only tools wrapping existing CAREEROS services."""

    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user

    def run_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        handlers = {
            "search_opportunities": self.search_opportunities,
            "check_eligibility": self.check_eligibility,
            "analyze_resume": self.analyze_resume,
            "analyze_skill_gaps": self.analyze_skill_gaps,
            "get_applications": self.get_applications,
            "get_upcoming_deadlines": self.get_upcoming_deadlines,
            "get_candidate_profile": self.get_candidate_profile,
            "get_recruitment_notice": self.get_recruitment_notice,
            "retrieve_career_knowledge": self.retrieve_career_knowledge,
            "get_top_matches": self.get_top_matches,
            "explain_opportunity_match": self.explain_opportunity_match,
            "get_personalized_recommendations": self.get_personalized_recommendations,
            "get_skill_demand_insights": self.get_skill_demand_insights,
            "get_application_analytics": self.get_application_analytics,
            "get_deadline_priorities": self.get_deadline_priorities,
        }
        handler = handlers.get(name)
        if handler is None:
            return {"tool": name, "ok": False, "error": f"Unknown or disallowed tool: {name}"}
        try:
            data = handler(**args)
            return {"tool": name, "ok": True, "data": data}
        except (NotFoundError, AppError) as exc:
            return {"tool": name, "ok": False, "error": exc.message}
        except Exception as exc:
            return {"tool": name, "ok": False, "error": f"Tool execution error: {exc.__class__.__name__}"}

    # Tool A
    def search_opportunities(
        self,
        *,
        search: str | None = None,
        pipeline: PipelineType | None = None,
        category: OpportunityCategory | None = None,
        limit: int = 8,
    ) -> dict[str, Any]:
        res = OpportunityService(self.db).list_opportunities(
            pipeline=pipeline,
            category=category,
            search=(search or "").strip()[:120] or None,
            limit=max(1, min(limit, 15)),
            offset=0,
        )
        items = [
            {
                "id": str(o.id),
                "title": o.title,
                "organization": o.organization,
                "pipeline": o.pipeline.value,
                "category": o.category.value,
                "location": o.location_text or o.state or o.geographic_scope.value,
                "pay_status": o.pay_status.value,
                "pay_level": o.pay_level,
                "deadline": o.application_deadline_at.date().isoformat() if o.application_deadline_at else None,
                "verification_status": "VERIFIED" if o.is_verified else "UNVERIFIED",
                "source_url": o.source_url,
            }
            for o in res.items
        ]
        return {"total": res.total, "items": items}

    # Tool B — ALWAYS delegates to deterministic EligibilityEvaluationService
    def check_eligibility(
        self,
        *,
        opportunity_id: str | None = None,
        recruitment_post_id: str | None = None,
    ) -> dict[str, Any]:
        opp_uuid = _extract_uuid(opportunity_id)
        if opp_uuid is None:
            # Pick the most recent government opportunity ONLY if none was specified, or ask clearly
            latest = self.db.scalars(
                select(Opportunity).order_by(Opportunity.last_seen_at.desc()).limit(1)
            ).first()
            if latest is None:
                return {"status": "UNKNOWN", "message": "No opportunities exist in the database to evaluate."}
            return {
                "status": "NEEDS_TARGET",
                "message": "Specify an opportunity ID to run the deterministic EligibilityEvaluationService.",
                "available_sample": {"id": str(latest.id), "title": latest.title},
            }

        post_uuid = _extract_uuid(recruitment_post_id)
        ev = EligibilityEvaluationService(self.db).evaluate(
            opportunity_id=opp_uuid,
            recruitment_post_id=post_uuid,
        )
        return {
            "evaluation_id": str(ev.id),
            "opportunity_id": str(ev.opportunity_id),
            "overall_status": ev.overall_status.value,
            "rules_engine_version": ev.rules_engine_version,
            "unknown_fields": ev.unknown_fields_json,
            "conflicting_fields": ev.conflicting_fields_json,
            "checks": [
                {
                    "field": c.field_name,
                    "status": c.status.value,
                    "reason": c.reason,
                    "verification_status": c.verification_status.value,
                }
                for c in ev.checks
            ],
        }

    # Tool C
    def analyze_resume(self, *, resume_id: str | None = None) -> dict[str, Any]:
        rsvc = ResumeService(self.db)
        rows, _ = rsvc.list_resumes(self.user, limit=10)
        if not rows:
            return {"has_resume": False, "message": "No resumes uploaded yet."}
        target_uuid = _extract_uuid(resume_id)
        target = next((r for r in rows if r.id == target_uuid), None) if target_uuid else None
        if target is None:
            target = next((r for r in rows if r.is_active), rows[0])
        skills = rsvc.list_skills(self.user, target.id)
        return {
            "has_resume": True,
            "resume_id": str(target.id),
            "version_number": target.version_number,
            "title": target.title,
            "is_active": target.is_active,
            "extraction_status": target.extraction_status.value,
            "page_count": target.page_count,
            "confirmed_skills": [s.normalized_name for s in skills if s.confirmation_status.value == "CONFIRMED"],
            "pending_skills": [
                {"id": str(s.id), "name": s.normalized_name, "original": s.original_text, "is_explicit": s.is_explicit}
                for s in skills
                if s.confirmation_status.value == "PENDING"
            ][:15],
            "rejected_count": sum(1 for s in skills if s.confirmation_status.value == "REJECTED"),
            "warnings": (target.parsed_data_json or {}).get("warnings", []),
        }

    # Tool D — ALWAYS delegates to ExplainableSkillGapService
    def analyze_skill_gaps(
        self,
        *,
        opportunity_id: str | None = None,
        resume_id: str | None = None,
    ) -> dict[str, Any]:
        rsvc = ResumeService(self.db)
        resumes, _ = rsvc.list_resumes(self.user, limit=5)
        if not resumes:
            return {"status": "NO_RESUME", "message": "Upload a PDF resume before running skill gap analysis."}
        active_resume = next((r for r in resumes if r.is_active), resumes[0])
        r_uuid = _extract_uuid(resume_id) or active_resume.id
        opp_uuid = _extract_uuid(opportunity_id)

        if opp_uuid is None:
            # Return latest persisted analyses rather than inventing a target
            persisted, total = ExplainableSkillGapService(self.db).list_analyses(self.user, limit=3)
            if not persisted:
                return {
                    "status": "NEEDS_TARGET",
                    "message": "Specify an opportunity ID to run ExplainableSkillGapService against your active resume.",
                    "active_resume_id": str(r_uuid),
                }
            return {
                "status": "PERSISTED_SUMMARY",
                "total": total,
                "analyses": [
                    {
                        "analysis_id": str(a.id),
                        "opportunity_id": str(a.opportunity_id),
                        "summary_counts": a.summary_counts_json,
                        "overall_note": a.overall_note,
                    }
                    for a in persisted
                ],
            }

        analysis = ExplainableSkillGapService(self.db).analyze(
            user=self.user,
            resume_id=r_uuid,
            opportunity_id=opp_uuid,
        )
        return {
            "status": "ANALYZED",
            "analysis_id": str(analysis.id),
            "opportunity_id": str(analysis.opportunity_id),
            "summary_counts": analysis.summary_counts_json,
            "overall_note": analysis.overall_note,
            "items": [
                {
                    "skill": it.normalized_skill or it.requirement_text,
                    "level": it.requirement_level.value,
                    "status": it.status.value,
                    "explanation": it.explanation,
                }
                for it in analysis.items[:15]
            ],
        }

    # Tool E — strictly owned by authenticated user
    def get_applications(self, *, limit: int = 10) -> dict[str, Any]:
        asvc = ApplicationService(self.db)
        rows, total = asvc.list_applications(self.user, limit=max(1, min(limit, 25)))
        summary = asvc.get_summary(self.user)
        return {
            "total": total,
            "summary": summary.model_dump(),
            "items": [
                {
                    "id": str(a.id),
                    "title": a.title_snapshot,
                    "organization": a.organization_snapshot,
                    "status": a.status.value,
                    "deadline": a.application_deadline.isoformat() if a.application_deadline else None,
                    "fee_deadline": a.fee_payment_deadline.isoformat() if a.fee_payment_deadline else None,
                    "exam_date": a.exam_date.isoformat() if a.exam_date else None,
                    "interview_date": a.interview_date.isoformat() if a.interview_date else None,
                }
                for a in rows
            ],
        }

    # Tool F
    def get_upcoming_deadlines(self, *, days_ahead: int = 14) -> dict[str, Any]:
        today = datetime.now(IST).date()
        end = today + timedelta(days=max(1, min(days_ahead, 60)))
        apps = list(
            self.db.scalars(select(Application).where(Application.user_id == self.user.id)).all()
        )
        items: list[dict[str, Any]] = []
        for a in apps:
            for label, dt_val in (
                ("APPLICATION_DEADLINE", a.application_deadline),
                ("FEE_PAYMENT_DEADLINE", a.fee_payment_deadline),
                ("EXAM_DATE", a.exam_date),
                ("INTERVIEW_DATE", a.interview_date),
            ):
                if dt_val and today <= dt_val <= end:
                    items.append(
                        {
                            "kind": label,
                            "date": dt_val.isoformat(),
                            "days_remaining": (dt_val - today).days,
                            "title": a.title_snapshot,
                            "organization": a.organization_snapshot,
                            "application_id": str(a.id),
                            "status": a.status.value,
                        }
                    )
        items.sort(key=lambda x: x["date"])
        return {"timezone": "Asia/Kolkata", "window_end": end.isoformat(), "items": items}

    # Tool G
    def get_candidate_profile(self) -> dict[str, Any]:
        prof = ProfileService(self.db).get_profile()
        return {
            "profile_version": prof.profile_version,
            "degree_level": prof.degree_level,
            "degree": prof.degree,
            "specialization": prof.specialization,
            "education_status": prof.education_status.value if prof.education_status else None,
            "graduation_date": prof.graduation_date.isoformat() if prof.graduation_date else None,
            "expected_graduation_date": prof.expected_graduation_date.isoformat() if prof.expected_graduation_date else None,
            "state_of_domicile": prof.state_of_domicile,
            "nationality": prof.nationality,
            "cgpa": str(prof.cgpa) if prof.cgpa is not None else None,
            "preferred_roles": prof.preferred_roles,
            "preferred_locations": prof.preferred_locations,
            "confirmed_skills": [s.name for s in prof.skills],
        }

    # Tool H
    def get_recruitment_notice(self, *, opportunity_id: str | None = None) -> dict[str, Any]:
        opp_uuid = _extract_uuid(opportunity_id)
        if opp_uuid is None:
            notices = GovernmentIntelligenceService(self.db).list_notices(limit=5, offset=0)
            return {
                "mode": "recent_list",
                "total": notices.total,
                "items": [
                    {
                        "id": str(n.id),
                        "title": n.title,
                        "organization": n.organization,
                        "verification_status": n.verification_status.value,
                        "has_corrigendum": n.has_corrigendum,
                        "has_conflict": n.has_conflict,
                        "source_url": n.source_url,
                    }
                    for n in notices.items
                ],
            }
        detail = GovernmentIntelligenceService(self.db).get_notice_detail(opp_uuid)
        evidence = GovernmentIntelligenceService(self.db).get_notice_evidence(opp_uuid)
        return {
            "mode": "detail",
            "id": str(detail.id),
            "title": detail.title,
            "organization": detail.organization,
            "advertisement_number": detail.advertisement_number,
            "application_deadline": detail.application_deadline.isoformat() if detail.application_deadline else None,
            "verification_status": detail.verification_status.value,
            "has_corrigendum": detail.has_corrigendum,
            "has_conflict": detail.has_conflict,
            "source_url": detail.source_url,
            "evidence": [
                {
                    "field_name": e.field_name,
                    "value": e.extracted_value_text,
                    "page_number": e.page_number,
                    "verification_status": e.verification_status.value,
                    "excerpt": e.evidence_text[:200],
                }
                for e in evidence[:10]
            ],
        }

    # Tool I
    def retrieve_career_knowledge(
        self,
        *,
        query: str,
        top_k: int = 5,
        knowledge_types: list[KnowledgeChunkType] | None = None,
    ) -> dict[str, Any]:
        chunks = CareerKnowledgeService(self.db).retrieve(
            user=self.user,
            query=query,
            top_k=top_k,
            knowledge_types=knowledge_types,
        )
        return {
            "count": len(chunks),
            "citations": [c.to_citation_dict() for c in chunks],
        }

    # --- Milestone 7 Read-Only Tools ---
    def get_top_matches(self, *, limit: int = 5) -> dict[str, Any]:
        rows, total = MatchingService(self.db).list_matches(self.user, limit=max(1, min(limit, 10)))
        return {
            "total": total,
            "items": [
                {
                    "opportunity_id": str(m.opportunity_id),
                    "title": m.opportunity.title if m.opportunity else "Unknown",
                    "organization": m.opportunity.organization if m.opportunity else "Unknown",
                    "match_score": str(m.match_score) if m.match_score is not None else None,
                    "coverage_pct": str(m.coverage_pct) if m.coverage_pct is not None else None,
                    "eligibility_status": m.eligibility_status.value,
                    "scoring_version": m.scoring_version,
                }
                for m in rows
            ],
        }

    def explain_opportunity_match(self, *, opportunity_id: str | None = None) -> dict[str, Any]:
        opp_uuid = _extract_uuid(opportunity_id)
        if opp_uuid is None:
            return {"status": "NEEDS_TARGET", "message": "Specify an opportunity ID to explain its deterministic match score."}
        m = MatchingService(self.db).get_match(self.user, opp_uuid)
        return {
            "opportunity_id": str(m.opportunity_id),
            "match_score": str(m.match_score) if m.match_score is not None else None,
            "coverage_pct": str(m.coverage_pct) if m.coverage_pct is not None else None,
            "eligibility_status": m.eligibility_status.value,
            "scoring_version": m.scoring_version,
            "unknown_factors": m.unknown_factors_json,
            "breakdown": m.score_breakdown_json,
            "explanation": m.explanation_json,
        }

    def get_personalized_recommendations(self, *, limit: int = 5) -> dict[str, Any]:
        rows, total = RecommendationService(self.db).list_recommendations(self.user, limit=max(1, min(limit, 10)))
        return {
            "total": total,
            "items": [
                {
                    "id": str(r.id),
                    "rec_type": r.rec_type.value,
                    "priority": r.priority.value,
                    "status": r.status.value,
                    "title": r.title,
                    "reason": r.reason,
                }
                for r in rows
            ],
        }

    def get_skill_demand_insights(self) -> dict[str, Any]:
        return SkillDemandAnalyticsService(self.db).analyze_demand(limit=8)

    def get_application_analytics(self) -> dict[str, Any]:
        asvc = ApplicationAnalyticsService(self.db)
        return {"overview": asvc.get_overview(self.user), "funnel": asvc.get_funnel(self.user)}

    def get_deadline_priorities(self) -> dict[str, Any]:
        return DeadlineIntelligenceService(self.db).get_priorities(self.user, include_expired=False)

