"""Pydantic v2 schemas for Milestone 7 matching, recommendations, feedback, and analytics."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    EligibilityStatus,
    PriorityLevel,
    RecommendationFeedbackType,
    RecommendationStatus,
    RecommendationType,
)
from app.schemas.common import ORMModel, PaginatedResponse


class JobMatchResponse(BaseModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    opportunity_title: str | None = None
    organization: str | None = None
    pipeline: str | None = None
    match_score: Decimal | None
    coverage_pct: Decimal | None
    eligibility_status: EligibilityStatus
    scoring_version: str
    profile_version: int
    opportunity_version: int
    is_stale: bool
    score_breakdown_json: dict[str, Any]
    unknown_factors_json: list[str]
    explanation_json: dict[str, Any]
    evaluated_at: datetime


class JobMatchListResponse(PaginatedResponse):
    items: list[JobMatchResponse]


class MatchRecalculateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    only_stale: bool = False
    batch_limit: int = Field(default=200, ge=1, le=500)


class RecommendationResponse(ORMModel):
    id: uuid.UUID
    rec_type: RecommendationType
    status: RecommendationStatus
    priority: PriorityLevel
    title: str
    description: str
    reason: str
    evidence_json: dict[str, Any]
    opportunity_id: uuid.UUID | None
    recruitment_post_id: uuid.UUID | None
    application_id: uuid.UUID | None
    related_skill: str | None
    algorithm_version: str
    expires_at: datetime | None
    viewed_at: datetime | None
    dismissed_at: datetime | None
    actioned_at: datetime | None
    feedback_type: RecommendationFeedbackType | None = None
    created_at: datetime


class RecommendationListResponse(PaginatedResponse):
    items: list[RecommendationResponse]


class RecommendationFeedbackRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    feedback_type: RecommendationFeedbackType
    comment: str | None = Field(default=None, max_length=1000)


class RecommendationFeedbackResponse(ORMModel):
    id: uuid.UUID
    recommendation_id: uuid.UUID
    feedback_type: RecommendationFeedbackType
    comment: str | None
    created_at: datetime
    updated_at: datetime

