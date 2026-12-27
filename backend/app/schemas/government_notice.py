"""Pydantic v2 structured schemas for government recruitment extraction, evidence, and corrigenda."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import (
    DocumentExtractionStatus,
    FieldVerificationStatus,
    NotificationRelationshipType,
    OpportunityCategory,
    OpportunityStatus,
)
from app.schemas.common import ORMModel, PaginatedResponse


class EvidenceRecord(BaseModel):
    """Provenance record for a single extracted recruitment field."""

    field: str
    value: Any = None
    source_document_id: uuid.UUID | None = None
    source_url: str
    page_number: int | None = None
    evidence_text: str
    extraction_method: str
    verification_status: FieldVerificationStatus = FieldVerificationStatus.UNVERIFIED
    confidence_score: Decimal | None = None


class StructuredPostExtraction(BaseModel):
    """Individual post extracted from a notification when pay or eligibility differs."""

    post_name: str
    post_code: str | None = None
    department: str | None = None
    vacancies_count: int | None = Field(default=None, ge=0)
    qualification_text: str | None = None
    required_degree: str | None = None
    required_specialization: str | None = None
    required_experience: str | None = None
    min_age: int | None = Field(default=None, ge=0)
    max_age: int | None = Field(default=None, ge=0)
    age_cutoff_date: date | None = None
    age_relaxations: dict[str, str] = Field(default_factory=dict)
    nationality_requirement: str | None = None
    domicile_requirement: str | None = None
    pay_level: str | None = None
    basic_pay: Decimal | None = Field(default=None, ge=0)
    pay_scale: str | None = None
    allowances_info: str | None = None
    currency: str | None = None
    evidence: list[EvidenceRecord] = Field(default_factory=list)


class StructuredRecruitmentExtraction(BaseModel):
    """Canonical structured extraction payload emitted by government portal parsers."""

    organization: str
    recruitment_title: str
    advertisement_number: str | None = None
    department: str | None = None
    job_category: OpportunityCategory
    post_names: list[str] = Field(default_factory=list)
    posts: list[StructuredPostExtraction] = Field(default_factory=list)
    vacancy_count: int | None = Field(default=None, ge=0)
    qualification_requirements: str | None = None
    required_degree: str | None = None
    required_subject: str | None = None
    required_experience: str | None = None
    min_age: int | None = Field(default=None, ge=0)
    max_age: int | None = Field(default=None, ge=0)
    age_cutoff_date: date | None = None
    age_relaxations: dict[str, str] = Field(default_factory=dict)
    nationality_requirement: str | None = None
    domicile_requirement: str | None = None
    publication_date: date | None = None
    application_opening_date: date | None = None
    application_closing_date: date | None = None
    fee_payment_deadline: date | None = None
    examination_date: date | None = None
    selection_process: list[str] = Field(default_factory=list)
    pay_level: str | None = None
    basic_pay: Decimal | None = Field(default=None, ge=0)
    pay_scale: str | None = None
    allowances: str | None = None
    currency: str | None = None
    official_application_link: str | None = None
    official_notification_link: str
    is_listing_page_fallback: bool = False
    corrigendum_references: list[dict[str, str]] = Field(default_factory=list)
    is_corrigendum: bool = False
    is_cancellation: bool = False
    relationship_type: NotificationRelationshipType | None = None
    evidence: list[EvidenceRecord] = Field(default_factory=list)


# --- API Response Schemas ---


class RecruitmentPostResponse(ORMModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    post_name: str
    post_code: str | None
    department: str | None
    vacancies_count: int | None
    qualification_text: str | None
    required_degree: str | None
    required_specialization: str | None
    required_experience: str | None
    min_age: int | None
    max_age: int | None
    age_cutoff_date: date | None
    age_relaxations_json: dict[str, Any]
    nationality_requirement: str | None
    domicile_requirement: str | None
    pay_level: str | None
    basic_pay: Decimal | None
    pay_scale: str | None
    allowances_info: str | None
    currency: str | None
    verification_status: FieldVerificationStatus


class FieldEvidenceResponse(ORMModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    recruitment_post_id: uuid.UUID | None
    source_document_id: uuid.UUID | None
    field_name: str
    extracted_value_text: str | None
    extracted_value_json: Any
    source_url: str
    page_number: int | None
    evidence_text: str
    extraction_method: str
    verification_status: FieldVerificationStatus
    confidence_score: Decimal | None
    created_at: datetime


class NotificationRelationshipResponse(ORMModel):
    id: uuid.UUID
    original_opportunity_id: uuid.UUID
    related_opportunity_id: uuid.UUID | None
    source_document_id: uuid.UUID | None
    relationship_type: NotificationRelationshipType
    title: str
    reference_url: str | None
    publication_date: date | None
    reference_text: str | None
    verification_status: FieldVerificationStatus
    created_at: datetime


class NotificationFieldChangeResponse(ORMModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    relationship_id: uuid.UUID | None
    recruitment_post_id: uuid.UUID | None
    evidence_id: uuid.UUID | None
    field_name: str
    previous_value_json: Any
    new_value_json: Any
    verification_status: FieldVerificationStatus
    detected_at: datetime


class GovernmentNoticeSummaryResponse(BaseModel):
    id: uuid.UUID
    title: str
    organization: str
    department: str | None
    category: OpportunityCategory
    advertisement_number: str | None
    source_url: str
    status: OpportunityStatus
    publication_date: date | None
    application_opening_date: date | None
    application_deadline: date | None
    fee_payment_deadline: date | None
    examination_date: date | None
    vacancies_count: int | None
    pay_level: str | None
    basic_pay: Decimal | None
    posts_count: int
    version_number: int
    has_corrigendum: bool
    has_conflict: bool
    document_status: DocumentExtractionStatus | None
    verification_status: FieldVerificationStatus
    first_seen_at: datetime
    last_seen_at: datetime


class GovernmentNoticeListResponse(PaginatedResponse):
    items: list[GovernmentNoticeSummaryResponse]


class GovernmentNoticeDetailResponse(GovernmentNoticeSummaryResponse):
    allowances_info: str | None
    eligibility_summary: str | None
    evidence_count: int
    changes_count: int
    relationships: list[NotificationRelationshipResponse] = Field(default_factory=list)
    posts: list[RecruitmentPostResponse] = Field(default_factory=list)


class GovernmentNoticeChangesResponse(BaseModel):
    opportunity_id: uuid.UUID
    relationships: list[NotificationRelationshipResponse]
    field_changes: list[NotificationFieldChangeResponse]


class ReprocessNoticeResponse(BaseModel):
    opportunity_id: uuid.UUID
    documents_processed: int
    evidence_added: int
    posts_upserted: int
    changes_detected: int
    conflicts_detected: int
    extraction_status: DocumentExtractionStatus | None

