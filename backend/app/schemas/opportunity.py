"""Opportunity, version history, exam event, and eligibility rule schemas."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
from app.schemas.common import ORMModel, PaginatedResponse


class NotificationVersionResponse(ORMModel):
    id: uuid.UUID
    version_number: int
    version_type: NotificationVersionType
    title: str
    source_url: str
    content_hash: str | None
    published_at: datetime | None
    change_summary: str | None
    recorded_at: datetime


class EligibilityRuleResponse(ORMModel):
    id: uuid.UUID
    rule_type: EligibilityRuleType
    operator: RuleOperator
    field_name: str | None
    value_json: dict[str, Any] | list[Any] | str | int | float | None
    description: str
    is_mandatory: bool
    source_excerpt: str | None
    status: VerificationStatus


class ExamEventResponse(ORMModel):
    id: uuid.UUID
    event_type: ExamEventType
    title: str
    event_date: date | None
    event_datetime_at: datetime | None
    end_datetime_at: datetime | None
    status: ExamEventStatus
    source_url: str | None
    notes: str | None


class OpportunitySummaryResponse(ORMModel):
    id: uuid.UUID
    source_id: uuid.UUID
    source_name: str | None = None
    external_id: str
    source_url: str
    pipeline: PipelineType
    opportunity_type: OpportunityType
    category: OpportunityCategory
    title: str
    organization: str
    department: str | None
    advertisement_number: str | None
    location_text: str | None
    state: str | None
    country: str | None
    work_mode: WorkMode
    geographic_scope: GeographicScope
    pay_status: PayStatus
    pay_currency: str | None
    compensation_min_annual: Decimal | None
    compensation_max_annual: Decimal | None
    pay_level: str | None
    basic_pay: Decimal | None
    allowances_info: str | None
    published_at: datetime | None
    application_start_at: datetime | None
    application_deadline_at: datetime | None
    fee_payment_deadline_at: datetime | None
    exam_date_at: datetime | None
    vacancies_count: int | None
    status: OpportunityStatus
    is_verified: bool
    first_seen_at: datetime
    last_seen_at: datetime
    current_version_number: int
    metadata_json: dict[str, Any] = {}


class OpportunityDetailResponse(OpportunitySummaryResponse):
    summary: str | None
    description_text: str | None
    compensation_raw: str | None
    eligibility_summary: str | None
    content_hash: str | None
    metadata_json: dict[str, Any]
    notification_versions: list[NotificationVersionResponse] = []
    eligibility_rules: list[EligibilityRuleResponse] = []
    exam_events: list[ExamEventResponse] = []


class OpportunityListResponse(PaginatedResponse):
    items: list[OpportunitySummaryResponse]

