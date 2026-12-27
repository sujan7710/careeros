"""Application Tracker request/response Pydantic v2 schemas."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ApplicationStatus, ApplicationType, PriorityLevel
from app.schemas.common import ORMModel, PaginatedResponse


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    opportunity_id: uuid.UUID | None = None
    recruitment_post_id: uuid.UUID | None = None
    resume_id: uuid.UUID | None = None
    organization: str = Field(..., min_length=1, max_length=300)
    title: str = Field(..., min_length=1, max_length=500)
    application_type: ApplicationType = ApplicationType.PRIVATE_JOB
    status: ApplicationStatus = ApplicationStatus.INTERESTED
    priority: PriorityLevel = PriorityLevel.MEDIUM
    application_url: str | None = Field(default=None, max_length=2000)
    application_opening_date: date | None = None
    application_deadline: date | None = None
    fee_payment_deadline: date | None = None
    submission_date: date | None = None
    application_reference: str | None = Field(default=None, max_length=160)
    exam_date: date | None = None
    interview_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)


class ApplicationUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    organization: str | None = Field(default=None, min_length=1, max_length=300)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    application_type: ApplicationType | None = None
    resume_id: uuid.UUID | None = None
    status: ApplicationStatus | None = None
    priority: PriorityLevel | None = None
    application_url: str | None = Field(default=None, max_length=2000)
    application_opening_date: date | None = None
    application_deadline: date | None = None
    fee_payment_deadline: date | None = None
    submission_date: date | None = None
    application_reference: str | None = Field(default=None, max_length=160)
    exam_date: date | None = None
    interview_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)


class ApplicationResponse(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    profile_id: uuid.UUID
    opportunity_id: uuid.UUID | None
    recruitment_post_id: uuid.UUID | None
    resume_id: uuid.UUID | None = None
    application_type: ApplicationType
    title_snapshot: str
    organization_snapshot: str
    source_url_snapshot: str | None
    status: ApplicationStatus
    priority: PriorityLevel
    application_opening_date: date | None
    application_deadline: date | None
    fee_payment_deadline: date | None
    submission_date: date | None
    application_reference: str | None
    exam_date: date | None
    interview_date: date | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ApplicationListResponse(PaginatedResponse):
    items: list[ApplicationResponse]


class ApplicationSummaryResponse(BaseModel):
    total: int
    interested: int
    ready_to_apply: int
    applied_or_submitted: int
    upcoming_examinations: int
    upcoming_interviews: int
    selected: int
    rejected: int
    expired: int
    requiring_attention: int

