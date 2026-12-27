"""Business logic for source registry management and check history."""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.collectors.http_client import validate_public_url
from app.core.exceptions import ConflictError, NotFoundError
from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    PipelineType,
    SourceReviewStatus,
)
from app.models.source import Source
from app.repositories.source_repository import SourceRepository
from app.schemas.source import (
    SourceCheckListResponse,
    SourceCheckSummary,
    SourceCreate,
    SourceListResponse,
    SourceResponse,
    SourceUpdate,
)

DEFAULT_CONNECTOR_KEYS: dict[ConnectorType, str] = {
    ConnectorType.GREENHOUSE: "greenhouse_public_api",
    ConnectorType.LEVER: "lever_public_api",
    ConnectorType.OFFICIAL_PORTAL: "official_government_portal",
    ConnectorType.OFFICIAL_PDF: "official_pdf",
    ConnectorType.GOVERNMENT_EXAM_CALENDAR: "government_exam_calendar",
}


class SourceService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = SourceRepository(db)

    def _to_response(self, source: Source, latest_check=None) -> SourceResponse:
        res = SourceResponse.model_validate(source)
        if latest_check is not None:
            res.latest_check = SourceCheckSummary.model_validate(latest_check)
        return res

    def list_sources(
        self,
        *,
        pipeline: PipelineType | None = None,
        category: OpportunityCategory | None = None,
        connector_type: ConnectorType | None = None,
        review_status: SourceReviewStatus | None = None,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> SourceListResponse:
        sources, total = self.repo.list_sources(
            pipeline=pipeline,
            category=category,
            connector_type=connector_type,
            review_status=review_status,
            is_active=is_active,
            limit=limit,
            offset=offset,
        )
        latest_checks = self.repo.get_latest_checks_by_source([source.id for source in sources])
        items = [self._to_response(s, latest_checks.get(s.id)) for s in sources]
        return SourceListResponse(items=items, total=total, limit=limit, offset=offset)

    def get_source(self, source_id: uuid.UUID) -> SourceResponse:
        source = self.repo.get_by_id(source_id)
        if source is None:
            raise NotFoundError(f"Source {source_id} was not found.")
        latest_checks = self.repo.get_latest_checks_by_source([source.id])
        return self._to_response(source, latest_checks.get(source.id))

    def create_source(self, payload: SourceCreate) -> SourceResponse:
        connector_key = payload.connector_key or DEFAULT_CONNECTOR_KEYS[payload.connector_type]
        if not payload.base_url.startswith(("https://", "http://")):
            raise ConflictError("Source base_url must start with http:// or https://.")
        try:
            validate_public_url(payload.base_url)
        except Exception as exc:
            raise ConflictError(f"Source base_url rejected by SSRF guard: {exc}") from exc

        source = Source(
            name=payload.name,
            organization=payload.organization,
            pipeline=payload.pipeline,
            source_type=payload.source_type,
            connector_type=payload.connector_type,
            connector_key=connector_key,
            category=payload.category,
            base_url=payload.base_url,
            robots_policy_url=payload.robots_policy_url,
            rate_limit_rpm=payload.rate_limit_rpm,
            request_timeout_seconds=payload.request_timeout_seconds,
            request_delay_seconds=payload.request_delay_seconds,
            check_interval_minutes=payload.check_interval_minutes,
            review_status=payload.review_status,
            is_active=payload.is_active,
            description=payload.description,
            config_json=payload.config_json,
        )
        self.db.add(source)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                f"A source named '{payload.name}' already exists for connector '{connector_key}'."
            ) from exc
        self.db.refresh(source)
        return self._to_response(source)

    def update_source(self, source_id: uuid.UUID, payload: SourceUpdate) -> SourceResponse:
        source = self.repo.get_by_id(source_id)
        if source is None:
            raise NotFoundError(f"Source {source_id} was not found.")

        updates = payload.model_dump(exclude_unset=True)
        if "base_url" in updates and updates["base_url"]:
            try:
                validate_public_url(updates["base_url"])
            except Exception as exc:
                raise ConflictError(f"Source base_url rejected by SSRF guard: {exc}") from exc
        for field, value in updates.items():
            setattr(source, field, value)

        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("Update violated source uniqueness constraint.") from exc
        self.db.refresh(source)
        latest_checks = self.repo.get_latest_checks_by_source([source.id])
        return self._to_response(source, latest_checks.get(source.id))

    def list_source_checks(
        self, source_id: uuid.UUID, *, limit: int = 25, offset: int = 0
    ) -> SourceCheckListResponse:
        source = self.repo.get_by_id(source_id)
        if source is None:
            raise NotFoundError(f"Source {source_id} was not found.")
        checks, total = self.repo.list_checks_for_source(source_id, limit=limit, offset=offset)
        items = [SourceCheckSummary.model_validate(c) for c in checks]
        return SourceCheckListResponse(items=items, total=total, limit=limit, offset=offset)
