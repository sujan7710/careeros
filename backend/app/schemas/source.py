"""Source, source-check, and CRUD request/response schemas."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    PipelineType,
    SourceCheckStatus,
    SourceReviewStatus,
    SourceType,
)
from app.schemas.common import ORMModel, PaginatedResponse


class SourceCheckSummary(ORMModel):
    id: uuid.UUID
    source_id: uuid.UUID
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    status: SourceCheckStatus
    http_status: int | None
    items_discovered: int
    items_new: int
    items_updated: int
    items_modified: int
    error_message: str | None
    request_metadata: dict[str, Any] = {}


class SourceCheckListResponse(PaginatedResponse):
    items: list[SourceCheckSummary]


class SourceCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=2, max_length=200)
    organization: str | None = Field(default=None, max_length=250)
    pipeline: PipelineType
    source_type: SourceType
    connector_type: ConnectorType
    category: OpportunityCategory
    connector_key: str | None = Field(default=None, max_length=100)
    base_url: str = Field(..., min_length=8)
    robots_policy_url: str | None = None
    rate_limit_rpm: int = Field(default=20, ge=1, le=300)
    request_timeout_seconds: int = Field(default=20, ge=1, le=120)
    request_delay_seconds: float = Field(default=1.0, ge=0.0, le=60.0)
    check_interval_minutes: int = Field(default=1440, ge=5, le=10080)
    review_status: SourceReviewStatus = SourceReviewStatus.ACTIVE
    is_active: bool = True
    description: str | None = None
    config_json: dict[str, Any] = Field(default_factory=dict)


class SourceUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=200)
    organization: str | None = Field(default=None, max_length=250)
    base_url: str | None = Field(default=None, min_length=8)
    robots_policy_url: str | None = None
    rate_limit_rpm: int | None = Field(default=None, ge=1, le=300)
    request_timeout_seconds: int | None = Field(default=None, ge=1, le=120)
    request_delay_seconds: float | None = Field(default=None, ge=0.0, le=60.0)
    check_interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    review_status: SourceReviewStatus | None = None
    is_active: bool | None = None
    description: str | None = None
    config_json: dict[str, Any] | None = None


class SourceResponse(ORMModel):
    id: uuid.UUID
    name: str
    organization: str | None
    pipeline: PipelineType
    source_type: SourceType
    connector_type: ConnectorType | None
    review_status: SourceReviewStatus
    category: OpportunityCategory
    connector_key: str
    base_url: str
    robots_policy_url: str | None
    rate_limit_rpm: int
    request_timeout_seconds: int
    request_delay_seconds: float
    check_interval_minutes: int
    is_active: bool
    last_checked_at: datetime | None
    last_successful_check_at: datetime | None
    last_content_hash: str | None
    last_status: SourceCheckStatus | None
    description: str | None
    config_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    latest_check: SourceCheckSummary | None = None


class SourceListResponse(PaginatedResponse):
    items: list[SourceResponse]
