"""Personalized, deduplicated Career Recommendation Engine with transparent feedback tuning."""

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.collectors.base import compute_content_hash
from app.core.exceptions import NotFoundError
from app.database.base import utc_now
from app.models.analytics import RecommendationFeedback, RecommendationRecord
from app.models.auth import User
from app.models.enums import (
    EligibilityStatus,
    PipelineType,
    PriorityLevel,
    RecommendationFeedbackType,
    RecommendationStatus,
    RecommendationType,
)
from app.models.tracking import JobMatch
from app.repositories.profile_repository import ProfileRepository
from app.services.deadline_intelligence_service import DeadlineIntelligenceService
from app.services.skill_demand_analytics_service import SkillDemandAnalyticsService

ALGORITHM_VERSION = "1.0.0"
IST = ZoneInfo("Asia/Kolkata")


def _fingerprint(user_id: uuid.UUID, rec_type: RecommendationType, entity_key: str) -> str:
    return compute_content_hash(f"{user_id}:{rec_type.value}:{entity_key}")


class RecommendationService:
    """Generates, deduplicates, tunes, expires, and manages personalized career recommendations."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.profile_repo = ProfileRepository(db)

    def _feedback_map(self, user: User) -> dict[uuid.UUID, RecommendationFeedbackType]:
        rows = self.db.scalars(
            select(RecommendationFeedback).where(RecommendationFeedback.user_id == user.id)
        ).all()
        return {r.recommendation_id: r.feedback_type for r in rows}

    def _upsert(
        self,
        *,
        user: User,
        rec_type: RecommendationType,
        entity_key: str,
        title: str,
        description: str,
        reason: str,
        priority: PriorityLevel,
        evidence_json: dict[str, Any],
        opportunity_id: uuid.UUID | None = None,
        application_id: uuid.UUID | None = None,
        related_skill: str | None = None,
        expires_at: datetime | None = None,
        suppressed_opps: set[uuid.UUID] | None = None,
    ) -> bool:
        """Upsert recommendation idempotently by fingerprint. Returns True if newly created."""
        if opportunity_id is not None and suppressed_opps and opportunity_id in suppressed_opps:
            return False

        fp = _fingerprint(user.id, rec_type, entity_key)
        existing = self.db.scalars(
            select(RecommendationRecord).where(
                RecommendationRecord.user_id == user.id,
                RecommendationRecord.fingerprint == fp,
            )
        ).first()

        if existing is not None:
            # Never resurrect dismissed/actioned recommendations silently
            if existing.status in (RecommendationStatus.DISMISSED, RecommendationStatus.ACTIONED):
                return False
            existing.title = title[:300]
            existing.description = description
            existing.reason = reason
            existing.priority = priority
            existing.evidence_json = evidence_json
            existing.expires_at = expires_at
            existing.algorithm_version = ALGORITHM_VERSION
            return False

        self.db.add(
            RecommendationRecord(
                user_id=user.id,
                rec_type=rec_type,
                status=RecommendationStatus.NEW,
                priority=priority,
                fingerprint=fp,
                title=title[:300],
                description=description,
                reason=reason,
                evidence_json=evidence_json,
                opportunity_id=opportunity_id,
                application_id=application_id,
                related_skill=related_skill,
                algorithm_version=ALGORITHM_VERSION,
                expires_at=expires_at,
            )
        )
        return True

    def generate_for_user(self, user: User) -> dict[str, int]:
        profile = self.profile_repo.get_or_create_default()
        now = utc_now()
        created = 0

        # Transparent deterministic feedback suppression (never overrides hard eligibility)
        suppressed_opps: set[uuid.UUID] = set()
        fb_rows = list(
            self.db.scalars(
                select(RecommendationFeedback, RecommendationRecord)
                .join(RecommendationRecord, RecommendationFeedback.recommendation_id == RecommendationRecord.id)
                .where(RecommendationFeedback.user_id == user.id)
            ).all()
        )
        for fb, rec in fb_rows:
            if (
                rec.opportunity_id is not None
                and fb.feedback_type in (RecommendationFeedbackType.NOT_INTERESTED, RecommendationFeedbackType.ALREADY_APPLIED)
            ):
                suppressed_opps.add(rec.opportunity_id)

        # 1. Incomplete profile -> CAREER_DIRECTION recommendation
        missing_profile_fields = [
            label
            for label, val in (
                ("degree", profile.degree),
                ("specialization", profile.specialization),
                ("date_of_birth", profile.date_of_birth),
                ("state_of_domicile", profile.state_of_domicile),
            )
            if not val
        ]
        if missing_profile_fields:
            if self._upsert(
                user=user,
                rec_type=RecommendationType.CAREER_DIRECTION,
                entity_key="complete_profile",
                title="Complete candidate profile for stronger matching",
                description=f"Missing profile fields: {', '.join(missing_profile_fields)}.",
                reason="Missing fields remain UNKNOWN in both EligibilityEvaluationService and MatchScoringService.",
                priority=PriorityLevel.HIGH,
                evidence_json={"missing_fields": missing_profile_fields},
                expires_at=now + timedelta(days=14),
            ):
                created += 1

        # 2. High-relevance JOB_OPPORTUNITY & GOVERNMENT_RECRUITMENT matches (never recommend INELIGIBLE)
        matches = list(
            self.db.scalars(
                select(JobMatch)
                .options(joinedload(JobMatch.opportunity))
                .where(
                    JobMatch.user_id == user.id,
                    JobMatch.profile_id == profile.id,
                    JobMatch.eligibility_status != EligibilityStatus.INELIGIBLE,
                    JobMatch.match_score >= 60,
                )
                .order_by(JobMatch.match_score.desc())
                .limit(10)
            ).all()
        )
        for m in matches:
            opp = m.opportunity
            if opp is None:
                continue
            is_gov = opp.pipeline == PipelineType.GOVERNMENT
            rec_type = RecommendationType.GOVERNMENT_RECRUITMENT if is_gov else RecommendationType.JOB_OPPORTUNITY
            priority = (
                PriorityLevel.HIGH
                if m.eligibility_status == EligibilityStatus.ELIGIBLE and (m.match_score or 0) >= 80
                else PriorityLevel.MEDIUM
            )
            if self._upsert(
                user=user,
                rec_type=rec_type,
                entity_key=str(opp.id),
                title=f"{opp.title} — {opp.organization}",
                description=f"Relevance score {m.match_score}% (coverage {m.coverage_pct}%) | Eligibility: {m.eligibility_status.value}.",
                reason=f"Matched {len((m.explanation_json or {}).get('matched_skills', []))} required skill(s); scoring v{m.scoring_version}.",
                priority=priority,
                evidence_json={
                    "match_score": str(m.match_score),
                    "coverage_pct": str(m.coverage_pct),
                    "eligibility_status": m.eligibility_status.value,
                    "source_url": opp.source_url,
                },
                opportunity_id=opp.id,
                expires_at=opp.application_deadline_at or (now + timedelta(days=14)),
                suppressed_opps=suppressed_opps,
            ):
                created += 1

        # 3. SKILL_IMPROVEMENT from real stored opportunity demand
        skill_recs = SkillDemandAnalyticsService(self.db).get_skill_recommendations(limit=3)
        for sk in skill_recs:
            if self._upsert(
                user=user,
                rec_type=RecommendationType.SKILL_IMPROVEMENT,
                entity_key=sk["skill"].lower(),
                title=f"Consider adding or learning {sk['skill']}",
                description=sk["reason"],
                reason=f"Observed in {sk['total_mentions']} stored opportunity record(s) (sample size: {sk['sample_size']}).",
                priority=PriorityLevel.MEDIUM,
                evidence_json=sk,
                related_skill=sk["skill"],
                expires_at=now + timedelta(days=30),
            ):
                created += 1

        # 4. UPCOMING_DEADLINE / APPLICATION_PRIORITY
        deadlines = DeadlineIntelligenceService(self.db).get_priorities(user, include_expired=False)
        for d in deadlines["items"][:5]:
            if d["urgency"] not in ("CRITICAL", "HIGH"):
                continue
            is_app = d["source"] == "APPLICATION"
            rec_type = RecommendationType.APPLICATION_PRIORITY if is_app else RecommendationType.UPCOMING_DEADLINE
            prio = PriorityLevel.URGENT if d["urgency"] == "CRITICAL" else PriorityLevel.HIGH
            if self._upsert(
                user=user,
                rec_type=rec_type,
                entity_key=f"{d['entity_id']}:{d['date_kind']}:{d['date']}",
                title=f"{d['urgency']}: {d['title']} ({d['date_kind']})",
                description=f"Due on {d['date']} ({d['days_remaining']} day(s) remaining, IST). Status: {d['verification_status']}.",
                reason="Deterministic deadline priority threshold triggered.",
                priority=prio,
                evidence_json=d,
                application_id=uuid.UUID(d["entity_id"]) if is_app else None,
                opportunity_id=uuid.UUID(d["entity_id"]) if not is_app else None,
                expires_at=now + timedelta(days=max(d["days_remaining"], 1)),
            ):
                created += 1

        self.db.commit()
        return {"created": created, "algorithm_version": ALGORITHM_VERSION}

    def expire_outdated(self, *, user: User | None = None) -> int:
        now = utc_now()
        stmt = select(RecommendationRecord).where(
            RecommendationRecord.status.in_([RecommendationStatus.NEW, RecommendationStatus.VIEWED]),
            RecommendationRecord.expires_at.is_not(None),
            RecommendationRecord.expires_at <= now,
        )
        if user is not None:
            stmt = stmt.where(RecommendationRecord.user_id == user.id)
        rows = list(self.db.scalars(stmt).all())
        for r in rows:
            r.status = RecommendationStatus.EXPIRED
        self.db.commit()
        return len(rows)

    def list_recommendations(
        self,
        user: User,
        *,
        rec_type: RecommendationType | None = None,
        status: RecommendationStatus | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[RecommendationRecord], int]:
        conditions = [RecommendationRecord.user_id == user.id]
        if rec_type is not None:
            conditions.append(RecommendationRecord.rec_type == rec_type)
        if status is not None:
            conditions.append(RecommendationRecord.status == status)
        total = int(self.db.scalar(select(func.count(RecommendationRecord.id)).where(*conditions)) or 0)
        rows = list(
            self.db.scalars(
                select(RecommendationRecord)
                .options(joinedload(RecommendationRecord.feedback))
                .where(*conditions)
                .order_by(RecommendationRecord.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return rows, total

    def _get_owned(self, user: User, rec_id: uuid.UUID) -> RecommendationRecord:
        row = self.db.scalars(
            select(RecommendationRecord)
            .options(joinedload(RecommendationRecord.feedback))
            .where(
                RecommendationRecord.id == rec_id,
                RecommendationRecord.user_id == user.id,
            )
        ).first()
        if row is None:
            raise NotFoundError(f"Recommendation {rec_id} was not found.")
        return row

    def get_recommendation(self, user: User, rec_id: uuid.UUID) -> RecommendationRecord:
        return self._get_owned(user, rec_id)

    def mark_viewed(self, user: User, rec_id: uuid.UUID) -> RecommendationRecord:
        row = self._get_owned(user, rec_id)
        if row.status == RecommendationStatus.NEW:
            row.status = RecommendationStatus.VIEWED
            row.viewed_at = utc_now()
            self.db.commit()
            self.db.refresh(row)
        return row

    def dismiss(self, user: User, rec_id: uuid.UUID) -> RecommendationRecord:
        row = self._get_owned(user, rec_id)
        row.status = RecommendationStatus.DISMISSED
        row.dismissed_at = row.dismissed_at or utc_now()
        self.db.commit()
        self.db.refresh(row)
        return row

    def mark_actioned(self, user: User, rec_id: uuid.UUID) -> RecommendationRecord:
        row = self._get_owned(user, rec_id)
        row.status = RecommendationStatus.ACTIONED
        row.actioned_at = row.actioned_at or utc_now()
        self.db.commit()
        self.db.refresh(row)
        return row

