"""Sources registry CRUD and manual monitoring check routes."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.database.session import get_db
from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    PipelineType,
    SourceReviewStatus,
)
from app.schemas.source import (
    SourceCheckListResponse,
    SourceCheckSummary,
    SourceCreate,
    SourceListResponse,
    SourceResponse,
    SourceUpdate,
)
from app.services.ingestion_service import IngestionService
from app.services.source_service import SourceService

router = APIRouter(prefix="/sources", tags=["Sources"])


@router.get("", response_model=SourceListResponse, summary="List configured opportunity sources")
def list_sources(
    pipeline: PipelineType | None = None,
    category: OpportunityCategory | None = None,
    connector_type: ConnectorType | None = None,
    review_status: SourceReviewStatus | None = None,
    is_active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SourceListResponse:
    service = SourceService(db)
    return service.list_sources(
        pipeline=pipeline,
        category=category,
        connector_type=connector_type,
        review_status=review_status,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.get("/{source_id}", response_model=SourceResponse, summary="Get a single source")
def get_source(source_id: uuid.UUID, db: Session = Depends(get_db)) -> SourceResponse:
    service = SourceService(db)
    return service.get_source(source_id)


@router.post(
    "",
    response_model=SourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new opportunity source",
)
def create_source(
    payload: SourceCreate, db: Session = Depends(get_db)
) -> SourceResponse:
    service = SourceService(db)
    return service.create_source(payload)


@router.patch("/{source_id}", response_model=SourceResponse, summary="Update source settings")
def update_source(
    source_id: uuid.UUID,
    payload: SourceUpdate,
    db: Session = Depends(get_db),
) -> SourceResponse:
    service = SourceService(db)
    return service.update_source(source_id, payload)


@router.post(
    "/{source_id}/check",
    response_model=SourceCheckSummary,
    summary="Trigger an immediate check for one source via the shared ingestion orchestrator",
)
async def check_source_now(
    source_id: uuid.UUID,
    allow_unreviewed: bool = Query(
        default=False,
        description="Explicitly allow checking a source whose review_status is not ACTIVE.",
    ),
    db: Session = Depends(get_db),
) -> SourceCheckSummary:
    service = IngestionService(db)
    source = service.source_repo.get_by_id(source_id)
    if source is None:
        raise NotFoundError(f"Source {source_id} was not found.")
    if source.review_status != SourceReviewStatus.ACTIVE and not allow_unreviewed:
        raise ConflictError(
            f"Source '{source.name}' has review_status={source.review_status.value}. "
            "Approve it or pass allow_unreviewed=true for an explicit review check."
        )
    check = await service.check_source(source)
    return SourceCheckSummary.model_validate(check)


@router.get(
    "/{source_id}/checks",
    response_model=SourceCheckListResponse,
    summary="List monitoring check history for a source",
)
def list_source_checks(
    source_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SourceCheckListResponse:
    service = SourceService(db)
    return service.list_source_checks(source_id, limit=limit, offset=offset)
