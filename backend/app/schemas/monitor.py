"""Monitoring run and status schemas."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import MonitorRunStatus
from app.schemas.common import ORMModel, PaginatedResponse


class MonitorRunRequest(BaseModel):
    source_ids: list[uuid.UUID] | None = Field(
        default=None,
        description="Optional list of source UUIDs to check. If omitted, checks all active+reviewed sources.",
    )


class MonitorRunResponse(ORMModel):
    id: uuid.UUID
    trigger_type: str
    status: MonitorRunStatus
    started_at: datetime
    completed_at: datetime | None
    sources_targeted: int
    sources_succeeded: int
    sources_failed: int
    sources_skipped: int
    items_discovered: int
    items_new: int
    items_modified: int
    summary_json: dict[str, Any]
    error_message: str | None


class MonitorRunListResponse(PaginatedResponse):
    items: list[MonitorRunResponse]


class SourceErrorSummary(BaseModel):
    source_id: uuid.UUID
    source_name: str
    status: str
    http_status: int | None = None
    error_message: str | None = None
    checked_at: datetime | None = None


class MonitorStatusResponse(BaseModel):
    total_sources: int
    active_sources: int
    needs_review_sources: int
    total_documents: int
    ocr_required_documents: int
    sources_succeeded: int = 0
    sources_failed: int = 0
    items_discovered: int = 0
    items_new: int = 0
    items_updated: int = 0
    duplicate_opportunities: int = 0
    expired_opportunities: int = 0
    source_errors: list[SourceErrorSummary] = Field(default_factory=list)
    latest_run: MonitorRunResponse | None = None
    last_successful_check_at: datetime | None = None

