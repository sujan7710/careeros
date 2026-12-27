"""Alert engine Pydantic v2 schemas."""

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AlertSeverity, AlertStatus, AlertType
from app.schemas.common import ORMModel, PaginatedResponse


class AlertUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: AlertStatus | None = None
    acknowledged: bool | None = None


class AlertResponse(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    alert_type: AlertType
    severity: AlertSeverity
    status: AlertStatus
    title: str
    message: str
    application_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    recruitment_notice_id: uuid.UUID | None
    event_date: date | None
    dedup_key: str | None
    read_at: datetime | None
    acknowledged_at: datetime | None
    dismissed_at: datetime | None
    metadata_json: dict[str, Any]
    created_at: datetime


class AlertListResponse(PaginatedResponse):
    items: list[AlertResponse]


class AlertSummaryResponse(BaseModel):
    total: int
    unread: int
    urgent: int
    acknowledged: int
    dismissed: int
    by_category: dict[str, int]


class AlertGenerateRequest(BaseModel):
    reference_date: date | None = Field(
        default=None,
        description="Optional IST calendar date override (used for deterministic verification/testing).",
    )


class AlertGenerateResponse(BaseModel):
    reference_date: date
    created_count: int
    skipped_duplicates: int
    by_category: dict[str, int]

