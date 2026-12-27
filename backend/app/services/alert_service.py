"""Intelligent Alert Engine with stable deduplication keys and IST deadline reminders."""

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.base import utc_now
from app.models.auth import User
from app.models.eligibility import EligibilityEvaluation
from app.models.enums import (
    AlertChannel,
    AlertSeverity,
    AlertStatus,
    AlertType,
    ApplicationStatus,
    EligibilityStatus,
    FieldVerificationStatus,
    NotificationRelationshipType,
    SourceCheckStatus,
)
from app.models.government_intelligence import (
    NotificationFieldChange,
    NotificationRelationship,
)
from app.models.opportunity import Opportunity
from app.models.source import Source, SourceCheck
from app.models.tracking import Alert, Application
from app.schemas.alert import AlertGenerateResponse, AlertSummaryResponse, AlertUpdate

IST = ZoneInfo("Asia/Kolkata")

DEADLINE_REMINDER_DAYS = (7, 3, 1, 0)
EVENT_REMINDER_DAYS = (7, 1, 0)

_TERMINAL_APP_STATUSES = {
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.SELECTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
    ApplicationStatus.EXPIRED,
}


def today_ist() -> date:
    return datetime.now(IST).date()


def _severity_for_days(days_left: int) -> AlertSeverity:
    if days_left <= 1:
        return AlertSeverity.URGENT
    if days_left <= 3:
        return AlertSeverity.WARNING
    return AlertSeverity.INFO


class AlertService:
    """Manages deduplicated, user-owned alerts across deadlines, exams, corrigenda, and eligibility."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_alert_if_new(
        self,
        *,
        user_id: uuid.UUID,
        dedup_key: str,
        alert_type: AlertType,
        severity: AlertSeverity,
        title: str,
        message: str,
        application_id: uuid.UUID | None = None,
        opportunity_id: uuid.UUID | None = None,
        recruitment_notice_id: uuid.UUID | None = None,
        event_date: date | None = None,
        metadata_json: dict | None = None,
    ) -> tuple[Alert | None, bool]:
        """Insert an alert safely with DB-level uniqueness on `dedup_key`."""
        existing = self.db.scalars(
            select(Alert).where(Alert.dedup_key == dedup_key)
        ).first()
        if existing is not None:
            return existing, False

        alert = Alert(
            user_id=user_id,
            alert_type=alert_type,
            severity=severity,
            channel=AlertChannel.IN_APP,
            status=AlertStatus.PENDING,
            title=title[:300],
            message=message,
            dedup_key=dedup_key[:255],
            application_id=application_id,
            opportunity_id=opportunity_id,
            recruitment_notice_id=recruitment_notice_id,
            event_date=event_date,
            metadata_json=metadata_json or {},
            created_at=utc_now(),
        )
        try:
            with self.db.begin_nested():
                self.db.add(alert)
                self.db.flush()
            return alert, True
        except IntegrityError:
            return None, False

    def generate_all_alerts_for_user(
        self, user: User, *, reference_date: date | None = None
    ) -> AlertGenerateResponse:
        ref = reference_date or today_ist()
        created = 0
        skipped = 0
        by_cat: dict[str, int] = {}

        def _track(alert_type: AlertType, was_created: bool) -> None:
            nonlocal created, skipped
            if was_created:
                created += 1
                by_cat[alert_type.value] = by_cat.get(alert_type.value, 0) + 1
            else:
                skipped += 1

        # 1. Application deadlines, fee deadlines, exam & interview reminders
        apps = list(
            self.db.scalars(select(Application).where(Application.user_id == user.id)).all()
        )
        for app in apps:
            if app.application_deadline and app.status not in _TERMINAL_APP_STATUSES:
                days = (app.application_deadline - ref).days
                if days in DEADLINE_REMINDER_DAYS:
                    key = f"app_deadline:{user.id}:{app.id}:{app.application_deadline.isoformat()}:d{days}"
                    _, added = self.create_alert_if_new(
                        user_id=user.id,
                        dedup_key=key,
                        alert_type=AlertType.APPLICATION_DEADLINE,
                        severity=_severity_for_days(days),
                        title=f"Application deadline {'today' if days == 0 else f'in {days}d'}: {app.title_snapshot}",
                        message=f"{app.organization_snapshot} application deadline is {app.application_deadline.isoformat()}.",
                        application_id=app.id,
                        opportunity_id=app.opportunity_id,
                        event_date=app.application_deadline,
                        metadata_json={"days_remaining": days},
                    )
                    _track(AlertType.APPLICATION_DEADLINE, added)

            if app.fee_payment_deadline and app.status not in {
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.SELECTED,
                ApplicationStatus.REJECTED,
                ApplicationStatus.WITHDRAWN,
                ApplicationStatus.EXPIRED,
            }:
                days = (app.fee_payment_deadline - ref).days
                if days in DEADLINE_REMINDER_DAYS:
                    key = f"fee_deadline:{user.id}:{app.id}:{app.fee_payment_deadline.isoformat()}:d{days}"
                    _, added = self.create_alert_if_new(
                        user_id=user.id,
                        dedup_key=key,
                        alert_type=AlertType.FEE_PAYMENT_DEADLINE,
                        severity=_severity_for_days(days),
                        title=f"Fee payment deadline {'today' if days == 0 else f'in {days}d'}: {app.title_snapshot}",
                        message=f"Fee deadline for {app.organization_snapshot} is {app.fee_payment_deadline.isoformat()}.",
                        application_id=app.id,
                        opportunity_id=app.opportunity_id,
                        event_date=app.fee_payment_deadline,
                        metadata_json={"days_remaining": days},
                    )
                    _track(AlertType.FEE_PAYMENT_DEADLINE, added)

            if app.exam_date and app.status not in {ApplicationStatus.REJECTED, ApplicationStatus.WITHDRAWN}:
                days = (app.exam_date - ref).days
                if days in EVENT_REMINDER_DAYS:
                    key = f"exam_rem:{user.id}:{app.id}:{app.exam_date.isoformat()}:d{days}"
                    _, added = self.create_alert_if_new(
                        user_id=user.id,
                        dedup_key=key,
                        alert_type=AlertType.EXAMINATION_REMINDER,
                        severity=_severity_for_days(days),
                        title=f"Exam {'today' if days == 0 else f'in {days}d'}: {app.title_snapshot}",
                        message=f"Scheduled examination for {app.organization_snapshot} on {app.exam_date.isoformat()}.",
                        application_id=app.id,
                        opportunity_id=app.opportunity_id,
                        event_date=app.exam_date,
                        metadata_json={"days_remaining": days},
                    )
                    _track(AlertType.EXAMINATION_REMINDER, added)

            if app.interview_date and app.status not in {ApplicationStatus.REJECTED, ApplicationStatus.WITHDRAWN}:
                days = (app.interview_date - ref).days
                if days in EVENT_REMINDER_DAYS:
                    key = f"interview_rem:{user.id}:{app.id}:{app.interview_date.isoformat()}:d{days}"
                    _, added = self.create_alert_if_new(
                        user_id=user.id,
                        dedup_key=key,
                        alert_type=AlertType.INTERVIEW_REMINDER,
                        severity=_severity_for_days(days),
                        title=f"Interview {'today' if days == 0 else f'in {days}d'}: {app.title_snapshot}",
                        message=f"Scheduled interview with {app.organization_snapshot} on {app.interview_date.isoformat()}.",
                        application_id=app.id,
                        opportunity_id=app.opportunity_id,
                        event_date=app.interview_date,
                        metadata_json={"days_remaining": days},
                    )
                    _track(AlertType.INTERVIEW_REMINDER, added)

        # 2. Corrigendum, cancellation & verified field-change alerts
        rels = list(self.db.scalars(select(NotificationRelationship)).all())
        for rel in rels:
            opp = self.db.get(Opportunity, rel.original_opportunity_id)
            if opp is None:
                continue
            is_verified = rel.verification_status == FieldVerificationStatus.VERIFIED
            if rel.relationship_type in (
                NotificationRelationshipType.CANCELLATION,
                NotificationRelationshipType.WITHDRAWAL,
            ):
                atype = AlertType.RECRUITMENT_CANCELLED
                sev = AlertSeverity.URGENT
            elif rel.relationship_type == NotificationRelationshipType.VACANCY_MODIFICATION:
                atype = AlertType.VACANCY_CHANGED
                sev = AlertSeverity.WARNING
            else:
                atype = AlertType.CORRIGENDUM
                sev = AlertSeverity.WARNING if is_verified else AlertSeverity.INFO

            status_prefix = "" if is_verified else "[Review Required — Unverified] "
            key = f"notif_rel:{user.id}:{rel.id}:{rel.verification_status.value}"
            _, added = self.create_alert_if_new(
                user_id=user.id,
                dedup_key=key,
                alert_type=atype,
                severity=sev,
                title=f"{status_prefix}{rel.relationship_type.value}: {opp.title}",
                message=f"{rel.title} (Verification status: {rel.verification_status.value}).",
                opportunity_id=opp.id,
                recruitment_notice_id=opp.id,
                event_date=rel.publication_date,
                metadata_json={
                    "relationship_id": str(rel.id),
                    "verification_status": rel.verification_status.value,
                    "is_review_only": not is_verified,
                },
            )
            _track(atype, added)

        # Also check explicit verified field changes (vacancies / deadlines / exam dates)
        changes = list(self.db.scalars(select(NotificationFieldChange)).all())
        for chg in changes:
            if chg.verification_status != FieldVerificationStatus.VERIFIED:
                continue
            if chg.field_name == "vacancies_count":
                key = f"field_chg:{user.id}:{chg.id}"
                _, added = self.create_alert_if_new(
                    user_id=user.id,
                    dedup_key=key,
                    alert_type=AlertType.VACANCY_CHANGED,
                    severity=AlertSeverity.WARNING,
                    title=f"Verified vacancy change ({chg.previous_value_json} → {chg.new_value_json})",
                    message=f"Field '{chg.field_name}' changed from {chg.previous_value_json} to {chg.new_value_json}.",
                    opportunity_id=chg.opportunity_id,
                    recruitment_notice_id=chg.opportunity_id,
                    metadata_json={
                        "field_name": chg.field_name,
                        "previous_value": chg.previous_value_json,
                        "new_value": chg.new_value_json,
                        "verification_status": chg.verification_status.value,
                    },
                )
                _track(AlertType.VACANCY_CHANGED, added)

        # 3. Eligibility regression alerts (ELIGIBLE -> INELIGIBLE / NEEDS_REVIEW)
        evals = list(
            self.db.scalars(
                select(EligibilityEvaluation).order_by(
                    EligibilityEvaluation.opportunity_id,
                    EligibilityEvaluation.recruitment_post_id,
                    EligibilityEvaluation.evaluated_at.asc(),
                )
            ).all()
        )
        prev_by_target: dict[tuple, EligibilityEvaluation] = {}
        for ev in evals:
            target_key = (ev.opportunity_id, ev.recruitment_post_id)
            prev = prev_by_target.get(target_key)
            if (
                prev is not None
                and prev.overall_status == EligibilityStatus.ELIGIBLE
                and ev.overall_status in (EligibilityStatus.INELIGIBLE, EligibilityStatus.NEEDS_REVIEW)
            ):
                key = f"elig_chg:{user.id}:{ev.id}"
                _, added = self.create_alert_if_new(
                    user_id=user.id,
                    dedup_key=key,
                    alert_type=AlertType.ELIGIBILITY_CHANGED,
                    severity=AlertSeverity.URGENT if ev.overall_status == EligibilityStatus.INELIGIBLE else AlertSeverity.WARNING,
                    title=f"Eligibility changed: ELIGIBLE → {ev.overall_status.value}",
                    message=f"Re-evaluation changed eligibility status from ELIGIBLE to {ev.overall_status.value}.",
                    opportunity_id=ev.opportunity_id,
                    recruitment_notice_id=ev.opportunity_id,
                    metadata_json={
                        "previous_evaluation_id": str(prev.id),
                        "new_evaluation_id": str(ev.id),
                        "from": prev.overall_status.value,
                        "to": ev.overall_status.value,
                    },
                )
                _track(AlertType.ELIGIBILITY_CHANGED, added)
            prev_by_target[target_key] = ev

        # 4. Source monitoring failure alerts
        failed_checks = list(
            self.db.scalars(
                select(SourceCheck)
                .where(SourceCheck.status == SourceCheckStatus.FAILED)
                .order_by(SourceCheck.started_at.desc())
                .limit(20)
            ).all()
        )
        for chk in failed_checks:
            src = self.db.get(Source, chk.source_id)
            if src is None:
                continue
            key = f"src_fail:{user.id}:{chk.id}"
            _, added = self.create_alert_if_new(
                user_id=user.id,
                dedup_key=key,
                alert_type=AlertType.SOURCE_MONITORING_FAILURE,
                severity=AlertSeverity.WARNING,
                title=f"Source monitoring failed: {src.name}",
                message=chk.error_message or "Check failed without detailed error message.",
                metadata_json={"source_id": str(src.id), "check_id": str(chk.id)},
            )
            _track(AlertType.SOURCE_MONITORING_FAILURE, added)

        # 5. Fresher, internship, graduate programme & new government opportunity alerts (deduplicated)
        from app.models.enums import OpportunityStatus as _OppStatus, OpportunityType as _OppType, PipelineType as _PipeType
        from app.repositories.profile_repository import ProfileRepository

        profile = ProfileRepository(self.db).get_or_create_default()
        cand_skills = {s.name.strip().lower() for s in (profile.skills or []) if s.name and s.name.strip()}
        recent_active = list(
            self.db.scalars(
                select(Opportunity)
                .where(Opportunity.status == _OppStatus.ACTIVE)
                .order_by(Opportunity.first_seen_at.desc())
                .limit(100)
            ).all()
        )
        new_opp_alerts = 0
        for opp in recent_active:
            if new_opp_alerts >= 25:
                break
            meta = opp.metadata_json or {}
            is_fresher = bool(meta.get("is_fresher_friendly"))
            is_intern = opp.opportunity_type == _OppType.INTERNSHIP or bool(meta.get("is_internship"))
            is_grad = bool(meta.get("is_graduate_programme"))
            is_gov = opp.pipeline == _PipeType.GOVERNMENT
            opp_skills = {str(s).strip().lower() for s in (meta.get("required_skills") or []) if s}
            skill_overlap = sorted(cand_skills & opp_skills) if cand_skills and opp_skills else []

            if not (is_fresher or is_intern or is_grad or is_gov or skill_overlap):
                continue

            if is_intern:
                tag = "Internship"
                kind = "intern"
            elif is_grad:
                tag = "Graduate Programme"
                kind = "grad"
            elif is_gov:
                tag = "Government Notification"
                kind = "gov"
            elif is_fresher:
                tag = "Fresher Opportunity"
                kind = "fresher"
            else:
                tag = "Skill Match"
                kind = "skill"

            key = f"new_opp:{user.id}:{opp.id}"
            detail_parts = [f"{opp.organization} — {opp.department or opp.category.value}"]
            if opp.location_text:
                detail_parts.append(opp.location_text)
            if skill_overlap:
                detail_parts.append(f"Skills matched: {', '.join(skill_overlap[:5])}")
            _, added = self.create_alert_if_new(
                user_id=user.id,
                dedup_key=key,
                alert_type=AlertType.NEW_MATCHING_OPPORTUNITY,
                severity=AlertSeverity.INFO,
                title=f"[{tag}] {opp.title}",
                message=" · ".join(detail_parts),
                opportunity_id=opp.id,
                metadata_json={
                    "opportunity_kind": kind,
                    "is_fresher_friendly": is_fresher,
                    "is_internship": is_intern,
                    "is_graduate_programme": is_grad,
                    "matched_skills": skill_overlap[:10],
                },
            )
            _track(AlertType.NEW_MATCHING_OPPORTUNITY, added)
            if added:
                new_opp_alerts += 1

        self.db.commit()
        return AlertGenerateResponse(
            reference_date=ref,
            created_count=created,
            skipped_duplicates=skipped,
            by_category=by_cat,
        )

    def _get_owned(self, user: User, alert_id: uuid.UUID) -> Alert:
        row = self.db.scalars(
            select(Alert).where(Alert.id == alert_id, Alert.user_id == user.id)
        ).first()
        if row is None:
            raise NotFoundError(f"Alert {alert_id} was not found.")
        return row

    def list_alerts(
        self,
        user: User,
        *,
        alert_type: AlertType | None = None,
        status: AlertStatus | None = None,
        severity: AlertSeverity | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Alert], int]:
        conditions = [Alert.user_id == user.id]
        if alert_type is not None:
            conditions.append(Alert.alert_type == alert_type)
        if status is not None:
            conditions.append(Alert.status == status)
        if severity is not None:
            conditions.append(Alert.severity == severity)

        total = int(self.db.scalar(select(func.count(Alert.id)).where(*conditions)) or 0)
        items = list(
            self.db.scalars(
                select(Alert)
                .where(*conditions)
                .order_by(Alert.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

    def get_alert(self, user: User, alert_id: uuid.UUID) -> Alert:
        return self._get_owned(user, alert_id)

    def update_alert(self, user: User, alert_id: uuid.UUID, payload: AlertUpdate) -> Alert:
        row = self._get_owned(user, alert_id)
        now = utc_now()
        if payload.acknowledged is True and row.acknowledged_at is None:
            row.acknowledged_at = now
        if payload.status is not None:
            row.status = payload.status
            if payload.status == AlertStatus.READ and row.read_at is None:
                row.read_at = now
            if payload.status == AlertStatus.DISMISSED and row.dismissed_at is None:
                row.dismissed_at = now
        self.db.commit()
        self.db.refresh(row)
        return row

    def mark_read(self, user: User, alert_id: uuid.UUID) -> Alert:
        row = self._get_owned(user, alert_id)
        now = utc_now()
        row.status = AlertStatus.READ
        row.read_at = row.read_at or now
        row.acknowledged_at = row.acknowledged_at or now
        self.db.commit()
        self.db.refresh(row)
        return row

    def dismiss(self, user: User, alert_id: uuid.UUID, *, commit: bool = True) -> Alert:
        row = self._get_owned(user, alert_id)
        now = utc_now()
        row.status = AlertStatus.DISMISSED
        row.dismissed_at = row.dismissed_at or now
        if commit:
            self.db.commit()
            self.db.refresh(row)
        else:
            self.db.flush()
        return row

    def get_summary(self, user: User) -> AlertSummaryResponse:
        rows = list(self.db.scalars(select(Alert).where(Alert.user_id == user.id)).all())
        by_cat: dict[str, int] = {}
        unread = 0
        urgent = 0
        acknowledged = 0
        dismissed = 0
        for r in rows:
            by_cat[r.alert_type.value] = by_cat.get(r.alert_type.value, 0) + 1
            if r.status in (AlertStatus.PENDING, AlertStatus.SENT):
                unread += 1
            if r.severity == AlertSeverity.URGENT and r.status != AlertStatus.DISMISSED:
                urgent += 1
            if r.acknowledged_at is not None:
                acknowledged += 1
            if r.status == AlertStatus.DISMISSED:
                dismissed += 1

        return AlertSummaryResponse(
            total=len(rows),
            unread=unread,
            urgent=urgent,
            acknowledged=acknowledged,
            dismissed=dismissed,
            by_category=by_cat,
        )

