"""Aggregated API v1 router enforcing authentication on all non-public routes."""

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.api.v1 import (
    alerts,
    analytics,
    applications,
    assistant,
    auth,
    dashboard,
    digest,
    documents,
    eligibility,
    government_notices,
    health,
    matching,
    monitor,
    opportunities,
    profile,
    recommendations,
    resumes,
    skill_gaps,
    sources,
)

_auth_required = [Depends(get_current_user)]

api_v1_router = APIRouter()
# Public health probe and auth entry routes
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)

# Protected application routes
api_v1_router.include_router(applications.router, dependencies=_auth_required)
api_v1_router.include_router(alerts.router, dependencies=_auth_required)
api_v1_router.include_router(digest.router, dependencies=_auth_required)
api_v1_router.include_router(sources.router, dependencies=_auth_required)
api_v1_router.include_router(monitor.router, dependencies=_auth_required)
api_v1_router.include_router(documents.router, dependencies=_auth_required)
api_v1_router.include_router(government_notices.router, dependencies=_auth_required)
api_v1_router.include_router(eligibility.router, dependencies=_auth_required)
api_v1_router.include_router(opportunities.router, dependencies=_auth_required)
api_v1_router.include_router(dashboard.router, dependencies=_auth_required)
api_v1_router.include_router(profile.router, dependencies=_auth_required)
api_v1_router.include_router(resumes.router, dependencies=_auth_required)
api_v1_router.include_router(skill_gaps.router, dependencies=_auth_required)
api_v1_router.include_router(assistant.router, dependencies=_auth_required)
api_v1_router.include_router(matching.router, dependencies=_auth_required)
api_v1_router.include_router(recommendations.router, dependencies=_auth_required)
api_v1_router.include_router(analytics.router, dependencies=_auth_required)
