"""Dashboard summary response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import OpportunityCategory, PipelineType, SourceCheckStatus


class CategoryCount(BaseModel):
    category: OpportunityCategory
    count: int


class DepartmentCount(BaseModel):
    department: str
    count: int


class SourceCount(BaseModel):
    source_id: uuid.UUID
    source_name: str
    count: int


class SourceActivityItem(BaseModel):
    check_id: uuid.UUID
    source_id: uuid.UUID
    source_name: str
    pipeline: PipelineType
    category: OpportunityCategory
    status: SourceCheckStatus
    started_at: datetime
    completed_at: datetime | None
    items_discovered: int
    items_new: int
    error_message: str | None


class DashboardSummaryResponse(BaseModel):
    total_opportunities: int
    private_opportunities: int
    government_opportunities: int
    competitive_exams: int
    upcoming_deadlines_7d: int
    upcoming_deadlines_30d: int
    applications_tracked: int
    active_sources: int
    total_sources: int
    unread_alerts: int
    sources_needing_review: int = 0
    sources_succeeded: int = 0
    sources_failed: int = 0
    open_opportunities: int = 0
    expired_opportunities: int = 0
    deadline_unknown_opportunities: int = 0
    last_successful_ingestion_at: datetime | None = None
    ingestion_state: str = "NO_SOURCES_CONFIGURED"
    category_breakdown: list[CategoryCount]
    department_breakdown: list[DepartmentCount] = []
    source_breakdown: list[SourceCount] = []
    location_breakdown: dict[str, int] = {}
    latest_source_activity: list[SourceActivityItem]
    generated_at_utc: datetime

