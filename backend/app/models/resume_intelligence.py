"""Milestone 5 models: extracted resume skills and explainable skill gap analyses."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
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

from app.database.base import Base, JSONType, UUIDPrimaryKeyMixin, utc_now
from app.models.enums import (
    SkillConfirmationStatus,
    SkillGapStatus,
    SkillRequirementLevel,
)

if TYPE_CHECKING:
    from app.models.candidate import CandidateSkill, Resume
    from app.models.opportunity import Opportunity


class ResumeSkill(Base, UUIDPrimaryKeyMixin):
    """Normalized skill extracted from a resume with verbatim evidence and review workflow."""

    __tablename__ = "resume_skills"
    __table_args__ = (
        UniqueConstraint("resume_id", "normalized_name", name="resume_skill_normalized"),
        Index("ix_resume_skills_resume_status", "resume_id", "confirmation_status"),
        Index("ix_resume_skills_user", "user_id"),
    )

    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    original_text: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="Other", nullable=False)
    is_explicit: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    confirmation_status: Mapped[SkillConfirmationStatus] = mapped_column(
        Enum(SkillConfirmationStatus, native_enum=False, length=24),
        default=SkillConfirmationStatus.PENDING,
        server_default=SkillConfirmationStatus.PENDING.value,
        nullable=False,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    candidate_skill_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_skills.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    resume: Mapped["Resume"] = relationship(back_populates="extracted_skills")
    candidate_skill: Mapped["CandidateSkill | None"] = relationship()


class SkillGapAnalysis(Base, UUIDPrimaryKeyMixin):
    """Persisted, explainable comparison of a resume against an opportunity's requirements."""

    __tablename__ = "skill_gap_analyses"
    __table_args__ = (
        Index("ix_skill_gap_analyses_user_opp", "user_id", "opportunity_id"),
        Index("ix_skill_gap_analyses_resume_opp", "resume_id", "opportunity_id"),
        Index("ix_skill_gap_analyses_analyzed_at", "analyzed_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False
    )
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False
    )
    recruitment_post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recruitment_posts.id", ondelete="SET NULL"), nullable=True
    )
    analyzer_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    summary_counts_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    overall_note: Mapped[str] = mapped_column(Text, nullable=False)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    resume: Mapped["Resume"] = relationship(back_populates="skill_gap_analyses")
    opportunity: Mapped["Opportunity"] = relationship()
    items: Mapped[list["SkillGapItem"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="SkillGapItem.created_at",
    )


class SkillGapItem(Base, UUIDPrimaryKeyMixin):
    """Individual requirement classification with supporting evidence and explanation."""

    __tablename__ = "skill_gap_items"
    __table_args__ = (
        Index("ix_skill_gap_items_analysis", "analysis_id"),
        Index("ix_skill_gap_items_status", "status"),
    )

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skill_gap_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    requirement_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_skill: Mapped[str | None] = mapped_column(String(120), nullable=True)
    requirement_level: Mapped[SkillRequirementLevel] = mapped_column(
        Enum(SkillRequirementLevel, native_enum=False, length=24),
        default=SkillRequirementLevel.UNKNOWN,
        nullable=False,
    )
    status: Mapped[SkillGapStatus] = mapped_column(
        Enum(SkillGapStatus, native_enum=False, length=24),
        default=SkillGapStatus.UNKNOWN,
        nullable=False,
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    opportunity_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_skill_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resume_skills.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    analysis: Mapped["SkillGapAnalysis"] = relationship(back_populates="items")

