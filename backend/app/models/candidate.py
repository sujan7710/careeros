"""Candidate profile, skills, and resume metadata models."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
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
from app.models.enums import EducationStatus, ResumeExtractionStatus, SkillProficiency

if TYPE_CHECKING:
    from app.models.resume_intelligence import ResumeSkill, SkillGapAnalysis
    from app.models.tracking import Alert, Application, JobMatch


class CandidateProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Editable candidate profile. No personal information is hardcoded."""

    __tablename__ = "candidate_profiles"
    __table_args__ = (
        CheckConstraint("cgpa IS NULL OR cgpa >= 0", name="cgpa_non_negative"),
        CheckConstraint(
            "min_compensation_annual IS NULL OR min_compensation_annual >= 0",
            name="min_comp_non_negative",
        ),
        CheckConstraint(
            "urgent_alert_days_before >= 1 AND urgent_alert_days_before <= 60",
            name="urgent_days_range",
        ),
    )

    profile_key: Mapped[str] = mapped_column(
        String(64), unique=True, default="default", nullable=False
    )
    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    nationality: Mapped[str | None] = mapped_column(String(100), nullable=True)
    home_state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state_of_domicile: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Optional sensitive attributes: NEVER assumed; evaluated only when a rule explicitly requires them.
    category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(40), nullable=True)

    # Education
    degree_level: Mapped[str | None] = mapped_column(String(80), nullable=True)
    degree: Mapped[str | None] = mapped_column(String(200), nullable=True)
    specialization: Mapped[str | None] = mapped_column(String(200), nullable=True)
    university: Mapped[str | None] = mapped_column(String(250), nullable=True)
    education_status: Mapped[EducationStatus | None] = mapped_column(
        Enum(EducationStatus, native_enum=False, length=32), nullable=True
    )
    # Actual completed graduation date kept strictly separate from expected_graduation_date.
    graduation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expected_graduation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    result_availability_window: Mapped[str | None] = mapped_column(String(160), nullable=True)
    cgpa: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    cgpa_scale: Mapped[Decimal] = mapped_column(Numeric(4, 2), default=Decimal("10.00"), nullable=False)
    percentage: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    active_backlogs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_experience_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    certificates: Mapped[list[str]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    profile_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )

    # Preferences (stored as structured JSON arrays)
    preferred_roles: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    preferred_locations: Mapped[list[str]] = mapped_column(
        JSONType, default=lambda: ["All India", "Tamil Nadu"], nullable=False
    )
    preferred_gov_categories: Mapped[list[str]] = mapped_column(
        JSONType,
        default=lambda: [
            "BANKING",
            "SSC",
            "PSU",
            "RAILWAYS",
            "TNPSC",
            "UPSC",
            "CENTRAL_GOVT",
        ],
        nullable=False,
    )
    min_compensation_annual: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), default=Decimal("600000.00"), nullable=True
    )
    compensation_currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)

    # Monitoring settings
    monitoring_daily_digest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    monitoring_urgent_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    urgent_alert_days_before: Mapped[int] = mapped_column(Integer, default=7, nullable=False)

    skills: Mapped[list["CandidateSkill"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", order_by="CandidateSkill.name"
    )
    resumes: Mapped[list["Resume"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    job_matches: Mapped[list["JobMatch"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    applications: Mapped[list["Application"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    alerts: Mapped[list["Alert"]] = relationship(back_populates="profile")


class CandidateSkill(Base, UUIDPrimaryKeyMixin):
    """Technical or domain skill attached to a candidate profile."""

    __tablename__ = "candidate_skills"
    __table_args__ = (
        UniqueConstraint("profile_id", "name", name="profile_skill_name"),
        Index("ix_candidate_skills_profile", "profile_id"),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    proficiency: Mapped[SkillProficiency] = mapped_column(
        Enum(SkillProficiency, native_enum=False, length=24),
        default=SkillProficiency.UNKNOWN,
        nullable=False,
    )
    years_experience: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    profile: Mapped["CandidateProfile"] = relationship(back_populates="skills")


class Resume(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Resume document metadata, extraction state, and version tracking."""

    __tablename__ = "resumes"
    __table_args__ = (
        Index("ix_resumes_profile_active", "profile_id", "is_active"),
        Index("ix_resumes_user_active", "user_id", "is_active"),
        Index("ix_resumes_user_hash", "user_id", "content_hash"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    version_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    byte_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    extraction_status: Mapped[ResumeExtractionStatus] = mapped_column(
        Enum(ResumeExtractionStatus, native_enum=False, length=24),
        default=ResumeExtractionStatus.PENDING,
        server_default=ResumeExtractionStatus.PENDING.value,
        nullable=False,
    )
    extraction_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_data_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    profile: Mapped["CandidateProfile"] = relationship(back_populates="resumes")
    extracted_skills: Mapped[list["ResumeSkill"]] = relationship(
        back_populates="resume",
        cascade="all, delete-orphan",
        order_by="ResumeSkill.normalized_name",
    )
    skill_gap_analyses: Mapped[list["SkillGapAnalysis"]] = relationship(
        back_populates="resume",
        cascade="all, delete-orphan",
    )

