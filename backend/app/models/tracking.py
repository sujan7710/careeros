"""Job matching, application tracking, and alerting models."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    Date,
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
    AlertChannel,
    AlertSeverity,
    AlertStatus,
    AlertType,
    ApplicationStatus,
    ApplicationType,
    EligibilityStatus,
    PriorityLevel,
)

if TYPE_CHECKING:
    from app.models.candidate import CandidateProfile, Resume
    from app.models.opportunity import Opportunity


class JobMatch(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Multi-factor relevance match kept strictly separate from hard eligibility verdicts."""

    __tablename__ = "job_matches"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "profile_id", name="opportunity_profile"),
        Index("ix_job_matches_eligibility_status", "eligibility_status"),
        Index("ix_job_matches_score", "match_score"),
        Index("ix_job_matches_user_score", "user_id", "match_score"),
        Index("ix_job_matches_user_opp", "user_id", "opportunity_id"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )

    # Verified deterministic eligibility (kept separate from relevance score & LLM output)
    eligibility_status: Mapped[EligibilityStatus] = mapped_column(
        Enum(EligibilityStatus, native_enum=False, length=32),
        default=EligibilityStatus.UNKNOWN,
        nullable=False,
    )
    rule_evaluation_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    coverage_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    scoring_version: Mapped[str] = mapped_column(
        String(32), default="1.0.0", server_default="1.0.0", nullable=False
    )
    profile_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    opportunity_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    is_stale: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    score_breakdown_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    unknown_factors_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    explanation_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )

    # Future AI commentary (explicitly flagged and separated from source facts)
    llm_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_llm_generated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    opportunity: Mapped["Opportunity"] = relationship(back_populates="job_matches")
    profile: Mapped["CandidateProfile"] = relationship(back_populates="job_matches")
    resume: Mapped["Resume | None"] = relationship()


class Application(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """User-managed application and exam registration tracker (never auto-applies)."""

    __tablename__ = "applications"
    __table_args__ = (
        Index("ix_applications_profile_status", "profile_id", "status"),
        Index("ix_applications_user_status", "user_id", "status"),
        Index("ix_applications_deadline", "application_deadline"),
        Index("ix_applications_exam_date", "exam_date"),
        Index("ix_applications_next_action_due", "next_action_due_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True
    )
    recruitment_post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recruitment_posts.id", ondelete="SET NULL"), nullable=True
    )
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )

    application_type: Mapped[ApplicationType] = mapped_column(
        Enum(ApplicationType, native_enum=False, length=32),
        default=ApplicationType.PRIVATE_JOB,
        server_default=ApplicationType.PRIVATE_JOB.value,
        nullable=False,
    )
    title_snapshot: Mapped[str] = mapped_column(String(500), nullable=False)
    organization_snapshot: Mapped[str] = mapped_column(String(300), nullable=False)
    source_url_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Date-only deadlines and scheduled events kept strictly distinct from UTC timestamps.
    application_opening_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    application_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    fee_payment_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    submission_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    interview_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    status: Mapped[ApplicationStatus] = mapped_column(
        Enum(ApplicationStatus, native_enum=False, length=32),
        default=ApplicationStatus.INTERESTED,
        nullable=False,
    )
    priority: Mapped[PriorityLevel] = mapped_column(
        Enum(PriorityLevel, native_enum=False, length=24),
        default=PriorityLevel.MEDIUM,
        nullable=False,
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    application_reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_action: Mapped[str | None] = mapped_column(String(300), nullable=True)
    next_action_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    profile: Mapped["CandidateProfile"] = relationship(back_populates="applications")
    opportunity: Mapped["Opportunity | None"] = relationship(back_populates="applications")
    resume: Mapped["Resume | None"] = relationship()


class Alert(Base, UUIDPrimaryKeyMixin):
    """Scheduled or delivered notification for digests, urgent deadlines, and corrigenda."""

    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_status_scheduled", "status", "scheduled_for"),
        Index("ix_alerts_profile_type", "profile_id", "alert_type"),
        Index("ix_alerts_user_status", "user_id", "status"),
        Index("ix_alerts_dedup_key", "dedup_key", unique=True),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True
    )
    recruitment_notice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True
    )
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
    )

    alert_type: Mapped[AlertType] = mapped_column(
        Enum(AlertType, native_enum=False, length=40), nullable=False
    )
    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity, native_enum=False, length=16),
        default=AlertSeverity.INFO,
        nullable=False,
    )
    channel: Mapped[AlertChannel] = mapped_column(
        Enum(AlertChannel, native_enum=False, length=16),
        default=AlertChannel.IN_APP,
        nullable=False,
    )
    status: Mapped[AlertStatus] = mapped_column(
        Enum(AlertStatus, native_enum=False, length=24),
        default=AlertStatus.PENDING,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_key: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    profile: Mapped["CandidateProfile | None"] = relationship(back_populates="alerts")
    opportunity: Mapped["Opportunity | None"] = relationship(
        foreign_keys=[opportunity_id], back_populates="alerts"
    )
    application: Mapped["Application | None"] = relationship()


class DailyDigest(Base, UUIDPrimaryKeyMixin):
    """Idempotent daily career digest snapshot per user and calendar date (Asia/Kolkata)."""

    __tablename__ = "daily_digests"
    __table_args__ = (
        UniqueConstraint("user_id", "digest_date", name="user_digest_date"),
        Index("ix_daily_digests_user_date", "user_id", "digest_date"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    digest_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(
        String(64), default="Asia/Kolkata", server_default="Asia/Kolkata", nullable=False
    )
    delivery_status: Mapped[str] = mapped_column(
        String(32), default="IN_APP_ONLY", server_default="IN_APP_ONLY", nullable=False
    )
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

