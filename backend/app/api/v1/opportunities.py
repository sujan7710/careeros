"""Opportunities API routes."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import (
    GeographicScope,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    WorkMode,
)
from app.schemas.opportunity import OpportunityDetailResponse, OpportunityListResponse
from app.services.opportunity_service import OpportunityService

router = APIRouter(prefix="/opportunities", tags=["Opportunities"])


@router.get(
    "",
    response_model=OpportunityListResponse,
    summary="List normalized private and government opportunities with fresher-first filters",
)
def list_opportunities(
    pipeline: PipelineType | None = None,
    category: OpportunityCategory | None = None,
    opportunity_type: OpportunityType | None = None,
    status: OpportunityStatus | None = None,
    pay_status: PayStatus | None = None,
    geographic_scope: GeographicScope | None = None,
    work_mode: WorkMode | None = None,
    source_id: uuid.UUID | None = None,
    state: str | None = Query(default=None, max_length=120),
    department: str | None = Query(default=None, max_length=200),
    organization: str | None = Query(default=None, max_length=200),
    specialization: str | None = Query(default=None, max_length=120),
    experience_category: str | None = Query(default=None, max_length=40),
    graduation_year: int | None = Query(default=None, ge=2024, le=2030),
    fresher_only: bool = False,
    internship_only: bool = False,
    graduate_programme_only: bool = False,
    core_engineering_only: bool = False,
    data_ai_only: bool = False,
    closing_within_days: int | None = Query(default=None, ge=1, le=365),
    sort: str = Query(default="deadline", pattern="^(deadline|recent|fresher_priority)$"),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> OpportunityListResponse:
    service = OpportunityService(db)
    return service.list_opportunities(
        pipeline=pipeline,
        category=category,
        opportunity_type=opportunity_type,
        status=status,
        pay_status=pay_status,
        geographic_scope=geographic_scope,
        work_mode=work_mode,
        source_id=source_id,
        state=state,
        department=department,
        organization=organization,
        specialization=specialization,
        experience_category=experience_category,
        graduation_year=graduation_year,
        fresher_only=fresher_only,
        internship_only=internship_only,
        graduate_programme_only=graduate_programme_only,
        core_engineering_only=core_engineering_only,
        data_ai_only=data_ai_only,
        closing_within_days=closing_within_days,
        sort=sort,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{opportunity_id}",
    response_model=OpportunityDetailResponse,
    summary="Retrieve full opportunity details, notification versions, rules, and exam events",
)
def get_opportunity(
    opportunity_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> OpportunityDetailResponse:
    service = OpportunityService(db)
    return service.get_opportunity_detail(opportunity_id)
