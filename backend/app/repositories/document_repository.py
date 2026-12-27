"""Repository layer for raw documents and immutable version chains."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.enums import DocumentExtractionStatus
from app.models.source import RawDocument


class DocumentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_documents(
        self,
        *,
        source_id: uuid.UUID | None = None,
        extraction_status: DocumentExtractionStatus | None = None,
        latest_only: bool = False,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[RawDocument], int]:
        conditions = []
        if source_id is not None:
            conditions.append(RawDocument.source_id == source_id)
        if extraction_status is not None:
            conditions.append(RawDocument.extraction_status == extraction_status)
        if latest_only:
            conditions.append(RawDocument.is_latest.is_(True))
        if search:
            term = f"%{search.strip()}%"
            conditions.append(
                RawDocument.document_title.ilike(term) | RawDocument.source_url.ilike(term)
            )

        count_stmt = select(func.count(RawDocument.id))
        stmt = select(RawDocument).options(joinedload(RawDocument.source))
        if conditions:
            count_stmt = count_stmt.where(*conditions)
            stmt = stmt.where(*conditions)

        total = int(self.db.scalar(count_stmt) or 0)
        items = list(
            self.db.scalars(
                stmt.order_by(RawDocument.fetched_at.desc()).limit(limit).offset(offset)
            )
            .unique()
            .all()
        )
        return items, total

    def get_by_id(self, document_id: uuid.UUID) -> RawDocument | None:
        stmt = (
            select(RawDocument)
            .where(RawDocument.id == document_id)
            .options(joinedload(RawDocument.source))
        )
        return self.db.scalars(stmt).unique().first()

    def get_by_source_and_hash(
        self, source_id: uuid.UUID, content_hash: str
    ) -> RawDocument | None:
        stmt = select(RawDocument).where(
            RawDocument.source_id == source_id,
            RawDocument.content_hash == content_hash,
        )
        return self.db.scalars(stmt).first()

    def get_latest_for_url(self, source_id: uuid.UUID, source_url: str) -> RawDocument | None:
        stmt = (
            select(RawDocument)
            .where(
                RawDocument.source_id == source_id,
                RawDocument.source_url == source_url,
            )
            .order_by(RawDocument.version_number.desc(), RawDocument.fetched_at.desc())
        )
        return self.db.scalars(stmt).first()

    def list_versions_for_document(self, doc: RawDocument) -> list[RawDocument]:
        stmt = (
            select(RawDocument)
            .where(
                RawDocument.source_id == doc.source_id,
                RawDocument.source_url == doc.source_url,
            )
            .order_by(RawDocument.version_number.desc(), RawDocument.fetched_at.desc())
        )
        return list(self.db.scalars(stmt).all())

