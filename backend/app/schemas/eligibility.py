"""Pydantic v2 schemas for deterministic eligibility evaluation and evidence verification."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import EligibilityStatus, FieldVerificationStatus
from app.schemas.common import ORMModel, PaginatedResponse


class VerifyEvidenceRequest(BaseModel):
    # extra="forbid" ensures clients cannot sneak in a spoofed reviewer_id.
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    new_status: FieldVerificationStatus = Field(
        default=FieldVerificationStatus.VERIFIED,
        description="Target status: VERIFIED, UNVERIFIED, or UNKNOWN.",
    )
    reviewer_notes: str | None = Field(default=None, max_length=1000)


class ResolveConflictRequest(BaseModel):
    # extra="forbid" ensures clients cannot spoof reviewer identity.
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    resolution_explanation: str = Field(..., min_length=5, max_length=2000)
    reviewer_notes: str | None = Field(default=None, max_length=1000)


class EvidenceVerificationActionResponse(ORMModel):
    id: uuid.UUID
    evidence_id: uuid.UUID
    opportunity_id: uuid.UUID
    source_document_id: uuid.UUID | None
    field_name: str
    action_type: str
    previous_status: FieldVerificationStatus
    new_status: FieldVerificationStatus
    reviewer_id: str
    reviewer_is_authenticated: bool
    reviewer_notes: str | None
    resolution_explanation: str | None
    selected_value_json: Any
    superseded_evidence_ids_json: list[str]
    created_at: datetime


class EvaluateEligibilityRequest(BaseModel):
    opportunity_id: uuid.UUID
    recruitment_post_id: uuid.UUID | None = None
    profile_key: str = "default"


class EligibilityCheckResponse(ORMModel):
    id: uuid.UUID
    field_name: str
    status: EligibilityStatus
    is_mandatory: bool
    reason: str
    candidate_value_json: Any
    required_value_json: Any
    evidence_ids_json: list[str]
    verification_status: FieldVerificationStatus


class EligibilityEvaluationResponse(ORMModel):
    id: uuid.UUID
    profile_id: uuid.UUID
    profile_version_id: uuid.UUID | None
    profile_version_number: int
    opportunity_id: uuid.UUID
    recruitment_post_id: uuid.UUID | None
    overall_status: EligibilityStatus
    rules_engine_version: str
    profile_snapshot_json: dict[str, Any]
    unknown_fields_json: list[str]
    conflicting_fields_json: list[str]
    evaluated_at: datetime
    checks: list[EligibilityCheckResponse] = Field(default_factory=list)


class EligibilityEvaluationListResponse(PaginatedResponse):
    items: list[EligibilityEvaluationResponse]

