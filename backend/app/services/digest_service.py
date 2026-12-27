"""Daily Career Digest service (Asia/Kolkata, idempotent snapshots) + delivery interface."""

from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.auth import User
from app.models.eligibility import EligibilityEvaluation
from app.models.enums import (
    AlertType,
    ApplicationStatus,
    EligibilityStatus,
    PipelineType,
    SourceCheckStatus,
)
from app.models.government_intelligence import NotificationRelationship
from app.models.opportunity import Opportunity
from app.models.resume_intelligence import SkillGapAnalysis
from app.models.source import Source, SourceCheck
from app.models.tracking import Alert, Application, DailyDigest

IST = ZoneInfo("Asia/Kolkata")


class NotificationDeliveryChannel(ABC):
    """Extensible delivery interface for future email/webhook dispatch."""

    channel_name: str

    @abstractmethod
    def deliver(self, digest: DailyDigest) -> str:
        """Deliver a digest snapshot and return delivery status string."""


class InAppDeliveryChannel(NotificationDeliveryChannel):
    channel_name = "IN_APP"

    def deliver(self, _digest: DailyDigest) -> str:
        return "IN_APP_ONLY"


class EmailDeliveryChannel(NotificationDeliveryChannel):
    """Placeholder email adapter — never sends mail without configured credentials & opt-in."""

    channel_name = "EMAIL"

    def deliver(self, _digest: DailyDigest) -> str:
        return "EMAIL_DISABLED_NOT_CONFIGURED"


class DigestService:
    """Builds and persists idempotent daily career digests in Asia/Kolkata."""

    def __init__(
        self,
        db: Session,
        *,
        delivery_channel: NotificationDeliveryChannel | None = None,
    ) -> None:
        self.db = db
        self.delivery_channel = delivery_channel or InAppDeliveryChannel()

    def get_or_generate_digest(
        self,
        user: User,
        *,
        digest_date: date | None = None,
        force_refresh: bool = False,
    ) -> DailyDigest:
        target_date = digest_date or datetime.now(IST).date()

        existing = self.db.scalars(
            select(DailyDigest).where(
                DailyDigest.user_id == user.id,
                DailyDigest.digest_date == target_date,
            )
        ).first()
        if existing is not None and not force_refresh:
            return existing

        summary = self._build_summary_payload(user, target_date)
        if existing is not None:
            existing.summary_json = summary
            existing.generated_at = utc_now()
            existing.delivery_status = self.delivery_channel.deliver(existing)
            self.db.commit()
            self.db.refresh(existing)
            return existing

        digest = DailyDigest(
            user_id=user.id,
            digest_date=target_date,
            timezone="Asia/Kolkata",
            summary_json=summary,
            generated_at=utc_now(),
        )
        digest.delivery_status = self.delivery_channel.deliver(digest)
        self.db.add(digest)
        self.db.commit()
        self.db.refresh(digest)
        return digest

    def _build_summary_payload(self, user: User, target_date: date) -> dict[str, Any]:
        window_end = target_date + timedelta(days=7)
        since_utc = utc_now() - timedelta(days=1)

        # 1. New private/general opportunities
        new_opps = list(
            self.db.scalars(
                select(Opportunity)
                .where(
                    Opportunity.pipeline == PipelineType.PRIVATE,
                    Opportunity.first_seen_at >= since_utc,
                )
                .order_by(Opportunity.first_seen_at.desc())
                .limit(20)
            ).all()
        )

        # 2. Recent government recruitment notices
        gov_notices = list(
            self.db.scalars(
                select(Opportunity)
                .where(
                    Opportunity.pipeline == PipelineType.GOVERNMENT,
                    Opportunity.first_seen_at >= since_utc,
                )
                .order_by(Opportunity.first_seen_at.desc())
                .limit(20)
            ).all()
        )

        # 3-6. User tracked applications deadlines/exams/interviews
        apps = list(
            self.db.scalars(select(Application).where(Application.user_id == user.id)).all()
        )
        app_deadlines = [
            {
                "application_id": str(a.id),
                "title": a.title_snapshot,
                "organization": a.organization_snapshot,
                "date": a.application_deadline.isoformat(),
                "status": a.status.value,
            }
            for a in apps
            if a.application_deadline and target_date <= a.application_deadline <= window_end
        ]
        fee_deadlines = [
            {
                "application_id": str(a.id),
                "title": a.title_snapshot,
                "organization": a.organization_snapshot,
                "date": a.fee_payment_deadline.isoformat(),
                "status": a.status.value,
            }
            for a in apps
            if a.fee_payment_deadline and target_date <= a.fee_payment_deadline <= window_end
        ]
        upcoming_exams = [
            {
                "application_id": str(a.id),
                "title": a.title_snapshot,
                "organization": a.organization_snapshot,
                "date": a.exam_date.isoformat(),
            }
            for a in apps
            if a.exam_date and target_date <= a.exam_date <= window_end
        ]
        upcoming_interviews = [
            {
                "application_id": str(a.id),
                "title": a.title_snapshot,
                "organization": a.organization_snapshot,
                "date": a.interview_date.isoformat(),
            }
            for a in apps
            if a.interview_date and target_date <= a.interview_date <= window_end
        ]

        # 7. Corrigenda & updates
        rels = list(
            self.db.scalars(
                select(NotificationRelationship)
                .order_by(NotificationRelationship.created_at.desc())
                .limit(15)
            ).all()
        )
        corrigenda = [
            {
                "relationship_id": str(r.id),
                "opportunity_id": str(r.original_opportunity_id),
                "type": r.relationship_type.value,
                "title": r.title,
                "verification_status": r.verification_status.value,
            }
            for r in rels
        ]

        # 8. Applications requiring action
        action_needed = [
            {
                "application_id": str(a.id),
                "title": a.title_snapshot,
                "organization": a.organization_snapshot,
                "status": a.status.value,
            }
            for a in apps
            if a.status in (ApplicationStatus.FEE_PENDING, ApplicationStatus.ELIGIBILITY_REVIEW, ApplicationStatus.READY_TO_APPLY)
        ]

        # 9. Eligibility evaluation summary (verified eligible vs review required)
        latest_evals = list(
            self.db.scalars(
                select(EligibilityEvaluation)
                .order_by(EligibilityEvaluation.evaluated_at.desc())
                .limit(50)
            ).all()
        )
        seen_eval_targets: set[tuple] = set()
        verified_eligible: list[dict[str, Any]] = []
        requiring_review: list[dict[str, Any]] = []
        for ev in latest_evals:
            tkey = (ev.opportunity_id, ev.recruitment_post_id)
            if tkey in seen_eval_targets:
                continue
            seen_eval_targets.add(tkey)
            opp = self.db.get(Opportunity, ev.opportunity_id)
            item = {
                "evaluation_id": str(ev.id),
                "opportunity_id": str(ev.opportunity_id),
                "title": opp.title if opp else "Unknown",
                "overall_status": ev.overall_status.value,
                "unknown_fields": ev.unknown_fields_json,
                "conflicting_fields": ev.conflicting_fields_json,
            }
            if ev.overall_status == EligibilityStatus.ELIGIBLE:
                verified_eligible.append(item)
            elif ev.overall_status in (EligibilityStatus.NEEDS_REVIEW, EligibilityStatus.UNKNOWN):
                requiring_review.append(item)

        # Eligibility change alerts
        elig_alerts = list(
            self.db.scalars(
                select(Alert)
                .where(
                    Alert.user_id == user.id,
                    Alert.alert_type == AlertType.ELIGIBILITY_CHANGED,
                )
                .order_by(Alert.created_at.desc())
                .limit(10)
            ).all()
        )
        eligibility_changes = [
            {"alert_id": str(a.id), "title": a.title, "severity": a.severity.value}
            for a in elig_alerts
        ]

        # 10. Source monitoring issues
        failed_checks = list(
            self.db.scalars(
                select(SourceCheck)
                .where(SourceCheck.status == SourceCheckStatus.FAILED)
                .order_by(SourceCheck.started_at.desc())
                .limit(10)
            ).all()
        )
        source_issues = []
        for chk in failed_checks:
            src = self.db.get(Source, chk.source_id)
            source_issues.append(
                {
                    "source_id": str(chk.source_id),
                    "source_name": src.name if src else "Unknown source",
                    "error_message": chk.error_message,
                }
            )

        # 11. Persisted skill gap analysis highlights (only when analyses exist)
        recent_gaps = list(
            self.db.scalars(
                select(SkillGapAnalysis)
                .where(SkillGapAnalysis.user_id == user.id)
                .order_by(SkillGapAnalysis.analyzed_at.desc())
                .limit(10)
            ).all()
        )
        skill_gap_highlights = []
        seen_gap_opps: set[Any] = set()
        for ga in recent_gaps:
            if ga.opportunity_id in seen_gap_opps:
                continue
            seen_gap_opps.add(ga.opportunity_id)
            opp = self.db.get(Opportunity, ga.opportunity_id)
            skill_gap_highlights.append(
                {
                    "analysis_id": str(ga.id),
                    "opportunity_id": str(ga.opportunity_id),
                    "title": opp.title if opp else "Unknown opportunity",
                    "summary_counts": ga.summary_counts_json,
                    "analyzed_at": ga.analyzed_at.isoformat(),
                }
            )

        return {
            "digest_date": target_date.isoformat(),
            "timezone": "Asia/Kolkata",
            "new_opportunities": [
                {
                    "id": str(o.id),
                    "title": o.title,
                    "organization": o.organization,
                    "pay_status": o.pay_status.value,
                    "verification_status": "VERIFIED" if o.is_verified else "UNVERIFIED",
                }
                for o in new_opps
            ],
            "government_notices": [
                {
                    "id": str(o.id),
                    "title": o.title,
                    "organization": o.organization,
                    "category": o.category.value,
                    "verification_status": "VERIFIED" if o.is_verified else "UNVERIFIED",
                }
                for o in gov_notices
            ],
            "opportunities_matching_profile": verified_eligible + requiring_review,
            "verified_eligible_opportunities": verified_eligible,
            "opportunities_requiring_review": requiring_review,
            "application_deadlines": app_deadlines,
            "fee_deadlines": fee_deadlines,
            "upcoming_examinations": upcoming_exams,
            "upcoming_interviews": upcoming_interviews,
            "corrigenda_updates": corrigenda,
            "applications_requiring_action": action_needed,
            "eligibility_changes": eligibility_changes,
            "source_monitoring_issues": source_issues,
            "skill_gap_highlights": skill_gap_highlights,
        }

    def list_history(
        self, user: User, *, limit: int = 30, offset: int = 0
    ) -> tuple[list[DailyDigest], int]:
        total = int(
            self.db.scalar(
                select(func.count(DailyDigest.id)).where(DailyDigest.user_id == user.id)
            )
            or 0
        )
        items = list(
            self.db.scalars(
                select(DailyDigest)
                .where(DailyDigest.user_id == user.id)
                .order_by(DailyDigest.digest_date.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

