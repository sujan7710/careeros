"""Unified Career Analytics Dashboard orchestrator combining all M7 services."""

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.auth import User
from app.models.enums import PipelineType
from app.models.opportunity import Opportunity
from app.services.application_analytics_service import ApplicationAnalyticsService
from app.services.deadline_intelligence_service import DeadlineIntelligenceService
from app.services.matching_service import MatchingService
from app.services.recommendation_service import RecommendationService
from app.services.skill_demand_analytics_service import SkillDemandAnalyticsService


class CareerAnalyticsService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_dashboard(self, user: User) -> dict[str, Any]:
        since_7d = utc_now() - timedelta(days=7)
        total_opps = int(self.db.scalar(select(func.count(Opportunity.id))) or 0)
        gov_opps = int(
            self.db.scalar(select(func.count(Opportunity.id)).where(Opportunity.pipeline == PipelineType.GOVERNMENT)) or 0
        )
        priv_opps = total_opps - gov_opps
        new_7d = int(
            self.db.scalar(select(func.count(Opportunity.id)).where(Opportunity.first_seen_at >= since_7d)) or 0
        )

        match_svc = MatchingService(self.db)
        match_summary = match_svc.get_summary(user)
        top_match_rows, _ = match_svc.list_matches(user, limit=5)

        skill_svc = SkillDemandAnalyticsService(self.db)
        skill_demand = skill_svc.analyze_demand(limit=10)
        skill_recs = skill_svc.get_skill_recommendations(limit=5)

        app_svc = ApplicationAnalyticsService(self.db)
        app_overview = app_svc.get_overview(user)
        app_funnel = app_svc.get_funnel(user)
        app_activity = app_svc.get_activity(user)

        deadlines = DeadlineIntelligenceService(self.db).get_priorities(user, include_expired=False)
        recs, _ = RecommendationService(self.db).list_recommendations(user, limit=8)

        return {
            "opportunity_intelligence": {
                "total_active_opportunities": total_opps,
                "government_opportunities": gov_opps,
                "private_opportunities": priv_opps,
                "newly_discovered_7d": new_7d,
                "high_relevance_matches": match_summary["high_relevance_count"],
            },
            "match_analytics": {
                **match_summary,
                "top_matches": [
                    {
                        "opportunity_id": str(m.opportunity_id),
                        "title": m.opportunity.title if m.opportunity else "Unknown",
                        "organization": m.opportunity.organization if m.opportunity else "Unknown",
                        "pipeline": m.opportunity.pipeline.value if m.opportunity else "UNKNOWN",
                        "match_score": str(m.match_score) if m.match_score is not None else None,
                        "coverage_pct": str(m.coverage_pct) if m.coverage_pct is not None else None,
                        "eligibility_status": m.eligibility_status.value,
                        "unknown_factors": m.unknown_factors_json,
                        "scoring_version": m.scoring_version,
                    }
                    for m in top_match_rows
                ],
            },
            "skill_intelligence": {
                **skill_demand,
                "recommended_skills": skill_recs,
            },
            "application_analytics": {
                "overview": app_overview,
                "funnel": app_funnel,
                "activity": app_activity,
            },
            "priority_intelligence": deadlines,
            "recommendations": [
                {
                    "id": str(r.id),
                    "rec_type": r.rec_type.value,
                    "status": r.status.value,
                    "priority": r.priority.value,
                    "title": r.title,
                    "description": r.description,
                    "reason": r.reason,
                    "evidence_json": r.evidence_json,
                    "opportunity_id": str(r.opportunity_id) if r.opportunity_id else None,
                    "related_skill": r.related_skill,
                    "feedback_type": r.feedback.feedback_type.value if r.feedback else None,
                    "created_at": r.created_at.isoformat(),
                }
                for r in recs
            ],
        }

