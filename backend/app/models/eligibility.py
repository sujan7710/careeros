"""Milestone 3 models: profile versions, evidence verification audit, and deterministic eligibility evaluations."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, UUIDPrimaryKeyMixin, utc_now
from app.models.enums import EligibilityStatus, FieldVerificationStatus


class CandidateProfileVersion(Base, UUIDPrimaryKeyMixin):
    """Immutable snapshot of a candidate profile saved on every profile update."""

    __tablename__ = "candidate_profile_versions"
    __table_args__ = (
        UniqueConstraint("profile_id", "version_number", name="profile_version_number"),
        Index("ix_cpv_profile_recorded", "profile_id", "recorded_at"),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class EvidenceVerificationAction(Base, UUIDPrimaryKeyMixin):
    """Append-only audit record for manual evidence verification and conflict resolution."""

    __tablename__ = "evidence_verification_actions"
    __table_args__ = (
        Index("ix_eva_evidence", "evidence_id"),
        Index("ix_eva_opportunity", "opportunity_id"),
    )

    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recruitment_field_evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    field_name: Mapped[str] = mapped_column(String(120), nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)  # VERIFY | RESOLVE_CONFLICT
    previous_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24), nullable=False
    )
    new_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24), nullable=False
    )
    reviewer_id: Mapped[str] = mapped_column(String(160), nullable=False)
    reviewer_is_authenticated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    selected_value_json: Mapped[Any] = mapped_column(JSONType, nullable=True)
    superseded_evidence_ids_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class EligibilityEvaluation(Base, UUIDPrimaryKeyMixin):
    """Persisted, immutable, explainable deterministic eligibility evaluation."""

    __tablename__ = "eligibility_evaluations"
    __table_args__ = (
        Index("ix_ee_opportunity_evaluated", "opportunity_id", "evaluated_at"),
        Index("ix_ee_post_evaluated", "recruitment_post_id", "evaluated_at"),
        Index("ix_ee_profile_evaluated", "profile_id", "evaluated_at"),
        Index("ix_ee_overall_status", "overall_status"),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    profile_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profile_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    profile_version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    )
    recruitment_post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recruitment_posts.id", ondelete="SET NULL"),
        nullable=True,
    )
    overall_status: Mapped[EligibilityStatus] = mapped_column(
        Enum(EligibilityStatus, native_enum=False, length=32), nullable=False
    )
    rules_engine_version: Mapped[str] = mapped_column(String(32), nullable=False)
    profile_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    unknown_fields_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    conflicting_fields_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    checks: Mapped[list["EligibilityEvaluationCheck"]] = relationship(
        back_populates="evaluation",
        cascade="all, delete-orphan",
        order_by="EligibilityEvaluationCheck.field_name",
    )


class EligibilityEvaluationCheck(Base, UUIDPrimaryKeyMixin):
    """Individual rule evaluation result belonging to an EligibilityEvaluation."""

    __tablename__ = "eligibility_evaluation_checks"
    __table_args__ = (
        Index("ix_eec_evaluation", "evaluation_id"),
    )

    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("eligibility_evaluations.id", ondelete="CASCADE"),
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[EligibilityStatus] = mapped_column(
        Enum(EligibilityStatus, native_enum=False, length=32), nullable=False
    )
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    candidate_value_json: Mapped[Any] = mapped_column(JSONType, nullable=True)
    required_value_json: Mapped[Any] = mapped_column(JSONType, nullable=True)
    evidence_ids_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    verification_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24),
        default=FieldVerificationStatus.UNKNOWN,
        nullable=False,
    )

    evaluation: Mapped["EligibilityEvaluation"] = relationship(back_populates="checks")

