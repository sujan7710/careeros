"""Candidate profile and skill request/response schemas."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import EducationStatus, OpportunityCategory, SkillProficiency
from app.schemas.common import ORMModel


class SkillInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    proficiency: SkillProficiency = SkillProficiency.UNKNOWN
    years_experience: Decimal | None = Field(default=None, ge=0, le=50)


class SkillResponse(ORMModel):
    id: uuid.UUID
    name: str
    category: str | None
    proficiency: SkillProficiency
    years_experience: Decimal | None
    created_at: datetime


class CandidateProfileUpdate(BaseModel):
    """Full editable candidate profile payload (backward-compatible with PUT /profile)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    date_of_birth: date | None = None
    nationality: str | None = Field(default=None, max_length=100)
    home_state: str | None = Field(default=None, max_length=120)
    state_of_domicile: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=40)
    gender: str | None = Field(default=None, max_length=40)

    degree_level: str | None = Field(default=None, max_length=80)
    degree: str | None = Field(default=None, max_length=200)
    specialization: str | None = Field(default=None, max_length=200)
    university: str | None = Field(default=None, max_length=250)
    education_status: EducationStatus | None = None
    graduation_date: date | None = None
    expected_graduation_date: date | None = None
    result_availability_window: str | None = Field(default=None, max_length=160)
    cgpa: Decimal | None = Field(default=None, ge=0, le=100)
    cgpa_scale: Decimal = Field(default=Decimal("10.00"), gt=0, le=100)
    percentage: Decimal | None = Field(default=None, ge=0, le=100)
    active_backlogs: int | None = Field(default=None, ge=0, le=100)
    total_experience_months: int | None = Field(default=None, ge=0, le=720)
    certificates: list[str] = Field(default_factory=list)

    preferred_roles: list[str] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list)
    preferred_gov_categories: list[OpportunityCategory] = Field(default_factory=list)
    min_compensation_annual: Decimal | None = Field(default=None, ge=0)
    compensation_currency: str = Field(default="INR", min_length=3, max_length=10)

    monitoring_daily_digest: bool = True
    monitoring_urgent_alerts: bool = True
    urgent_alert_days_before: int = Field(default=7, ge=1, le=60)

    skills: list[SkillInput] | None = None

    @field_validator("email", mode="before")
    @classmethod
    def empty_email_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("preferred_roles", "preferred_locations", "certificates")
    @classmethod
    def dedupe_non_empty_strings(cls, items: list[str]) -> list[str]:
        seen: set[str] = set()
        cleaned: list[str] = []
        for item in items:
            stripped = item.strip()
            if stripped and stripped.lower() not in seen:
                seen.add(stripped.lower())
                cleaned.append(stripped)
        return cleaned

    @field_validator("compensation_currency")
    @classmethod
    def uppercase_currency(cls, value: str) -> str:
        return value.upper().strip()


class CandidateProfilePatch(BaseModel):
    """Partial update payload for PATCH /api/v1/candidate-profile."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    date_of_birth: date | None = None
    nationality: str | None = Field(default=None, max_length=100)
    home_state: str | None = Field(default=None, max_length=120)
    state_of_domicile: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=40)
    gender: str | None = Field(default=None, max_length=40)

    degree_level: str | None = Field(default=None, max_length=80)
    degree: str | None = Field(default=None, max_length=200)
    specialization: str | None = Field(default=None, max_length=200)
    university: str | None = Field(default=None, max_length=250)
    education_status: EducationStatus | None = None
    graduation_date: date | None = None
    expected_graduation_date: date | None = None
    result_availability_window: str | None = Field(default=None, max_length=160)
    cgpa: Decimal | None = Field(default=None, ge=0, le=100)
    cgpa_scale: Decimal | None = Field(default=None, gt=0, le=100)
    percentage: Decimal | None = Field(default=None, ge=0, le=100)
    active_backlogs: int | None = Field(default=None, ge=0, le=100)
    total_experience_months: int | None = Field(default=None, ge=0, le=720)
    certificates: list[str] | None = None

    preferred_roles: list[str] | None = None
    preferred_locations: list[str] | None = None
    preferred_gov_categories: list[OpportunityCategory] | None = None
    min_compensation_annual: Decimal | None = Field(default=None, ge=0)
    compensation_currency: str | None = Field(default=None, min_length=3, max_length=10)

    monitoring_daily_digest: bool | None = None
    monitoring_urgent_alerts: bool | None = None
    urgent_alert_days_before: int | None = Field(default=None, ge=1, le=60)

    skills: list[SkillInput] | None = None

    @field_validator("email", mode="before")
    @classmethod
    def empty_email_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("preferred_roles", "preferred_locations", "certificates")
    @classmethod
    def dedupe_optional_strings(cls, items: list[str] | None) -> list[str] | None:
        if items is None:
            return None
        seen: set[str] = set()
        cleaned: list[str] = []
        for item in items:
            stripped = item.strip()
            if stripped and stripped.lower() not in seen:
                seen.add(stripped.lower())
                cleaned.append(stripped)
        return cleaned

    @field_validator("compensation_currency")
    @classmethod
    def uppercase_optional_currency(cls, value: str | None) -> str | None:
        return value.upper().strip() if value is not None else None


class CandidateProfileResponse(ORMModel):
    id: uuid.UUID
    profile_key: str
    profile_version: int
    full_name: str | None
    email: str | None
    phone: str | None
    date_of_birth: date | None
    nationality: str | None
    home_state: str | None
    state_of_domicile: str | None
    category: str | None
    gender: str | None
    degree_level: str | None
    degree: str | None
    specialization: str | None
    university: str | None
    education_status: EducationStatus | None
    graduation_date: date | None
    expected_graduation_date: date | None
    result_availability_window: str | None
    cgpa: Decimal | None
    cgpa_scale: Decimal
    percentage: Decimal | None
    active_backlogs: int | None
    total_experience_months: int | None
    certificates: list[str]
    preferred_roles: list[str]
    preferred_locations: list[str]
    preferred_gov_categories: list[str]
    min_compensation_annual: Decimal | None
    compensation_currency: str
    monitoring_daily_digest: bool
    monitoring_urgent_alerts: bool
    urgent_alert_days_before: int
    skills: list[SkillResponse]
    created_at: datetime
    updated_at: datetime
