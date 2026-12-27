"""Deterministic candidate eligibility evaluation API routes."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.eligibility import (
    EligibilityEvaluationListResponse,
    EligibilityEvaluationResponse,
    EvaluateEligibilityRequest,
)
from app.services.eligibility_evaluation_service import EligibilityEvaluationService

router = APIRouter(prefix="/eligibility", tags=["Eligibility"])


@router.post(
    "/evaluate",
    response_model=EligibilityEvaluationResponse,
    summary="Deterministically evaluate candidate eligibility and store an auditable snapshot",
)
def evaluate_eligibility(
    payload: EvaluateEligibilityRequest,
    db: Session = Depends(get_db),
) -> EligibilityEvaluationResponse:
    svc = EligibilityEvaluationService(db)
    row = svc.evaluate(
        opportunity_id=payload.opportunity_id,
        recruitment_post_id=payload.recruitment_post_id,
        profile_key=payload.profile_key,
    )
    return EligibilityEvaluationResponse.model_validate(row)


@router.get(
    "/evaluations",
    response_model=EligibilityEvaluationListResponse,
    summary="List historical eligibility evaluations",
)
def list_evaluations(
    opportunity_id: uuid.UUID | None = None,
    recruitment_post_id: uuid.UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EligibilityEvaluationListResponse:
    items, total = EligibilityEvaluationService(db).list_evaluations(
        opportunity_id=opportunity_id,
        recruitment_post_id=recruitment_post_id,
        limit=limit,
        offset=offset,
    )
    return EligibilityEvaluationListResponse(
        items=[EligibilityEvaluationResponse.model_validate(r) for r in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/evaluations/{evaluation_id}",
    response_model=EligibilityEvaluationResponse,
    summary="Get a single persisted eligibility evaluation and individual rule checks",
)
def get_evaluation(
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> EligibilityEvaluationResponse:
    row = EligibilityEvaluationService(db).get_evaluation(evaluation_id)
    return EligibilityEvaluationResponse.model_validate(row)


@router.get(
    "/opportunities/{opportunity_id}",
    response_model=EligibilityEvaluationListResponse,
    summary="List evaluation history for an opportunity",
)
def list_opportunity_evaluations(
    opportunity_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EligibilityEvaluationListResponse:
    items, total = EligibilityEvaluationService(db).list_evaluations(
        opportunity_id=opportunity_id, limit=limit, offset=offset
    )
    return EligibilityEvaluationListResponse(
        items=[EligibilityEvaluationResponse.model_validate(r) for r in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/posts/{post_id}",
    response_model=EligibilityEvaluationListResponse,
    summary="List evaluation history for a specific recruitment post",
)
def list_post_evaluations(
    post_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EligibilityEvaluationListResponse:
    items, total = EligibilityEvaluationService(db).list_evaluations(
        recruitment_post_id=post_id, limit=limit, offset=offset
    )
    return EligibilityEvaluationListResponse(
        items=[EligibilityEvaluationResponse.model_validate(r) for r in items],
        total=total,
        limit=limit,
        offset=offset,
    )

