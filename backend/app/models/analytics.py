"""Milestone 7 models: match history, personalized recommendations, feedback, and status history."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utc_now
from app.models.enums import (
    ApplicationStatus,
    EligibilityStatus,
    PriorityLevel,
    RecommendationFeedbackType,
    RecommendationStatus,
    RecommendationType,
)


class JobMatchHistory(Base, UUIDPrimaryKeyMixin):
    """Append-only history snapshot recorded whenever a job match score or version changes."""

    __tablename__ = "job_match_history"
    __table_args__ = (
        Index("ix_job_match_history_match_recorded", "job_match_id", "recorded_at"),
        Index("ix_job_match_history_user_opp", "user_id", "opportunity_id"),
    )

    job_match_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("job_matches.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    coverage_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    eligibility_status: Mapped[EligibilityStatus] = mapped_column(
        Enum(EligibilityStatus, native_enum=False, length=32),
        default=EligibilityStatus.UNKNOWN,
        nullable=False,
    )
    scoring_version: Mapped[str] = mapped_column(String(32), nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    opportunity_version: Mapped[int] = mapped_column(Integer, nullable=False)
    score_breakdown_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class RecommendationRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Deduplicated personalized career recommendation backed by real CAREEROS evidence."""

    __tablename__ = "recommendation_records"
    __table_args__ = (
        UniqueConstraint("user_id", "fingerprint", name="user_recommendation_fingerprint"),
        Index("ix_recommendations_user_status", "user_id", "status"),
        Index("ix_recommendations_user_priority", "user_id", "priority"),
        Index("ix_recommendations_expires", "expires_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    rec_type: Mapped[RecommendationType] = mapped_column(
        Enum(RecommendationType, native_enum=False, length=40), nullable=False
    )
    status: Mapped[RecommendationStatus] = mapped_column(
        Enum(RecommendationStatus, native_enum=False, length=24),
        default=RecommendationStatus.NEW,
        server_default=RecommendationStatus.NEW.value,
        nullable=False,
    )
    priority: Mapped[PriorityLevel] = mapped_column(
        Enum(PriorityLevel, native_enum=False, length=24),
        default=PriorityLevel.MEDIUM,
        server_default=PriorityLevel.MEDIUM.value,
        nullable=False,
    )
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True
    )
    recruitment_post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recruitment_posts.id", ondelete="SET NULL"), nullable=True
    )
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
    )
    related_skill: Mapped[str | None] = mapped_column(String(120), nullable=True)
    algorithm_version: Mapped[str] = mapped_column(
        String(32), default="1.0.0", server_default="1.0.0", nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    feedback: Mapped["RecommendationFeedback | None"] = relationship(
        back_populates="recommendation", uselist=False, cascade="all, delete-orphan"
    )


class RecommendationFeedback(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Idempotent user feedback per recommendation used for transparent deterministic tuning."""

    __tablename__ = "recommendation_feedback"
    __table_args__ = (
        UniqueConstraint("user_id", "recommendation_id", name="user_recommendation_feedback"),
        Index("ix_rec_feedback_user_type", "user_id", "feedback_type"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recommendation_records.id", ondelete="CASCADE"),
        nullable=False,
    )
    feedback_type: Mapped[RecommendationFeedbackType] = mapped_column(
        Enum(RecommendationFeedbackType, native_enum=False, length=32), nullable=False
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    recommendation: Mapped["RecommendationRecord"] = relationship(back_populates="feedback")


class ApplicationStatusHistory(Base, UUIDPrimaryKeyMixin):
    """Append-only record of real application status transitions (never fabricated retroactively)."""

    __tablename__ = "application_status_history"
    __table_args__ = (
        Index("ix_app_status_history_app_changed", "application_id", "changed_at"),
        Index("ix_app_status_history_user", "user_id"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    from_status: Mapped[ApplicationStatus | None] = mapped_column(
        Enum(ApplicationStatus, native_enum=False, length=32), nullable=True
    )
    to_status: Mapped[ApplicationStatus] = mapped_column(
        Enum(ApplicationStatus, native_enum=False, length=32), nullable=False
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

