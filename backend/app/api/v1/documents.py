"""Raw document archive and immutable version history API routes."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.session import get_db
from app.models.enums import DocumentExtractionStatus
from app.repositories.document_repository import DocumentRepository
from app.schemas.document import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentSummaryResponse,
    DocumentVersionsResponse,
)

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.get("", response_model=DocumentListResponse, summary="List archived raw documents")
def list_documents(
    source_id: uuid.UUID | None = None,
    extraction_status: DocumentExtractionStatus | None = None,
    latest_only: bool = False,
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    repo = DocumentRepository(db)
    rows, total = repo.list_documents(
        source_id=source_id,
        extraction_status=extraction_status,
        latest_only=latest_only,
        search=search,
        limit=limit,
        offset=offset,
    )
    items: list[DocumentSummaryResponse] = []
    for doc in rows:
        schema = DocumentSummaryResponse.model_validate(doc)
        schema.source_name = doc.source.name if doc.source else None
        items.append(schema)
    return DocumentListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get full metadata and extracted text for an archived document",
)
def get_document(
    document_id: uuid.UUID, db: Session = Depends(get_db)
) -> DocumentDetailResponse:
    repo = DocumentRepository(db)
    doc = repo.get_by_id(document_id)
    if doc is None:
        raise NotFoundError(f"Document {document_id} was not found.")
    detail = DocumentDetailResponse.model_validate(doc)
    detail.source_name = doc.source.name if doc.source else None
    return detail


@router.get(
    "/{document_id}/versions",
    response_model=DocumentVersionsResponse,
    summary="List immutable versions captured for the same source document URL",
)
def get_document_versions(
    document_id: uuid.UUID, db: Session = Depends(get_db)
) -> DocumentVersionsResponse:
    repo = DocumentRepository(db)
    doc = repo.get_by_id(document_id)
    if doc is None:
        raise NotFoundError(f"Document {document_id} was not found.")
    versions = repo.list_versions_for_document(doc)
    items = [DocumentSummaryResponse.model_validate(v) for v in versions]
    return DocumentVersionsResponse(
        document_id=doc.id,
        source_url=doc.source_url,
        items=items,
        total=len(items),
        limit=len(items),
        offset=0,
    )

