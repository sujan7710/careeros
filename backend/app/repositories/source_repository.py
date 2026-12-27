"""Repository layer for sources and monitoring check history."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    PipelineType,
    SourceReviewStatus,
)
from app.models.source import MonitorRun, Source, SourceCheck


class SourceRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, source_id: uuid.UUID) -> Source | None:
        return self.db.get(Source, source_id)

    def get_by_connector_and_name(self, connector_key: str, name: str) -> Source | None:
        stmt = select(Source).where(
            Source.connector_key == connector_key, Source.name == name
        )
        return self.db.scalars(stmt).first()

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
    ) -> tuple[list[Source], int]:
        stmt = select(Source)
        count_stmt = select(func.count(Source.id))

        if pipeline is not None:
            stmt = stmt.where(Source.pipeline == pipeline)
            count_stmt = count_stmt.where(Source.pipeline == pipeline)
        if category is not None:
            stmt = stmt.where(Source.category == category)
            count_stmt = count_stmt.where(Source.category == category)
        if connector_type is not None:
            stmt = stmt.where(Source.connector_type == connector_type)
            count_stmt = count_stmt.where(Source.connector_type == connector_type)
        if review_status is not None:
            stmt = stmt.where(Source.review_status == review_status)
            count_stmt = count_stmt.where(Source.review_status == review_status)
        if is_active is not None:
            stmt = stmt.where(Source.is_active == is_active)
            count_stmt = count_stmt.where(Source.is_active == is_active)

        total = int(self.db.scalar(count_stmt) or 0)
        items = list(
            self.db.scalars(
                stmt.order_by(Source.pipeline, Source.category, Source.name)
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

    def list_enabled_for_monitoring(self) -> list[Source]:
        stmt = (
            select(Source)
            .where(
                Source.is_active.is_(True),
                Source.review_status == SourceReviewStatus.ACTIVE,
            )
            .order_by(Source.pipeline, Source.category, Source.name)
        )
        return list(self.db.scalars(stmt).all())

    def list_checks_for_source(
        self, source_id: uuid.UUID, *, limit: int = 25, offset: int = 0
    ) -> tuple[list[SourceCheck], int]:
        count_stmt = select(func.count(SourceCheck.id)).where(
            SourceCheck.source_id == source_id
        )
        total = int(self.db.scalar(count_stmt) or 0)
        items = list(
            self.db.scalars(
                select(SourceCheck)
                .where(SourceCheck.source_id == source_id)
                .order_by(SourceCheck.started_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

    def list_monitor_runs(
        self, *, limit: int = 25, offset: int = 0
    ) -> tuple[list[MonitorRun], int]:
        total = int(self.db.scalar(select(func.count(MonitorRun.id))) or 0)
        items = list(
            self.db.scalars(
                select(MonitorRun)
                .order_by(MonitorRun.started_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

    def get_latest_checks_by_source(self, source_ids: list) -> dict:
        if not source_ids:
            return {}
        # Portable latest-check lookup compatible with PostgreSQL and SQLite.
        subq = (
            select(
                SourceCheck.source_id,
                func.max(SourceCheck.started_at).label("max_started_at"),
            )
            .where(SourceCheck.source_id.in_(source_ids))
            .group_by(SourceCheck.source_id)
            .subquery()
        )
        stmt = select(SourceCheck).join(
            subq,
            (SourceCheck.source_id == subq.c.source_id)
            & (SourceCheck.started_at == subq.c.max_started_at),
        )
        checks = self.db.scalars(stmt).all()
        return {check.source_id: check for check in checks}

    def list_recent_checks(self, limit: int = 10) -> list[tuple[SourceCheck, Source]]:
        stmt = (
            select(SourceCheck, Source)
            .join(Source, SourceCheck.source_id == Source.id)
            .order_by(SourceCheck.started_at.desc())
            .limit(limit)
        )
        return list(self.db.execute(stmt).all())

    def count_sources(self) -> tuple[int, int]:
        total = int(self.db.scalar(select(func.count(Source.id))) or 0)
        active = int(
            self.db.scalar(select(func.count(Source.id)).where(Source.is_active.is_(True))) or 0
        )
        return total, active

