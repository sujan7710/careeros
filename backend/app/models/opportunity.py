"""Normalized opportunity, notification version history, eligibility rule, and exam event models."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
    EligibilityRuleType,
    ExamEventStatus,
    ExamEventType,
    GeographicScope,
    NotificationVersionType,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    RuleOperator,
    VerificationStatus,
    WorkMode,
)

if TYPE_CHECKING:
    from app.models.source import RawDocument, Source
    from app.models.tracking import Alert, Application, JobMatch


class Opportunity(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Unified opportunity entity covering private jobs, internships, govt recruitments, and exams."""

    __tablename__ = "opportunities"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="source_external_id"),
        CheckConstraint(
            "compensation_min_annual IS NULL OR compensation_min_annual >= 0",
            name="comp_min_non_negative",
        ),
        CheckConstraint(
            "compensation_max_annual IS NULL OR compensation_max_annual >= 0",
            name="comp_max_non_negative",
        ),
        CheckConstraint(
            "vacancies_count IS NULL OR vacancies_count >= 0",
            name="vacancies_non_negative",
        ),
        Index("ix_opportunities_pipeline_category", "pipeline", "category"),
        Index("ix_opportunities_status_deadline", "status", "application_deadline_at"),
        Index("ix_opportunities_exam_date", "exam_date_at"),
        Index("ix_opportunities_geo_scope", "geographic_scope", "state"),
        Index("ix_opportunities_pay_status", "pay_status"),
        Index("ix_opportunities_last_seen", "last_seen_at"),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sources.id", ondelete="RESTRICT"), nullable=False
    )
    raw_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("raw_documents.id", ondelete="SET NULL"), nullable=True
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)

    pipeline: Mapped[PipelineType] = mapped_column(
        Enum(PipelineType, native_enum=False, length=32), nullable=False
    )
    opportunity_type: Mapped[OpportunityType] = mapped_column(
        Enum(OpportunityType, native_enum=False, length=40), nullable=False
    )
    category: Mapped[OpportunityCategory] = mapped_column(
        Enum(OpportunityCategory, native_enum=False, length=40), nullable=False
    )

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    organization: Mapped[str] = mapped_column(String(300), nullable=False)
    department: Mapped[str | None] = mapped_column(String(300), nullable=True)
    advertisement_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Location & scope
    location_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), default="India", nullable=True)
    work_mode: Mapped[WorkMode] = mapped_column(
        Enum(WorkMode, native_enum=False, length=24), default=WorkMode.UNKNOWN, nullable=False
    )
    geographic_scope: Mapped[GeographicScope] = mapped_column(
        Enum(GeographicScope, native_enum=False, length=32),
        default=GeographicScope.UNKNOWN,
        nullable=False,
    )

    # Compensation (strictly verified; undisclosed must stay PAY_NOT_DISCLOSED / NULL)
    pay_status: Mapped[PayStatus] = mapped_column(
        Enum(PayStatus, native_enum=False, length=32),
        default=PayStatus.PAY_NOT_DISCLOSED,
        nullable=False,
    )
    pay_currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    compensation_min_annual: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    compensation_max_annual: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    pay_level: Mapped[str | None] = mapped_column(String(100), nullable=True)
    basic_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    allowances_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    compensation_raw: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Distinct date columns (UTC)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    application_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    application_deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    fee_payment_deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    exam_date_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    vacancies_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eligibility_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[OpportunityStatus] = mapped_column(
        Enum(OpportunityStatus, native_enum=False, length=24),
        default=OpportunityStatus.ACTIVE,
        nullable=False,
    )
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Provenance & change tracking
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    source: Mapped["Source"] = relationship(back_populates="opportunities")
    raw_document: Mapped["RawDocument | None"] = relationship()
    notification_versions: Mapped[list["NotificationVersion"]] = relationship(
        back_populates="opportunity",
        cascade="all, delete-orphan",
        order_by="NotificationVersion.version_number.desc()",
    )
    eligibility_rules: Mapped[list["EligibilityRule"]] = relationship(
        back_populates="opportunity", cascade="all, delete-orphan"
    )
    exam_events: Mapped[list["ExamEvent"]] = relationship(
        back_populates="opportunity", cascade="all, delete-orphan"
    )
    job_matches: Mapped[list["JobMatch"]] = relationship(
        back_populates="opportunity", cascade="all, delete-orphan"
    )
    applications: Mapped[list["Application"]] = relationship(back_populates="opportunity")
    alerts: Mapped[list["Alert"]] = relationship(
        foreign_keys="Alert.opportunity_id", back_populates="opportunity"
    )


class NotificationVersion(Base, UUIDPrimaryKeyMixin):
    """Append-only version history for government notifications, corrigenda, and revisions."""

    __tablename__ = "notification_versions"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "version_number", name="opportunity_version"),
        Index("ix_notification_versions_opportunity_recorded", "opportunity_id", "recorded_at"),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    raw_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("raw_documents.id", ondelete="SET NULL"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version_type: Mapped[NotificationVersionType] = mapped_column(
        Enum(NotificationVersionType, native_enum=False, length=32),
        default=NotificationVersionType.INITIAL,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    diff_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    opportunity: Mapped["Opportunity"] = relationship(back_populates="notification_versions")
    raw_document: Mapped["RawDocument | None"] = relationship()


class EligibilityRule(Base, UUIDPrimaryKeyMixin):
    """Structured eligibility rule extracted from a verified source notification."""

    __tablename__ = "eligibility_rules"
    __table_args__ = (
        Index("ix_eligibility_rules_opportunity_type", "opportunity_id", "rule_type"),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    rule_type: Mapped[EligibilityRuleType] = mapped_column(
        Enum(EligibilityRuleType, native_enum=False, length=40), nullable=False
    )
    operator: Mapped[RuleOperator] = mapped_column(
        Enum(RuleOperator, native_enum=False, length=24),
        default=RuleOperator.UNKNOWN,
        nullable=False,
    )
    field_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    value_json: Mapped[dict[str, Any] | list[Any] | str | int | float | None] = mapped_column(
        JSONType, nullable=True
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[VerificationStatus] = mapped_column(
        Enum(VerificationStatus, native_enum=False, length=32),
        default=VerificationStatus.UNKNOWN,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    opportunity: Mapped["Opportunity"] = relationship(back_populates="eligibility_rules")


class ExamEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Discrete examination and recruitment schedule events kept separate from job records."""

    __tablename__ = "exam_events"
    __table_args__ = (
        Index("ix_exam_events_opportunity_type", "opportunity_id", "event_type"),
        Index("ix_exam_events_event_datetime", "event_datetime_at"),
        Index("ix_exam_events_event_date", "event_date"),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    notification_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("notification_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[ExamEventType] = mapped_column(
        Enum(ExamEventType, native_enum=False, length=40), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    event_datetime_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    end_datetime_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[ExamEventStatus] = mapped_column(
        Enum(ExamEventStatus, native_enum=False, length=24),
        default=ExamEventStatus.UNKNOWN,
        nullable=False,
    )
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    opportunity: Mapped["Opportunity"] = relationship(back_populates="exam_events")
    notification_version: Mapped["NotificationVersion | None"] = relationship()

