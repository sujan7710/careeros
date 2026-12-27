"""Aggregation service for dashboard summary metrics."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.enums import (
    AlertStatus,
    OpportunityCategory,
    OpportunityStatus,
    PipelineType,
    SourceCheckStatus,
    SourceReviewStatus,
)
from app.models.opportunity import Opportunity
from app.models.source import Source
from app.models.tracking import Alert, Application
from app.repositories.opportunity_repository import OpportunityRepository
from app.repositories.source_repository import SourceRepository
from app.schemas.dashboard import (
    CategoryCount,
    DashboardSummaryResponse,
    DepartmentCount,
    SourceActivityItem,
    SourceCount,
)


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.opp_repo = OpportunityRepository(db)
        self.source_repo = SourceRepository(db)

    def get_summary(self) -> DashboardSummaryResponse:
        now = utc_now()
        pipeline_counts = self.opp_repo.count_by_pipeline()
        private_count = pipeline_counts.get(PipelineType.PRIVATE, 0)
        govt_count = pipeline_counts.get(PipelineType.GOVERNMENT, 0)
        total_opps = private_count + govt_count

        category_counts = self.opp_repo.count_by_category()
        category_breakdown = [
            CategoryCount(category=cat, count=category_counts.get(cat, 0))
            for cat in OpportunityCategory
        ]
        department_breakdown = [
            DepartmentCount(department=dept, count=cnt)
            for dept, cnt in self.opp_repo.count_by_department()
        ]
        from app.services.department_classifier import classify_location_category

        source_breakdown = [
            SourceCount(source_id=sid, source_name=sname, count=cnt)
            for sid, sname, cnt in self.opp_repo.count_by_source()
        ]
        location_breakdown: dict[str, int] = {
            "INDIA": 0,
            "INTERNATIONAL_REMOTE": 0,
            "OTHER_INTERNATIONAL": 0,
            "UNKNOWN_LOCATION": 0,
        }
        for loc_row in self.db.scalars(select(Opportunity)).all():
            stored_cat = (loc_row.metadata_json or {}).get("location_category")
            if stored_cat in location_breakdown:
                location_breakdown[stored_cat] += 1
            elif loc_row.pipeline == PipelineType.GOVERNMENT:
                location_breakdown["INDIA"] += 1
            else:
                computed = classify_location_category(
                    loc_row.location_text, loc_row.work_mode.value, loc_row.country
                )
                location_breakdown[computed] += 1

        competitive_exams = self.opp_repo.count_competitive_exams()
        upcoming_7d = self.opp_repo.count_upcoming_deadlines(now, now + timedelta(days=7))
        upcoming_30d = self.opp_repo.count_upcoming_deadlines(now, now + timedelta(days=30))

        applications_tracked = int(
            self.db.scalar(select(func.count(Application.id))) or 0
        )
        unread_alerts = int(
            self.db.scalar(
                select(func.count(Alert.id)).where(
                    Alert.status.in_([AlertStatus.PENDING, AlertStatus.SENT])
                )
            )
            or 0
        )

        total_sources, active_sources = self.source_repo.count_sources()
        sources_needing_review = int(
            self.db.scalar(
                select(func.count(Source.id)).where(
                    Source.review_status == SourceReviewStatus.NEEDS_CONNECTOR_REVIEW
                )
            )
            or 0
        )
        sources_succeeded = int(
            self.db.scalar(
                select(func.count(Source.id)).where(
                    Source.last_status.in_([SourceCheckStatus.SUCCESS, SourceCheckStatus.PARTIAL])
                )
            )
            or 0
        )
        sources_failed = int(
            self.db.scalar(
                select(func.count(Source.id)).where(
                    Source.last_status.in_([SourceCheckStatus.FAILED, SourceCheckStatus.RATE_LIMITED])
                )
            )
            or 0
        )
        open_opportunities = int(
            self.db.scalar(
                select(func.count(Opportunity.id)).where(
                    Opportunity.status == OpportunityStatus.ACTIVE
                )
            )
            or 0
        )
        expired_opportunities = int(
            self.db.scalar(
                select(func.count(Opportunity.id)).where(
                    Opportunity.status == OpportunityStatus.EXPIRED
                )
            )
            or 0
        )
        deadline_unknown_opportunities = int(
            self.db.scalar(
                select(func.count(Opportunity.id)).where(
                    Opportunity.status == OpportunityStatus.UNKNOWN
                )
            )
            or 0
        )
        last_successful_ingestion_at = self.db.scalar(
            select(func.max(Source.last_successful_check_at))
        )
        recent_checks = self.source_repo.list_recent_checks(limit=10)

        if total_sources == 0:
            ingestion_state = "NO_SOURCES_CONFIGURED"
        elif total_opps > 0:
            ingestion_state = "OPPORTUNITIES_AVAILABLE"
        elif sources_failed > 0 and sources_succeeded == 0:
            ingestion_state = "COLLECTION_FAILED"
        elif len(recent_checks) == 0 and last_successful_ingestion_at is None:
            ingestion_state = "CONFIGURED_NOT_CHECKED"
        else:
            ingestion_state = "ZERO_RESULTS"

        activity = [
            SourceActivityItem(
                check_id=check.id,
                source_id=source.id,
                source_name=source.name,
                pipeline=source.pipeline,
                category=source.category,
                status=check.status,
                started_at=check.started_at,
                completed_at=check.completed_at,
                items_discovered=check.items_discovered,
                items_new=check.items_new,
                error_message=check.error_message,
            )
            for check, source in recent_checks
        ]

        return DashboardSummaryResponse(
            total_opportunities=total_opps,
            private_opportunities=private_count,
            government_opportunities=govt_count,
            competitive_exams=competitive_exams,
            upcoming_deadlines_7d=upcoming_7d,
            upcoming_deadlines_30d=upcoming_30d,
            applications_tracked=applications_tracked,
            active_sources=active_sources,
            total_sources=total_sources,
            unread_alerts=unread_alerts,
            sources_needing_review=sources_needing_review,
            sources_succeeded=sources_succeeded,
            sources_failed=sources_failed,
            open_opportunities=open_opportunities,
            expired_opportunities=expired_opportunities,
            deadline_unknown_opportunities=deadline_unknown_opportunities,
            last_successful_ingestion_at=last_successful_ingestion_at,
            ingestion_state=ingestion_state,
            category_breakdown=category_breakdown,
            department_breakdown=department_breakdown,
            source_breakdown=source_breakdown,
            location_breakdown=location_breakdown,
            latest_source_activity=activity,
            generated_at_utc=now,
        )

