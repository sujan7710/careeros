"""Raw document and version history schemas."""

import uuid
from datetime import datetime
from typing import Any

from app.models.enums import DocumentExtractionStatus
from app.schemas.common import ORMModel, PaginatedResponse


class DocumentSummaryResponse(ORMModel):
    id: uuid.UUID
    source_id: uuid.UUID
    source_name: str | None = None
    source_check_id: uuid.UUID | None
    parent_document_id: uuid.UUID | None
    source_url: str
    source_page_url: str | None
    document_title: str | None
    content_type: str | None
    content_hash: str
    storage_uri: str | None
    extraction_status: DocumentExtractionStatus
    version_number: int
    is_latest: bool
    http_status: int | None
    byte_size: int | None
    fetched_at: datetime


class DocumentDetailResponse(DocumentSummaryResponse):
    extracted_text: str | None
    http_etag: str | None
    http_last_modified: str | None
    headers_json: dict[str, Any]


class DocumentListResponse(PaginatedResponse):
    items: list[DocumentSummaryResponse]


class DocumentVersionsResponse(PaginatedResponse):
    document_id: uuid.UUID
    source_url: str
    items: list[DocumentSummaryResponse]
