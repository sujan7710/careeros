"""Repository layer for opportunities and related history/rules/events."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database.base import utc_now
from app.models.enums import (
    GeographicScope,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PayStatus,
    PipelineType,
    WorkMode,
)
from app.models.opportunity import Opportunity

CORE_ENGINEERING_DEPARTMENTS = frozenset(
    {
        "Electrical Engineering",
        "Electronics / ECE",
        "Semiconductor / VLSI",
        "Mechanical Engineering",
        "Automotive Engineering",
        "Manufacturing / Production",
        "Civil Engineering",
        "Chemical Engineering",
        "Aerospace Engineering",
    }
)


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
        work_mode: WorkMode | None = None,
        source_id: uuid.UUID | None = None,
        state: str | None = None,
        department: str | None = None,
        organization: str | None = None,
        search: str | None = None,
        closing_within_days: int | None = None,
        core_engineering_only: bool = False,
        data_ai_only: bool = False,
        # JSON metadata filters (applied cleanly in Python for cross-dialect PG16/SQLite parity)
        experience_category: str | None = None,
        graduation_year: int | None = None,
        fresher_only: bool = False,
        internship_only: bool = False,
        graduate_programme_only: bool = False,
        specialization: str | None = None,
        sort: str = "deadline",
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
        if internship_only:
            conditions.append(Opportunity.opportunity_type == OpportunityType.INTERNSHIP)
        if status is not None:
            conditions.append(Opportunity.status == status)
        if pay_status is not None:
            conditions.append(Opportunity.pay_status == pay_status)
        if geographic_scope is not None:
            conditions.append(Opportunity.geographic_scope == geographic_scope)
        if work_mode is not None:
            conditions.append(Opportunity.work_mode == work_mode)
        if source_id is not None:
            conditions.append(Opportunity.source_id == source_id)
        if state:
            conditions.append(Opportunity.state.ilike(f"%{state.strip()}%"))
        if department:
            conditions.append(Opportunity.department == department.strip())
        if core_engineering_only:
            conditions.append(Opportunity.department.in_(CORE_ENGINEERING_DEPARTMENTS))
        if data_ai_only:
            conditions.append(Opportunity.department == "Data Science / Data Analytics / AI / ML")
        if organization:
            conditions.append(Opportunity.organization.ilike(f"%{organization.strip()}%"))
        if closing_within_days is not None and closing_within_days > 0:
            now = utc_now()
            conditions.append(Opportunity.application_deadline_at.is_not(None))
            conditions.append(Opportunity.application_deadline_at >= now)
            conditions.append(
                Opportunity.application_deadline_at <= now + timedelta(days=closing_within_days)
            )
        if search:
            term = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Opportunity.title.ilike(term),
                    Opportunity.organization.ilike(term),
                    Opportunity.location_text.ilike(term),
                    Opportunity.advertisement_number.ilike(term),
                    Opportunity.department.ilike(term),
                )
            )

        needs_meta_filter = any(
            (
                experience_category,
                graduation_year is not None,
                fresher_only,
                graduate_programme_only,
                specialization,
                sort == "fresher_priority",
            )
        )

        stmt = select(Opportunity).options(joinedload(Opportunity.source))
        if conditions:
            stmt = stmt.where(*conditions)

        if not needs_meta_filter:
            count_stmt = select(func.count(Opportunity.id))
            if conditions:
                count_stmt = count_stmt.where(*conditions)
            total = int(self.db.scalar(count_stmt) or 0)
            order_cols = (
                (Opportunity.last_seen_at.desc(), Opportunity.published_at.desc().nullslast())
                if sort == "recent"
                else (
                    Opportunity.application_deadline_at.asc().nullslast(),
                    Opportunity.last_seen_at.desc(),
                )
            )
            items = list(
                self.db.scalars(stmt.order_by(*order_cols).limit(limit).offset(offset))
                .unique()
                .all()
            )
            return items, total

        # Metadata filtering path (safe across both PostgreSQL 16 and SQLite)
        rows = list(self.db.scalars(stmt).unique().all())
        filtered: list[Opportunity] = []
        spec_term = specialization.strip().lower() if specialization else None
        exp_cat_target = experience_category.strip().upper() if experience_category else None

        for opp in rows:
            meta = opp.metadata_json or {}
            if exp_cat_target and str(meta.get("experience_category") or "UNKNOWN").upper() != exp_cat_target:
                continue
            if fresher_only and not bool(meta.get("is_fresher_friendly")) and opp.opportunity_type != OpportunityType.INTERNSHIP:
                continue
            if graduate_programme_only and not bool(meta.get("is_graduate_programme")):
                continue
            if graduation_year is not None:
                gyears = meta.get("graduation_years") or []
                if graduation_year not in gyears:
                    continue
            if spec_term:
                opp_spec = str(meta.get("specialization") or "").lower()
                opp_skills = [str(s).lower() for s in (meta.get("required_skills") or [])]
                if spec_term not in opp_spec and not any(spec_term in s for s in opp_skills):
                    continue
            filtered.append(opp)

        if sort == "fresher_priority":
            _rank = {
                "INTERNSHIP": 0,
                "FRESHER_0Y": 1,
                "ENTRY_0_1Y": 2,
                "EARLY_0_2Y": 3,
                "JUNIOR_1_3Y": 4,
                "UNKNOWN": 5,
                "EXPERIENCED_3PLUS": 6,
            }
            filtered.sort(
                key=lambda o: (
                    0 if o.status == OpportunityStatus.ACTIVE else 1,
                    _rank.get(str((o.metadata_json or {}).get("experience_category") or "UNKNOWN"), 5),
                    0 if bool((o.metadata_json or {}).get("is_fresher_friendly")) else 1,
                    -(o.last_seen_at.timestamp() if o.last_seen_at else 0.0),
                )
            )
        elif sort == "recent":
            filtered.sort(
                key=lambda o: (-(o.last_seen_at.timestamp() if o.last_seen_at else 0.0),)
            )
        else:
            filtered.sort(
                key=lambda o: (
                    0 if o.application_deadline_at is not None else 1,
                    o.application_deadline_at.timestamp() if o.application_deadline_at else 0.0,
                    -(o.last_seen_at.timestamp() if o.last_seen_at else 0.0),
                )
            )

        return filtered[offset : offset + limit], len(filtered)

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
