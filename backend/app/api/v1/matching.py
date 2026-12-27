"""Authenticated multi-factor Opportunity Matching endpoints."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.auth import User
from app.models.enums import EligibilityStatus, PipelineType
from app.models.tracking import JobMatch
from app.schemas.analytics import (
    JobMatchListResponse,
    JobMatchResponse,
    MatchRecalculateRequest,
)
from app.services.matching_service import MatchingService

router = APIRouter(prefix="/matching", tags=["Matching"])


def _to_response(m: JobMatch) -> JobMatchResponse:
    return JobMatchResponse(
        id=m.id,
        opportunity_id=m.opportunity_id,
        opportunity_title=m.opportunity.title if m.opportunity else None,
        organization=m.opportunity.organization if m.opportunity else None,
        pipeline=m.opportunity.pipeline.value if m.opportunity else None,
        match_score=m.match_score,
        coverage_pct=m.coverage_pct,
        eligibility_status=m.eligibility_status,
        scoring_version=m.scoring_version,
        profile_version=m.profile_version,
        opportunity_version=m.opportunity_version,
        is_stale=m.is_stale,
        score_breakdown_json=m.score_breakdown_json or {},
        unknown_factors_json=m.unknown_factors_json or [],
        explanation_json=m.explanation_json or {},
        evaluated_at=m.evaluated_at,
    )


@router.get("/summary")
def get_matching_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return MatchingService(db).get_summary(current_user)


@router.post("/recalculate")
def recalculate_matches(
    payload: MatchRecalculateRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = payload or MatchRecalculateRequest()
    return MatchingService(db).recalculate_all(
        current_user, only_stale=req.only_stale, batch_limit=req.batch_limit
    )


@router.get("", response_model=JobMatchListResponse)
def list_matches(
    pipeline: PipelineType | None = None,
    eligibility_status: EligibilityStatus | None = None,
    min_score: float | None = Query(default=None, ge=0, le=100),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobMatchListResponse:
    rows, total = MatchingService(db).list_matches(
        current_user,
        pipeline=pipeline,
        eligibility_status=eligibility_status,
        min_score=min_score,
        limit=limit,
        offset=offset,
    )
    return JobMatchListResponse(
        items=[_to_response(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{opportunity_id}", response_model=JobMatchResponse)
def get_opportunity_match(
    opportunity_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobMatchResponse:
    row = MatchingService(db).get_match(current_user, opportunity_id)
    return _to_response(row)

