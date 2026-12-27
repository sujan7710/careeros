"""Application Tracker service with strict ownership, transition validation, and summary metrics."""

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.models.analytics import ApplicationStatusHistory
from app.models.audit import AuditEvent
from app.models.auth import User
from app.models.candidate import Resume
from app.models.enums import ActorType, ApplicationStatus, ApplicationType
from app.models.government_intelligence import RecruitmentPost
from app.models.opportunity import Opportunity
from app.models.tracking import Application
from app.repositories.profile_repository import ProfileRepository
from app.schemas.application import (
    ApplicationCreate,
    ApplicationSummaryResponse,
    ApplicationUpdate,
)

IST = ZoneInfo("Asia/Kolkata")

# Strict status transition graph (terminal states allow only WITHDRAWN/no silent reversion).
_ALLOWED_TRANSITIONS: dict[ApplicationStatus, set[ApplicationStatus]] = {
    ApplicationStatus.INTERESTED: {
        ApplicationStatus.ELIGIBILITY_REVIEW,
        ApplicationStatus.READY_TO_APPLY,
        ApplicationStatus.APPLIED,
        ApplicationStatus.FEE_PENDING,
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.ELIGIBILITY_REVIEW: {
        ApplicationStatus.INTERESTED,
        ApplicationStatus.READY_TO_APPLY,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.READY_TO_APPLY: {
        ApplicationStatus.ELIGIBILITY_REVIEW,
        ApplicationStatus.APPLIED,
        ApplicationStatus.FEE_PENDING,
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.APPLIED: {
        ApplicationStatus.FEE_PENDING,
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.EXAM_SCHEDULED,
        ApplicationStatus.INTERVIEW_SCHEDULED,
        ApplicationStatus.SELECTED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
    },
    ApplicationStatus.FEE_PENDING: {
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.APPLIED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.SUBMITTED: {
        ApplicationStatus.EXAM_SCHEDULED,
        ApplicationStatus.INTERVIEW_SCHEDULED,
        ApplicationStatus.SELECTED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
    },
    ApplicationStatus.EXAM_SCHEDULED: {
        ApplicationStatus.INTERVIEW_SCHEDULED,
        ApplicationStatus.SELECTED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
    },
    ApplicationStatus.INTERVIEW_SCHEDULED: {
        ApplicationStatus.SELECTED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
    },
    ApplicationStatus.SELECTED: {ApplicationStatus.WITHDRAWN},
    ApplicationStatus.REJECTED: set(),
    ApplicationStatus.WITHDRAWN: {ApplicationStatus.INTERESTED},
    ApplicationStatus.EXPIRED: set(),
    # Legacy M1 compatibility
    ApplicationStatus.SAVED: set(ApplicationStatus),
    ApplicationStatus.PREPARING: set(ApplicationStatus),
    ApplicationStatus.ASSESSMENT: set(ApplicationStatus),
    ApplicationStatus.INTERVIEW: set(ApplicationStatus),
    ApplicationStatus.OFFER: set(ApplicationStatus),
    ApplicationStatus.EXAM_REGISTERED: set(ApplicationStatus),
    ApplicationStatus.ADMIT_CARD_DOWNLOADED: set(ApplicationStatus),
    ApplicationStatus.APPEARED: set(ApplicationStatus),
    ApplicationStatus.SHORTLISTED: set(ApplicationStatus),
}


def validate_status_transition(current: ApplicationStatus, target: ApplicationStatus) -> None:
    if current == target:
        return
    allowed = _ALLOWED_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise AppError(
            f"Invalid application status transition from {current.value} to {target.value}.",
            code="INVALID_STATUS_TRANSITION",
        )


def _today_ist() -> date:
    return datetime.now(IST).date()


class ApplicationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.profile_repo = ProfileRepository(db)

    def _validate_links(
        self,
        opportunity_id: uuid.UUID | None,
        recruitment_post_id: uuid.UUID | None,
    ) -> tuple[Opportunity | None, RecruitmentPost | None]:
        opp: Opportunity | None = None
        post: RecruitmentPost | None = None

        if opportunity_id is not None:
            opp = self.db.get(Opportunity, opportunity_id)
            if opp is None:
                raise NotFoundError(f"Linked opportunity {opportunity_id} was not found.")
        if recruitment_post_id is not None:
            post = self.db.get(RecruitmentPost, recruitment_post_id)
            if post is None:
                raise NotFoundError(f"Linked recruitment post {recruitment_post_id} was not found.")
            if opp is not None and post.opportunity_id != opp.id:
                raise AppError(
                    "Linked recruitment post does not belong to the specified opportunity.",
                    code="POST_OPPORTUNITY_MISMATCH",
                )
        return opp, post

    def _get_owned(self, app_id: uuid.UUID, user: User) -> Application:
        row = self.db.scalars(
            select(Application).where(
                Application.id == app_id,
                Application.user_id == user.id,
            )
        ).first()
        if row is None:
            raise NotFoundError(f"Application {app_id} was not found.")
        return row

    def _validate_resume(self, user: User, resume_id: uuid.UUID | None) -> None:
        if resume_id is None:
            return
        row = self.db.scalars(
            select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
        ).first()
        if row is None:
            raise NotFoundError(f"Linked resume {resume_id} was not found.")

    def create_application(
        self, user: User, payload: ApplicationCreate, *, commit: bool = True
    ) -> Application:
        opp, _post = self._validate_links(payload.opportunity_id, payload.recruitment_post_id)
        self._validate_resume(user, payload.resume_id)
        profile = self.profile_repo.get_or_create_default(commit=commit)

        # Derive owner strictly from authenticated session, never from payload.
        app_row = Application(
            user_id=user.id,
            profile_id=profile.id,
            opportunity_id=opp.id if opp else None,
            recruitment_post_id=payload.recruitment_post_id,
            resume_id=payload.resume_id,
            application_type=payload.application_type,
            title_snapshot=payload.title,
            organization_snapshot=payload.organization,
            source_url_snapshot=payload.application_url or (opp.source_url if opp else None),
            status=payload.status,
            priority=payload.priority,
            application_opening_date=payload.application_opening_date
            or (opp.application_start_at.date() if opp and opp.application_start_at else None),
            application_deadline=payload.application_deadline
            or (opp.application_deadline_at.date() if opp and opp.application_deadline_at else None),
            fee_payment_deadline=payload.fee_payment_deadline
            or (opp.fee_payment_deadline_at.date() if opp and opp.fee_payment_deadline_at else None),
            submission_date=payload.submission_date,
            application_reference=payload.application_reference,
            exam_date=payload.exam_date
            or (opp.exam_date_at.date() if opp and opp.exam_date_at else None),
            interview_date=payload.interview_date,
            notes=payload.notes,
        )
        self.db.add(app_row)
        self.db.flush()
        self.db.add(
            ApplicationStatusHistory(
                application_id=app_row.id,
                user_id=user.id,
                from_status=None,
                to_status=app_row.status,
            )
        )
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="APPLICATION_CREATED",
                entity_type="application",
                entity_id=str(app_row.id),
                details_json={
                    "status": app_row.status.value,
                    "application_type": app_row.application_type.value,
                    "manual": opp is None,
                },
            )
        )
        if commit:
            self.db.commit()
            self.db.refresh(app_row)
        else:
            self.db.flush()
        return app_row

    def list_applications(
        self,
        user: User,
        *,
        application_type: ApplicationType | None = None,
        organization: str | None = None,
        status: ApplicationStatus | None = None,
        deadline_from: date | None = None,
        deadline_to: date | None = None,
        exam_from: date | None = None,
        exam_to: date | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[Application], int]:
        conditions = [Application.user_id == user.id]
        if application_type is not None:
            conditions.append(Application.application_type == application_type)
        if organization:
            conditions.append(Application.organization_snapshot.ilike(f"%{organization.strip()}%"))
        if status is not None:
            conditions.append(Application.status == status)
        if deadline_from is not None:
            conditions.append(Application.application_deadline >= deadline_from)
        if deadline_to is not None:
            conditions.append(Application.application_deadline <= deadline_to)
        if exam_from is not None:
            conditions.append(Application.exam_date >= exam_from)
        if exam_to is not None:
            conditions.append(Application.exam_date <= exam_to)
        if search:
            term = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Application.title_snapshot.ilike(term),
                    Application.organization_snapshot.ilike(term),
                    Application.application_reference.ilike(term),
                )
            )

        order_col = {
            "deadline": Application.application_deadline,
            "exam_date": Application.exam_date,
            "updated_at": Application.updated_at,
            "created_at": Application.created_at,
        }.get(sort_by, Application.created_at)
        order_expr = order_col.asc() if sort_dir.lower() == "asc" else order_col.desc()

        total = int(
            self.db.scalar(select(func.count(Application.id)).where(*conditions)) or 0
        )
        items = list(
            self.db.scalars(
                select(Application)
                .where(*conditions)
                .order_by(order_expr)
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

    def get_application(self, user: User, app_id: uuid.UUID) -> Application:
        return self._get_owned(app_id, user)

    def update_application(
        self,
        user: User,
        app_id: uuid.UUID,
        payload: ApplicationUpdate,
        *,
        commit: bool = True,
    ) -> Application:
        app_row = self._get_owned(app_id, user)
        updates = payload.model_dump(exclude_unset=True)
        if "resume_id" in updates:
            self._validate_resume(user, updates["resume_id"])

        prev_status = app_row.status
        if "status" in updates and updates["status"] is not None:
            validate_status_transition(prev_status, updates["status"])

        field_map = {
            "organization": "organization_snapshot",
            "title": "title_snapshot",
            "application_url": "source_url_snapshot",
        }
        for key, value in updates.items():
            setattr(app_row, field_map.get(key, key), value)

        if app_row.status != prev_status:
            self.db.add(
                ApplicationStatusHistory(
                    application_id=app_row.id,
                    user_id=user.id,
                    from_status=prev_status,
                    to_status=app_row.status,
                )
            )
            self.db.add(
                AuditEvent(
                    actor_type=ActorType.USER,
                    actor_id=str(user.id),
                    action="APPLICATION_STATUS_CHANGED",
                    entity_type="application",
                    entity_id=str(app_row.id),
                    details_json={
                        "from": prev_status.value,
                        "to": app_row.status.value,
                    },
                )
            )
        if commit:
            self.db.commit()
            self.db.refresh(app_row)
        else:
            self.db.flush()
        return app_row

    def delete_application(self, user: User, app_id: uuid.UUID) -> None:
        app_row = self._get_owned(app_id, user)
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="APPLICATION_DELETED",
                entity_type="application",
                entity_id=str(app_row.id),
                details_json={"title": app_row.title_snapshot},
            )
        )
        self.db.delete(app_row)
        self.db.commit()

    def get_summary(
        self, user: User, *, today: date | None = None
    ) -> ApplicationSummaryResponse:
        """Compute mutually-exclusive bucket counts to prevent double-counting."""
        ref_today = today or _today_ist()
        rows = list(
            self.db.scalars(
                select(Application).where(Application.user_id == user.id)
            ).all()
        )

        interested = 0
        ready_to_apply = 0
        applied_or_submitted = 0
        upcoming_exams = 0
        upcoming_interviews = 0
        selected = 0
        rejected = 0
        expired = 0
        requiring_attention = 0

        for r in rows:
            st = r.status
            if st in (ApplicationStatus.INTERESTED, ApplicationStatus.ELIGIBILITY_REVIEW, ApplicationStatus.SAVED, ApplicationStatus.PREPARING):
                interested += 1
            elif st == ApplicationStatus.READY_TO_APPLY:
                ready_to_apply += 1
            elif st in (
                ApplicationStatus.APPLIED,
                ApplicationStatus.FEE_PENDING,
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.EXAM_REGISTERED,
                ApplicationStatus.ADMIT_CARD_DOWNLOADED,
                ApplicationStatus.APPEARED,
                ApplicationStatus.ASSESSMENT,
            ):
                applied_or_submitted += 1
            elif st in (ApplicationStatus.SELECTED, ApplicationStatus.OFFER, ApplicationStatus.SHORTLISTED):
                selected += 1
            elif st == ApplicationStatus.REJECTED:
                rejected += 1
            elif st == ApplicationStatus.EXPIRED:
                expired += 1

            # Event-based upcoming counts are tracked cleanly from explicit dates
            if r.exam_date and r.exam_date >= ref_today and st not in (
                ApplicationStatus.REJECTED, ApplicationStatus.WITHDRAWN
            ):
                upcoming_exams += 1
            if r.interview_date and r.interview_date >= ref_today and st not in (
                ApplicationStatus.REJECTED, ApplicationStatus.WITHDRAWN
            ):
                upcoming_interviews += 1

            # Attention needed: fee pending, eligibility review, or urgent deadline within 3 days
            if st in (ApplicationStatus.FEE_PENDING, ApplicationStatus.ELIGIBILITY_REVIEW):
                requiring_attention += 1
            elif (
                r.application_deadline
                and 0 <= (r.application_deadline - ref_today).days <= 3
                and st in (ApplicationStatus.INTERESTED, ApplicationStatus.READY_TO_APPLY)
            ):
                requiring_attention += 1

        return ApplicationSummaryResponse(
            total=len(rows),
            interested=interested,
            ready_to_apply=ready_to_apply,
            applied_or_submitted=applied_or_submitted,
            upcoming_examinations=upcoming_exams,
            upcoming_interviews=upcoming_interviews,
            selected=selected,
            rejected=rejected,
            expired=expired,
            requiring_attention=requiring_attention,
        )

