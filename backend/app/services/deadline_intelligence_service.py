"""Deterministic timezone-aware Deadline & Priority Intelligence Service (Asia/Kolkata)."""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.enums import ApplicationStatus, DeadlineUrgency, PipelineType
from app.models.government_intelligence import NotificationRelationship
from app.models.opportunity import Opportunity
from app.models.tracking import Application

IST = ZoneInfo("Asia/Kolkata")

_TERMINAL_APP_STATUSES = {
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.SELECTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
    ApplicationStatus.EXPIRED,
}


def classify_urgency(target_date: date, *, reference_date: date) -> DeadlineUrgency:
    delta = (target_date - reference_date).days
    if delta < 0:
        return DeadlineUrgency.EXPIRED
    if delta <= 1:
        return DeadlineUrgency.CRITICAL
    if delta <= 3:
        return DeadlineUrgency.HIGH
    if delta <= 7:
        return DeadlineUrgency.MEDIUM
    return DeadlineUrgency.LOW


class DeadlineIntelligenceService:
    """Evaluates real deadlines across applications and opportunities without fabricating missing dates."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_priorities(
        self, user: User, *, reference_date: date | None = None, include_expired: bool = True
    ) -> dict[str, Any]:
        today = reference_date or datetime.now(IST).date()
        items: list[dict[str, Any]] = []

        # 1. User tracked applications (strictly user-owned)
        apps = list(self.db.scalars(select(Application).where(Application.user_id == user.id)).all())
        for a in apps:
            if a.status in _TERMINAL_APP_STATUSES and not include_expired:
                continue
            for kind, dt_val in (
                ("APPLICATION_DEADLINE", a.application_deadline),
                ("FEE_PAYMENT_DEADLINE", a.fee_payment_deadline),
                ("EXAM_DATE", a.exam_date),
                ("INTERVIEW_DATE", a.interview_date),
            ):
                if dt_val is None:
                    continue
                if kind in ("APPLICATION_DEADLINE", "FEE_PAYMENT_DEADLINE") and a.status in _TERMINAL_APP_STATUSES:
                    continue
                urg = classify_urgency(dt_val, reference_date=today)
                if urg == DeadlineUrgency.EXPIRED and not include_expired:
                    continue
                items.append(
                    {
                        "source": "APPLICATION",
                        "entity_id": str(a.id),
                        "title": a.title_snapshot,
                        "organization": a.organization_snapshot,
                        "date_kind": kind,
                        "date": dt_val.isoformat(),
                        "days_remaining": (dt_val - today).days,
                        "urgency": urg.value,
                        "verification_status": "USER_TRACKED",
                        "timezone": "Asia/Kolkata",
                    }
                )

        # 2. Public opportunities with explicit non-null dates (distinguishing verified vs unverified)
        opps = list(self.db.scalars(select(Opportunity)).all())
        for o in opps:
            ver = "VERIFIED" if o.is_verified else "UNVERIFIED"
            for kind, ts in (
                ("APPLICATION_DEADLINE", o.application_deadline_at),
                ("EXAM_DATE", o.exam_date_at),
            ):
                if ts is None:
                    continue
                dt_ist = ts.astimezone(IST).date() if ts.tzinfo else ts.date()
                urg = classify_urgency(dt_ist, reference_date=today)
                if urg == DeadlineUrgency.EXPIRED and not include_expired:
                    continue
                items.append(
                    {
                        "source": "GOVERNMENT_OPPORTUNITY" if o.pipeline == PipelineType.GOVERNMENT else "PRIVATE_OPPORTUNITY",
                        "entity_id": str(o.id),
                        "title": o.title,
                        "organization": o.organization,
                        "date_kind": kind,
                        "date": dt_ist.isoformat(),
                        "days_remaining": (dt_ist - today).days,
                        "urgency": urg.value,
                        "verification_status": ver,
                        "timezone": "Asia/Kolkata",
                    }
                )

        # Sort by urgency then nearest date
        order = {
            DeadlineUrgency.CRITICAL.value: 0,
            DeadlineUrgency.HIGH.value: 1,
            DeadlineUrgency.MEDIUM.value: 2,
            DeadlineUrgency.LOW.value: 3,
            DeadlineUrgency.EXPIRED.value: 4,
        }
        items.sort(key=lambda x: (order.get(x["urgency"], 9), x["date"]))

        counts = {u.value: 0 for u in DeadlineUrgency}
        for it in items:
            counts[it["urgency"]] += 1

        # Recent corrigenda affecting notices
        corrigenda = list(
            self.db.scalars(
                select(NotificationRelationship)
                .order_by(NotificationRelationship.created_at.desc())
                .limit(10)
            ).all()
        )

        return {
            "reference_date_ist": today.isoformat(),
            "timezone": "Asia/Kolkata",
            "counts_by_urgency": counts,
            "items": items[:50],
            "recent_corrigenda": [
                {
                    "id": str(c.id),
                    "opportunity_id": str(c.original_opportunity_id),
                    "type": c.relationship_type.value,
                    "title": c.title,
                    "verification_status": c.verification_status.value,
                }
                for c in corrigenda
            ],
        }

