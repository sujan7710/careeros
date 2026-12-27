"""Authenticated Personalized Recommendations and Feedback endpoints."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.analytics import RecommendationRecord
from app.models.auth import User
from app.models.enums import RecommendationStatus, RecommendationType
from app.schemas.analytics import (
    RecommendationFeedbackRequest,
    RecommendationFeedbackResponse,
    RecommendationListResponse,
    RecommendationResponse,
)
from app.services.recommendation_feedback_service import RecommendationFeedbackService
from app.services.recommendation_service import RecommendationService

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


def _to_resp(r: RecommendationRecord) -> RecommendationResponse:
    data = RecommendationResponse.model_validate(r)
    data.feedback_type = r.feedback.feedback_type if r.feedback else None
    return data


@router.post("/generate")
def generate_recommendations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return RecommendationService(db).generate_for_user(current_user)


@router.get("", response_model=RecommendationListResponse)
def list_recommendations(
    rec_type: RecommendationType | None = None,
    status_filter: RecommendationStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationListResponse:
    rows, total = RecommendationService(db).list_recommendations(
        current_user, rec_type=rec_type, status=status_filter, limit=limit, offset=offset
    )
    return RecommendationListResponse(
        items=[_to_resp(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{recommendation_id}", response_model=RecommendationResponse)
def get_recommendation(
    recommendation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    return _to_resp(RecommendationService(db).get_recommendation(current_user, recommendation_id))


@router.post("/{recommendation_id}/view", response_model=RecommendationResponse)
def mark_recommendation_viewed(
    recommendation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    return _to_resp(RecommendationService(db).mark_viewed(current_user, recommendation_id))


@router.post("/{recommendation_id}/dismiss", response_model=RecommendationResponse)
def dismiss_recommendation(
    recommendation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    return _to_resp(RecommendationService(db).dismiss(current_user, recommendation_id))


@router.post("/{recommendation_id}/action", response_model=RecommendationResponse)
def action_recommendation(
    recommendation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    return _to_resp(RecommendationService(db).mark_actioned(current_user, recommendation_id))


@router.post("/{recommendation_id}/feedback", response_model=RecommendationFeedbackResponse)
def submit_recommendation_feedback(
    recommendation_id: uuid.UUID,
    payload: RecommendationFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationFeedbackResponse:
    fb = RecommendationFeedbackService(db).submit_feedback(
        user=current_user,
        recommendation_id=recommendation_id,
        feedback_type=payload.feedback_type,
        comment=payload.comment,
    )
    return RecommendationFeedbackResponse.model_validate(fb)

