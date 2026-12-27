"""Government notices, structured posts, field evidence, corrigenda, and reprocessing API routes."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.auth import User
from app.models.enums import OpportunityCategory
from app.schemas.eligibility import (
    EvidenceVerificationActionResponse,
    ResolveConflictRequest,
    VerifyEvidenceRequest,
)
from app.schemas.government_notice import (
    FieldEvidenceResponse,
    GovernmentNoticeChangesResponse,
    GovernmentNoticeDetailResponse,
    GovernmentNoticeListResponse,
    RecruitmentPostResponse,
    ReprocessNoticeResponse,
)
from app.schemas.opportunity import NotificationVersionResponse
from app.services.evidence_verification_service import EvidenceVerificationService
from app.services.government_intelligence_service import GovernmentIntelligenceService

router = APIRouter(prefix="/government-notices", tags=["Government Notices"])


@router.get(
    "",
    response_model=GovernmentNoticeListResponse,
    summary="List structured government recruitment notices with verification and corrigendum indicators",
)
def list_government_notices(
    category: OpportunityCategory | None = None,
    has_corrigendum: bool | None = None,
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> GovernmentNoticeListResponse:
    service = GovernmentIntelligenceService(db)
    return service.list_notices(
        category=category,
        has_corrigendum=has_corrigendum,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{notice_id}",
    response_model=GovernmentNoticeDetailResponse,
    summary="Retrieve structured notice details, posts, and linked corrigenda",
)
def get_government_notice(
    notice_id: uuid.UUID, db: Session = Depends(get_db)
) -> GovernmentNoticeDetailResponse:
    return GovernmentIntelligenceService(db).get_notice_detail(notice_id)


@router.get(
    "/{notice_id}/evidence",
    response_model=list[FieldEvidenceResponse],
    summary="List page-numbered source evidence records for extracted fields",
)
def get_government_notice_evidence(
    notice_id: uuid.UUID, db: Session = Depends(get_db)
) -> list[FieldEvidenceResponse]:
    return GovernmentIntelligenceService(db).list_evidence(notice_id)


@router.get(
    "/{notice_id}/versions",
    response_model=list[NotificationVersionResponse],
    summary="List append-only historical notification versions",
)
def get_government_notice_versions(
    notice_id: uuid.UUID, db: Session = Depends(get_db)
) -> list[NotificationVersionResponse]:
    versions = GovernmentIntelligenceService(db).list_versions(notice_id)
    return [NotificationVersionResponse.model_validate(v) for v in versions]


@router.get(
    "/{notice_id}/changes",
    response_model=GovernmentNoticeChangesResponse,
    summary="List corrigendum relationships and before/after field changes",
)
def get_government_notice_changes(
    notice_id: uuid.UUID, db: Session = Depends(get_db)
) -> GovernmentNoticeChangesResponse:
    return GovernmentIntelligenceService(db).list_changes(notice_id)


@router.get(
    "/{notice_id}/posts",
    response_model=list[RecruitmentPostResponse],
    summary="List individual posts extracted from the notification",
)
def get_government_notice_posts(
    notice_id: uuid.UUID, db: Session = Depends(get_db)
) -> list[RecruitmentPostResponse]:
    return GovernmentIntelligenceService(db).list_posts(notice_id)


@router.post(
    "/{notice_id}/reprocess",
    response_model=ReprocessNoticeResponse,
    summary="Idempotently re-extract page-numbered evidence from archived official PDFs",
)
def reprocess_government_notice(
    notice_id: uuid.UUID, db: Session = Depends(get_db)
) -> ReprocessNoticeResponse:
    return GovernmentIntelligenceService(db).reprocess_notice(notice_id)


@router.post(
    "/{notice_id}/evidence/{evidence_id}/verify",
    response_model=EvidenceVerificationActionResponse,
    summary="Manually verify or update status of an extracted evidence record using authenticated reviewer identity",
)
def verify_government_notice_evidence(
    notice_id: uuid.UUID,
    evidence_id: uuid.UUID,
    payload: VerifyEvidenceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceVerificationActionResponse:
    action = EvidenceVerificationService(db).verify_evidence(
        notice_id, evidence_id, payload, reviewer=current_user
    )
    return EvidenceVerificationActionResponse.model_validate(action)


@router.post(
    "/{notice_id}/evidence/{evidence_id}/resolve-conflict",
    response_model=EvidenceVerificationActionResponse,
    summary="Explicitly resolve conflicting official evidence using authenticated reviewer identity",
)
def resolve_government_notice_conflict(
    notice_id: uuid.UUID,
    evidence_id: uuid.UUID,
    payload: ResolveConflictRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceVerificationActionResponse:
    action = EvidenceVerificationService(db).resolve_conflict(
        notice_id, evidence_id, payload, reviewer=current_user
    )
    return EvidenceVerificationActionResponse.model_validate(action)

