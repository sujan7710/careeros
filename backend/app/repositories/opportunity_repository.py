"""Repository layer for opportunities and related history/rules/events."""

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.enums import (
    GeographicScope,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
)
from app.models.opportunity import Opportunity


class OpportunityRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_opportunities(
        self,
        *,
        pipeline: PipelineType | None = None,
        category: OpportunityCategory | None = None,
        opportunity_type: OpportunityType | None = None,
        status: OpportunityStatus | None = None,
        pay_status: PayStatus | None = None,
        geographic_scope: GeographicScope | None = None,
        state: str | None = None,
        department: str | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[Opportunity], int]:
        conditions = []
        if pipeline is not None:
            conditions.append(Opportunity.pipeline == pipeline)
        if category is not None:
            conditions.append(Opportunity.category == category)
        if opportunity_type is not None:
            conditions.append(Opportunity.opportunity_type == opportunity_type)
        if status is not None:
            conditions.append(Opportunity.status == status)
        if pay_status is not None:
            conditions.append(Opportunity.pay_status == pay_status)
        if geographic_scope is not None:
            conditions.append(Opportunity.geographic_scope == geographic_scope)
        if state:
            conditions.append(Opportunity.state.ilike(f"%{state.strip()}%"))
        if department:
            conditions.append(Opportunity.department == department.strip())
        if search:
            term = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Opportunity.title.ilike(term),
                    Opportunity.organization.ilike(term),
                    Opportunity.location_text.ilike(term),
                    Opportunity.advertisement_number.ilike(term),
                )
            )

        count_stmt = select(func.count(Opportunity.id))
        stmt = select(Opportunity).options(joinedload(Opportunity.source))
        if conditions:
            count_stmt = count_stmt.where(*conditions)
            stmt = stmt.where(*conditions)

        total = int(self.db.scalar(count_stmt) or 0)
        items = list(
            self.db.scalars(
                stmt.order_by(
                    Opportunity.application_deadline_at.asc().nullslast(),
                    Opportunity.last_seen_at.desc(),
                )
                .limit(limit)
                .offset(offset)
            ).unique().all()
        )
        return items, total

    def get_by_source_and_external_id(
        self, source_id: uuid.UUID, external_id: str
    ) -> Opportunity | None:
        stmt = select(Opportunity).where(
            Opportunity.source_id == source_id,
            Opportunity.external_id == external_id,
        )
        return self.db.scalars(stmt).first()

    def get_by_id(self, opportunity_id: uuid.UUID) -> Opportunity | None:
        stmt = (
            select(Opportunity)
            .where(Opportunity.id == opportunity_id)
            .options(
                joinedload(Opportunity.source),
                selectinload(Opportunity.notification_versions),
                selectinload(Opportunity.eligibility_rules),
                selectinload(Opportunity.exam_events),
            )
        )
        return self.db.scalars(stmt).unique().first()

    def count_by_pipeline(self) -> dict[PipelineType, int]:
        rows = self.db.execute(
            select(Opportunity.pipeline, func.count(Opportunity.id)).group_by(Opportunity.pipeline)
        ).all()
        return {pipeline: int(count) for pipeline, count in rows}

    def count_by_category(self) -> dict[OpportunityCategory, int]:
        rows = self.db.execute(
            select(Opportunity.category, func.count(Opportunity.id)).group_by(Opportunity.category)
        ).all()
        return {category: int(count) for category, count in rows}

    def count_by_department(self) -> list[tuple[str, int]]:
        rows = self.db.execute(
            select(Opportunity.department, func.count(Opportunity.id))
            .group_by(Opportunity.department)
        ).all()
        merged: dict[str, int] = {}
        for dept, count in rows:
            key = str(dept).strip() if dept and str(dept).strip() else "Other"
            merged[key] = merged.get(key, 0) + int(count)
        return sorted(merged.items(), key=lambda kv: kv[1], reverse=True)

    def count_by_source(self) -> list[tuple[uuid.UUID, str, int]]:
        from app.models.source import Source

        rows = self.db.execute(
            select(Source.id, Source.name, func.count(Opportunity.id))
            .join(Opportunity, Opportunity.source_id == Source.id)
            .group_by(Source.id, Source.name)
            .order_by(func.count(Opportunity.id).desc())
        ).all()
        return [(sid, str(sname), int(count)) for sid, sname, count in rows]

    def count_competitive_exams(self) -> int:
        return int(
            self.db.scalar(
                select(func.count(Opportunity.id)).where(
                    Opportunity.opportunity_type == OpportunityType.COMPETITIVE_EXAM
                )
            )
            or 0
        )

    def count_upcoming_deadlines(self, now_utc: datetime, until_utc: datetime) -> int:
        return int(
            self.db.scalar(
                select(func.count(Opportunity.id)).where(
                    Opportunity.status == OpportunityStatus.ACTIVE,
                    Opportunity.application_deadline_at.is_not(None),
                    Opportunity.application_deadline_at >= now_utc,
                    Opportunity.application_deadline_at <= until_utc,
                )
            )
            or 0
        )

