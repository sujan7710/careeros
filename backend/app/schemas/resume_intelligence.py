"""Pydantic v2 schemas for Milestone 5 resume management, skill review, and skill gap analysis."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    ResumeExtractionStatus,
    SkillConfirmationStatus,
    SkillGapStatus,
    SkillProficiency,
    SkillRequirementLevel,
)
from app.schemas.common import ORMModel, PaginatedResponse


class ResumeSkillCounts(BaseModel):
    total: int = 0
    confirmed: int = 0
    pending: int = 0
    rejected: int = 0


class ResumeSummaryResponse(ORMModel):
    """Public resume summary — intentionally NEVER exposes internal `storage_uri`."""

    id: uuid.UUID
    version_number: int
    title: str
    version_label: str | None
    file_name: str
    content_hash: str | None
    byte_size: int | None
    mime_type: str | None
    extraction_status: ResumeExtractionStatus
    extraction_method: str | None
    parser_version: str | None
    page_count: int | None
    extraction_error: str | None
    is_active: bool
    skill_counts: ResumeSkillCounts = Field(default_factory=ResumeSkillCounts)
    created_at: datetime
    updated_at: datetime


class ResumeListResponse(PaginatedResponse):
    items: list[ResumeSummaryResponse]


class ResumeParsedResponse(BaseModel):
    id: uuid.UUID
    version_number: int
    title: str
    extraction_status: ResumeExtractionStatus
    extraction_method: str | None
    parser_version: str | None
    page_count: int | None
    extraction_error: str | None
    extracted_text: str | None
    parsed_data: dict[str, Any]
    metadata: dict[str, Any]


class ResumeSkillResponse(ORMModel):
    id: uuid.UUID
    resume_id: uuid.UUID
    original_text: str
    normalized_name: str
    category: str
    is_explicit: bool
    page_number: int | None
    evidence_text: str | None
    confidence_score: Decimal | None
    confirmation_status: SkillConfirmationStatus
    confirmed_at: datetime | None
    candidate_skill_id: uuid.UUID | None
    created_at: datetime


class ResumeSkillConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proficiency: SkillProficiency = SkillProficiency.UNKNOWN


class ResumeCompareSide(BaseModel):
    id: uuid.UUID
    title: str
    version_number: int
    extraction_status: ResumeExtractionStatus
    page_count: int | None
    skill_count: int
    section_counts: dict[str, int]


class ResumeComparisonResponse(BaseModel):
    left: ResumeCompareSide
    right: ResumeCompareSide
    shared_skills: list[str]
    only_in_left: list[str]
    only_in_right: list[str]


class SkillGapAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resume_id: uuid.UUID
    opportunity_id: uuid.UUID
    recruitment_post_id: uuid.UUID | None = None


class SkillGapItemResponse(ORMModel):
    id: uuid.UUID
    requirement_text: str
    normalized_skill: str | None
    requirement_level: SkillRequirementLevel
    status: SkillGapStatus
    explanation: str
    opportunity_evidence: str | None
    resume_evidence: str | None
    resume_page_number: int | None
    source_skill_id: uuid.UUID | None


class SkillGapAnalysisResponse(ORMModel):
    id: uuid.UUID
    resume_id: uuid.UUID
    opportunity_id: uuid.UUID
    recruitment_post_id: uuid.UUID | None
    analyzer_version: str
    summary_counts_json: dict[str, int]
    overall_note: str
    analyzed_at: datetime
    items: list[SkillGapItemResponse] = []


class SkillGapAnalysisListResponse(PaginatedResponse):
    items: list[SkillGapAnalysisResponse]

