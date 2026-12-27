"""User-scoped Application Funnel & Activity Analytics grounded in real persisted records."""

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.analytics import ApplicationStatusHistory
from app.models.auth import User
from app.models.enums import ApplicationStatus
from app.models.tracking import Application

_SAVED_SET = {ApplicationStatus.INTERESTED, ApplicationStatus.ELIGIBILITY_REVIEW, ApplicationStatus.READY_TO_APPLY, ApplicationStatus.SAVED, ApplicationStatus.PREPARING}
_APPLIED_SET = {ApplicationStatus.APPLIED, ApplicationStatus.FEE_PENDING, ApplicationStatus.SUBMITTED, ApplicationStatus.EXAM_REGISTERED, ApplicationStatus.ADMIT_CARD_DOWNLOADED, ApplicationStatus.APPEARED}
_ASSESSMENT_SET = {ApplicationStatus.EXAM_SCHEDULED, ApplicationStatus.ASSESSMENT}
_INTERVIEW_SET = {ApplicationStatus.INTERVIEW_SCHEDULED, ApplicationStatus.INTERVIEW, ApplicationStatus.SHORTLISTED}
_OFFER_SET = {ApplicationStatus.SELECTED, ApplicationStatus.OFFER}


class ApplicationAnalyticsService:
    """Computes application counts, funnel conversion, and real transition metrics per user."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_overview(self, user: User) -> dict[str, Any]:
        apps = list(self.db.scalars(select(Application).where(Application.user_id == user.id)).all())
        status_dist: Counter[str] = Counter(a.status.value for a in apps)
        unique_opps = {a.opportunity_id for a in apps if a.opportunity_id is not None}
        manual_apps = sum(1 for a in apps if a.opportunity_id is None)

        return {
            "total_applications": len(apps),
            "unique_linked_opportunities": len(unique_opps),
            "manual_applications": manual_apps,
            "status_distribution": dict(status_dist),
            "saved_count": sum(1 for a in apps if a.status in _SAVED_SET),
            "applied_count": sum(1 for a in apps if a.status in _APPLIED_SET),
            "assessment_count": sum(1 for a in apps if a.status in _ASSESSMENT_SET),
            "interview_count": sum(1 for a in apps if a.status in _INTERVIEW_SET),
            "offer_count": sum(1 for a in apps if a.status in _OFFER_SET),
            "rejected_count": sum(1 for a in apps if a.status == ApplicationStatus.REJECTED),
            "withdrawn_count": sum(1 for a in apps if a.status == ApplicationStatus.WITHDRAWN),
            "expired_count": sum(1 for a in apps if a.status == ApplicationStatus.EXPIRED),
        }

    def get_funnel(self, user: User) -> dict[str, Any]:
        apps = list(self.db.scalars(select(Application).where(Application.user_id == user.id)).all())
        total = len(apps)
        history = list(
            self.db.scalars(
                select(ApplicationStatusHistory)
                .where(ApplicationStatusHistory.user_id == user.id)
                .order_by(ApplicationStatusHistory.changed_at)
            ).all()
        )

        # Current mutually exclusive snapshot counts
        reached_applied = sum(1 for a in apps if a.status in (_APPLIED_SET | _ASSESSMENT_SET | _INTERVIEW_SET | _OFFER_SET))
        reached_assessment = sum(1 for a in apps if a.status in (_ASSESSMENT_SET | _INTERVIEW_SET | _OFFER_SET))
        reached_interview = sum(1 for a in apps if a.status in (_INTERVIEW_SET | _OFFER_SET))
        reached_offer = sum(1 for a in apps if a.status in _OFFER_SET)

        def _rate(num: int, den: int) -> float | None:
            return round((num / den) * 100.0, 1) if den > 0 else None

        # Real stage dwell time computed ONLY when transition history exists
        avg_hours_in_stage: dict[str, float] = {}
        by_app: dict[Any, list[ApplicationStatusHistory]] = defaultdict(list)
        for h in history:
            by_app[h.application_id].append(h)
        durations: dict[str, list[float]] = defaultdict(list)
        for events in by_app.values():
            for i in range(len(events) - 1):
                cur, nxt = events[i], events[i + 1]
                delta_h = (nxt.changed_at - cur.changed_at).total_seconds() / 3600.0
                if delta_h >= 0:
                    durations[cur.to_status.value].append(delta_h)
        for st, vals in durations.items():
            avg_hours_in_stage[st] = round(sum(vals) / len(vals), 2)

        return {
            "total_applications": total,
            "stages": [
                {"stage": "SAVED_OR_INTERESTED", "count": total, "conversion_from_prev_pct": 100.0 if total else None},
                {"stage": "APPLIED", "count": reached_applied, "conversion_from_prev_pct": _rate(reached_applied, total)},
                {"stage": "ASSESSMENT_OR_EXAM", "count": reached_assessment, "conversion_from_prev_pct": _rate(reached_assessment, reached_applied)},
                {"stage": "INTERVIEW", "count": reached_interview, "conversion_from_prev_pct": _rate(reached_interview, reached_assessment)},
                {"stage": "OFFER_OR_SELECTED", "count": reached_offer, "conversion_from_prev_pct": _rate(reached_offer, reached_interview)},
            ],
            "transition_history_records": len(history),
            "avg_hours_in_stage": avg_hours_in_stage,
            "note": (
                "No retroactive transitions were fabricated; stage dwell times reflect recorded transitions only."
                if not history
                else "Dwell times derived strictly from persisted application_status_history records."
            ),
        }

    def get_activity(self, user: User) -> dict[str, Any]:
        apps = list(self.db.scalars(select(Application).where(Application.user_id == user.id)).all())
        weekly: Counter[str] = Counter()
        monthly: Counter[str] = Counter()
        for a in apps:
            iso_year, iso_week, _ = a.created_at.isocalendar()
            weekly[f"{iso_year}-W{iso_week:02d}"] += 1
            monthly[a.created_at.strftime("%Y-%m")] += 1
        return {
            "weekly": [{"period": p, "count": c} for p, c in sorted(weekly.items())],
            "monthly": [{"period": p, "count": c} for p, c in sorted(monthly.items())],
        }

