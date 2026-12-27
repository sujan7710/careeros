"""Government recruitment structured posts, field evidence, corrigendum relationships, and field changes."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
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
from app.models.enums import FieldVerificationStatus, NotificationRelationshipType

if TYPE_CHECKING:
    from app.models.opportunity import Opportunity
    from app.models.source import RawDocument


class RecruitmentPost(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Individual post within a government advertisement when eligibility or pay differs."""

    __tablename__ = "recruitment_posts"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "post_name", name="opportunity_post_name"),
        CheckConstraint(
            "vacancies_count IS NULL OR vacancies_count >= 0",
            name="post_vacancies_non_negative",
        ),
        CheckConstraint(
            "min_age IS NULL OR min_age >= 0",
            name="post_min_age_non_negative",
        ),
        CheckConstraint(
            "max_age IS NULL OR max_age >= 0",
            name="post_max_age_non_negative",
        ),
        Index("ix_recruitment_posts_opportunity", "opportunity_id"),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    post_name: Mapped[str] = mapped_column(String(300), nullable=False)
    post_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    department: Mapped[str | None] = mapped_column(String(250), nullable=True)
    vacancies_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    qualification_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_degree: Mapped[str | None] = mapped_column(String(250), nullable=True)
    required_specialization: Mapped[str | None] = mapped_column(String(250), nullable=True)
    required_experience: Mapped[str | None] = mapped_column(Text, nullable=True)

    min_age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    age_cutoff_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    age_relaxations_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )

    nationality_requirement: Mapped[str | None] = mapped_column(String(200), nullable=True)
    domicile_requirement: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Distinct monetary context (never invent figures)
    pay_level: Mapped[str | None] = mapped_column(String(100), nullable=True)
    basic_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    pay_scale: Mapped[str | None] = mapped_column(String(200), nullable=True)
    allowances_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(10), nullable=True)

    verification_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24),
        default=FieldVerificationStatus.UNVERIFIED,
        nullable=False,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    opportunity: Mapped["Opportunity"] = relationship()


class RecruitmentFieldEvidence(Base, UUIDPrimaryKeyMixin):
    """Immutable evidence record linking every extracted field back to official source text."""

    __tablename__ = "recruitment_field_evidence"
    __table_args__ = (
        Index("ix_rfe_opportunity_field", "opportunity_id", "field_name"),
        Index("ix_rfe_post_field", "recruitment_post_id", "field_name"),
        Index("ix_rfe_status", "verification_status"),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    recruitment_post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recruitment_posts.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_documents.id", ondelete="SET NULL"),
        nullable=True,
    )

    field_name: Mapped[str] = mapped_column(String(120), nullable=False)
    extracted_value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_value_json: Mapped[Any] = mapped_column(JSONType, nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    verification_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24),
        default=FieldVerificationStatus.UNVERIFIED,
        nullable=False,
    )
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    opportunity: Mapped["Opportunity"] = relationship()
    recruitment_post: Mapped["RecruitmentPost | None"] = relationship()
    source_document: Mapped["RawDocument | None"] = relationship()


class NotificationRelationship(Base, UUIDPrimaryKeyMixin):
    """Relationship between an original notification and corrigenda/addenda/cancellations."""

    __tablename__ = "notification_relationships"
    __table_args__ = (
        Index("ix_notif_rel_original", "original_opportunity_id"),
        Index("ix_notif_rel_related", "related_opportunity_id"),
        Index("ix_notif_rel_type", "relationship_type"),
    )

    original_opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    related_opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True
    )
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("raw_documents.id", ondelete="SET NULL"), nullable=True
    )
    relationship_type: Mapped[NotificationRelationshipType] = mapped_column(
        Enum(NotificationRelationshipType, native_enum=False, length=40), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    reference_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reference_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24),
        default=FieldVerificationStatus.UNVERIFIED,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class NotificationFieldChange(Base, UUIDPrimaryKeyMixin):
    """Immutable before/after record of structured field changes caused by revisions/corrigenda."""

    __tablename__ = "notification_field_changes"
    __table_args__ = (
        Index("ix_nfc_opportunity_field", "opportunity_id", "field_name"),
        Index("ix_nfc_relationship", "relationship_id"),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    relationship_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("notification_relationships.id", ondelete="SET NULL"),
        nullable=True,
    )
    recruitment_post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recruitment_posts.id", ondelete="SET NULL"),
        nullable=True,
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recruitment_field_evidence.id", ondelete="SET NULL"),
        nullable=True,
    )
    field_name: Mapped[str] = mapped_column(String(120), nullable=False)
    previous_value_json: Mapped[Any] = mapped_column(JSONType, nullable=True)
    new_value_json: Mapped[Any] = mapped_column(JSONType, nullable=True)
    verification_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24),
        default=FieldVerificationStatus.UNVERIFIED,
        nullable=False,
    )
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

