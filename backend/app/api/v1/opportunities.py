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
)
from app.schemas.opportunity import OpportunityDetailResponse, OpportunityListResponse
from app.services.opportunity_service import OpportunityService

router = APIRouter(prefix="/opportunities", tags=["Opportunities"])


@router.get(
    "",
    response_model=OpportunityListResponse,
    summary="List normalized private and government opportunities",
)
def list_opportunities(
    pipeline: PipelineType | None = None,
    category: OpportunityCategory | None = None,
    opportunity_type: OpportunityType | None = None,
    status: OpportunityStatus | None = None,
    pay_status: PayStatus | None = None,
    geographic_scope: GeographicScope | None = None,
    state: str | None = Query(default=None, max_length=120),
    department: str | None = Query(default=None, max_length=200),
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
        state=state,
        department=department,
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

