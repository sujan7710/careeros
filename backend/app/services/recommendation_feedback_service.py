"""Idempotent recommendation feedback service with audit logging."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.analytics import RecommendationFeedback, RecommendationRecord
from app.models.audit import AuditEvent
from app.models.auth import User
from app.models.enums import ActorType, RecommendationFeedbackType, RecommendationStatus


class RecommendationFeedbackService:
    """Captures idempotent user feedback on recommendations for deterministic tuning."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def submit_feedback(
        self,
        *,
        user: User,
        recommendation_id: uuid.UUID,
        feedback_type: RecommendationFeedbackType,
        comment: str | None = None,
    ) -> RecommendationFeedback:
        rec = self.db.scalars(
            select(RecommendationRecord).where(
                RecommendationRecord.id == recommendation_id,
                RecommendationRecord.user_id == user.id,
            )
        ).first()
        if rec is None:
            raise NotFoundError(f"Recommendation {recommendation_id} was not found.")

        existing = self.db.scalars(
            select(RecommendationFeedback).where(
                RecommendationFeedback.user_id == user.id,
                RecommendationFeedback.recommendation_id == recommendation_id,
            )
        ).first()
        if existing is not None:
            existing.feedback_type = feedback_type
            existing.comment = (comment or "").strip()[:1000] or None
            fb = existing
            action = "RECOMMENDATION_FEEDBACK_UPDATED"
        else:
            fb = RecommendationFeedback(
                user_id=user.id,
                recommendation_id=recommendation_id,
                feedback_type=feedback_type,
                comment=(comment or "").strip()[:1000] or None,
            )
            self.db.add(fb)
            action = "RECOMMENDATION_FEEDBACK_CREATED"

        # Transparent deterministic effect: NOT_INTERESTED / ALREADY_APPLIED auto-dismisses rec
        if feedback_type in (
            RecommendationFeedbackType.NOT_INTERESTED,
            RecommendationFeedbackType.ALREADY_APPLIED,
            RecommendationFeedbackType.NOT_RELEVANT,
        ):
            rec.status = RecommendationStatus.DISMISSED

        self.db.flush()
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action=action,
                entity_type="recommendation_feedback",
                entity_id=str(fb.id),
                details_json={
                    "recommendation_id": str(recommendation_id),
                    "feedback_type": feedback_type.value,
                },
            )
        )
        self.db.commit()
        self.db.refresh(fb)
        return fb

