"""Aggregation service for dashboard summary metrics."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.enums import (
    AlertStatus,
    OpportunityCategory,
    OpportunityStatus,
    OpportunityType,
    PipelineType,
    SourceCheckStatus,
    SourceReviewStatus,
    SourceType,
    WorkMode,
)
from app.models.opportunity import Opportunity
from app.models.source import Source
from app.models.tracking import Alert, Application
from app.repositories.opportunity_repository import (
    CORE_ENGINEERING_DEPARTMENTS,
    OpportunityRepository,
)
from app.repositories.source_repository import SourceRepository
from app.schemas.dashboard import (
    CategoryCount,
    DashboardSummaryResponse,
    DepartmentCount,
    PortalDirectoryItem,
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
        experience_breakdown: dict[str, int] = {}
        specialization_breakdown: dict[str, int] = {}
        link_verification_breakdown: dict[str, int] = {}
        employer_counts: dict[str, int] = {}
        fresher_jobs = 0
        internships = 0
        graduate_programmes = 0
        core_eng_count = 0
        data_ai_count = 0
        remote_count = 0
        verified_app_links = 0
        links_needing_verification = 0
        batch_2026 = 0
        batch_2027 = 0
        unknown_elig = 0

        from app.services.application_links import is_bare_homepage, is_valid_http_url

        for opp_row in self.db.scalars(select(Opportunity)).all():
            meta = opp_row.metadata_json or {}
            employer_counts[opp_row.organization] = employer_counts.get(opp_row.organization, 0) + 1
            stored_cat = meta.get("location_category")
            if stored_cat in location_breakdown:
                location_breakdown[stored_cat] += 1
            elif opp_row.pipeline == PipelineType.GOVERNMENT:
                location_breakdown["INDIA"] += 1
            else:
                computed = classify_location_category(
                    opp_row.location_text, opp_row.work_mode.value, opp_row.country
                )
                location_breakdown[computed] += 1

            exp_cat = str(meta.get("experience_category") or "UNKNOWN")
            experience_breakdown[exp_cat] = experience_breakdown.get(exp_cat, 0) + 1
            if exp_cat == "UNKNOWN":
                unknown_elig += 1
            if bool(meta.get("is_fresher_friendly")) and opp_row.opportunity_type != OpportunityType.INTERNSHIP:
                fresher_jobs += 1
            if opp_row.opportunity_type == OpportunityType.INTERNSHIP or bool(meta.get("is_internship")):
                internships += 1
            if bool(meta.get("is_graduate_programme")):
                graduate_programmes += 1
            gyears = meta.get("graduation_years") or []
            if 2026 in gyears:
                batch_2026 += 1
            if 2027 in gyears:
                batch_2027 += 1
            if opp_row.department in CORE_ENGINEERING_DEPARTMENTS:
                core_eng_count += 1
            if opp_row.department == "Data Science / Data Analytics / AI / ML":
                data_ai_count += 1
            if opp_row.work_mode == WorkMode.REMOTE:
                remote_count += 1
            spec = str(meta.get("specialization") or "").strip()
            if spec and spec != "General / Unclassified":
                specialization_breakdown[spec] = specialization_breakdown.get(spec, 0) + 1
            lstatus = str(meta.get("application_link_status") or "SYNTACTICALLY_VALID")
            if lstatus == "AVAILABLE":
                lstatus = "SYNTACTICALLY_VALID"
            elif lstatus == "CLOSED":
                lstatus = "APPLICATION_CLOSED"
            link_verification_breakdown[lstatus] = link_verification_breakdown.get(lstatus, 0) + 1
            if lstatus in ("DESTINATION_VERIFIED", "APPLICATION_OPEN"):
                verified_app_links += 1
            elif lstatus in ("SYNTACTICALLY_VALID", "HTTP_REACHABLE", "VERIFICATION_UNAVAILABLE"):
                links_needing_verification += 1

        top10_src_sum = sum(s.count for s in source_breakdown[:10])
        top20_emp_sum = sum(sorted(employer_counts.values(), reverse=True)[:20])
        top10_src_pct = round(100.0 * top10_src_sum / total_opps, 2) if total_opps > 0 else 0.0
        top20_emp_pct = round(100.0 * top20_emp_sum / total_opps, 2) if total_opps > 0 else 0.0

        portal_rows = list(
            self.db.scalars(
                select(Source)
                .where(Source.source_type == SourceType.JOB_PORTAL)
                .order_by(Source.is_active.desc(), Source.name.asc())
            ).all()
        )
        portal_directory = [
            PortalDirectoryItem(
                name=s.name,
                organization=s.organization or s.name,
                base_url=s.base_url,
                portal_type=s.source_type.value,
                access_method=str((s.config_json or {}).get("access_method") or s.connector_key),
                authorization_status=str((s.config_json or {}).get("authorization_status") or "UNKNOWN"),
                country_coverage=str((s.config_json or {}).get("country_coverage") or "India"),
                portal_focus=(s.config_json or {}).get("portal_focus"),
                review_status=s.review_status.value,
            )
            for s in portal_rows
        ]
        top_specs = dict(
            sorted(specialization_breakdown.items(), key=lambda kv: kv[1], reverse=True)[:15]
        )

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
            fresher_jobs=fresher_jobs,
            internships=internships,
            graduate_programmes=graduate_programmes,
            core_engineering_opportunities=core_eng_count,
            data_ai_opportunities=data_ai_count,
            remote_opportunities=remote_count,
            verified_application_links=verified_app_links,
            links_needing_verification=links_needing_verification,
            batch_2026_opportunities=batch_2026,
            batch_2027_opportunities=batch_2027,
            unknown_eligibility=unknown_elig,
            top10_source_share_pct=top10_src_pct,
            top20_employer_share_pct=top20_emp_pct,
            last_successful_ingestion_at=last_successful_ingestion_at,
            ingestion_state=ingestion_state,
            category_breakdown=category_breakdown,
            department_breakdown=department_breakdown,
            source_breakdown=source_breakdown,
            location_breakdown=location_breakdown,
            experience_breakdown=experience_breakdown,
            specialization_breakdown=top_specs,
            link_verification_breakdown=link_verification_breakdown,
            portal_directory=portal_directory,
            latest_source_activity=activity,
            generated_at_utc=now,
        )

