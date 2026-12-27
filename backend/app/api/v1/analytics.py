"""Authenticated Career, Skill Demand, Application Funnel, and Deadline Analytics endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.auth import User
from app.models.enums import PipelineType
from app.services.application_analytics_service import ApplicationAnalyticsService
from app.services.career_analytics_service import CareerAnalyticsService
from app.services.deadline_intelligence_service import DeadlineIntelligenceService
from app.services.skill_demand_analytics_service import SkillDemandAnalyticsService

router = APIRouter(prefix="/analytics", tags=["Career Analytics"])


@router.get("/dashboard")
def get_career_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return CareerAnalyticsService(db).get_dashboard(current_user)


@router.get("/skills")
def get_skill_demand(
    pipeline: PipelineType | None = None,
    category: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return SkillDemandAnalyticsService(db).analyze_demand(
        pipeline=pipeline, category=category, limit=limit
    )


@router.get("/skills/trends")
def get_skill_trends(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return SkillDemandAnalyticsService(db).get_trends()


@router.get("/skills/recommendations")
def get_skill_recommendations(
    limit: int = Query(default=8, ge=1, le=25),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return SkillDemandAnalyticsService(db).get_skill_recommendations(limit=limit)


@router.get("/applications")
def get_application_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ApplicationAnalyticsService(db).get_overview(current_user)


@router.get("/applications/funnel")
def get_application_funnel(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ApplicationAnalyticsService(db).get_funnel(current_user)


@router.get("/applications/activity")
def get_application_activity(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ApplicationAnalyticsService(db).get_activity(current_user)


@router.get("/deadlines")
def get_deadline_priorities(
    include_expired: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return DeadlineIntelligenceService(db).get_priorities(
        current_user, include_expired=include_expired
    )

