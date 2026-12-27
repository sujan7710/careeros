"""Opportunity matching persistence, history tracking, staleness detection, and summaries."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.exceptions import NotFoundError
from app.database.base import utc_now
from app.models.analytics import JobMatchHistory
from app.models.auth import User
from app.models.candidate import CandidateProfile
from app.models.eligibility import EligibilityEvaluation
from app.models.enums import EligibilityStatus, PipelineType
from app.models.opportunity import Opportunity
from app.models.tracking import JobMatch
from app.repositories.profile_repository import ProfileRepository
from app.services.match_scoring_service import MatchScoringService, SCORING_VERSION


class MatchingService:
    """Persists deterministic matches per user & opportunity while preserving score history."""

    def __init__(
        self,
        db: Session,
        *,
        scorer: MatchScoringService | None = None,
    ) -> None:
        self.db = db
        self.scorer = scorer or MatchScoringService()
        self.profile_repo = ProfileRepository(db)

    def _latest_eligibility_status(
        self, profile_id: uuid.UUID, opportunity_id: uuid.UUID
    ) -> EligibilityStatus:
        ev = self.db.scalars(
            select(EligibilityEvaluation)
            .where(
                EligibilityEvaluation.profile_id == profile_id,
                EligibilityEvaluation.opportunity_id == opportunity_id,
            )
            .order_by(EligibilityEvaluation.evaluated_at.desc())
            .limit(1)
        ).first()
        return ev.overall_status if ev is not None else EligibilityStatus.UNKNOWN

    def calculate_for_opportunity(
        self,
        user: User,
        opportunity_id: uuid.UUID,
        *,
        commit: bool = True,
    ) -> JobMatch:
        profile = self.profile_repo.get_or_create_default()
        opp = self.db.scalars(
            select(Opportunity)
            .where(Opportunity.id == opportunity_id)
            .options(selectinload(Opportunity.eligibility_rules))
        ).first()
        if opp is None:
            raise NotFoundError(f"Opportunity {opportunity_id} was not found.")
        return self._compute_and_upsert(user, profile, opp, commit=commit)

    def _compute_and_upsert(
        self,
        user: User,
        profile: CandidateProfile,
        opp: Opportunity,
        *,
        commit: bool = True,
    ) -> JobMatch:
        confirmed_skills = {s.name for s in (profile.skills or [])}
        elig_status = self._latest_eligibility_status(profile.id, opp.id)
        scored = self.scorer.score(
            profile=profile,
            confirmed_skills=confirmed_skills,
            opportunity=opp,
            eligibility_status=elig_status,
        )

        existing = self.db.scalars(
            select(JobMatch).where(
                JobMatch.opportunity_id == opp.id,
                JobMatch.profile_id == profile.id,
            )
        ).first()

        now = utc_now()
        should_record_history = False

        if existing is None:
            existing = JobMatch(
                user_id=user.id,
                opportunity_id=opp.id,
                profile_id=profile.id,
                eligibility_status=elig_status,
                match_score=scored.total_score,
                coverage_pct=scored.coverage_pct,
                scoring_version=scored.scoring_version,
                profile_version=profile.profile_version or 1,
                opportunity_version=opp.current_version_number or 1,
                is_stale=False,
                score_breakdown_json=scored.breakdown,
                unknown_factors_json=scored.unknown_factors,
                explanation_json=scored.explanation,
                is_llm_generated=False,
                evaluated_at=now,
            )
            self.db.add(existing)
            self.db.flush()
            should_record_history = True
        else:
            changed = (
                existing.match_score != scored.total_score
                or existing.scoring_version != scored.scoring_version
                or existing.profile_version != (profile.profile_version or 1)
                or existing.opportunity_version != (opp.current_version_number or 1)
                or existing.eligibility_status != elig_status
            )
            existing.user_id = user.id
            existing.eligibility_status = elig_status
            existing.match_score = scored.total_score
            existing.coverage_pct = scored.coverage_pct
            existing.scoring_version = scored.scoring_version
            existing.profile_version = profile.profile_version or 1
            existing.opportunity_version = opp.current_version_number or 1
            existing.is_stale = False
            existing.score_breakdown_json = scored.breakdown
            existing.unknown_factors_json = scored.unknown_factors
            existing.explanation_json = scored.explanation
            existing.is_llm_generated = False
            existing.evaluated_at = now
            self.db.flush()
            should_record_history = changed

        if should_record_history:
            self.db.add(
                JobMatchHistory(
                    job_match_id=existing.id,
                    user_id=user.id,
                    opportunity_id=opp.id,
                    match_score=scored.total_score,
                    coverage_pct=scored.coverage_pct,
                    eligibility_status=elig_status,
                    scoring_version=scored.scoring_version,
                    profile_version=profile.profile_version or 1,
                    opportunity_version=opp.current_version_number or 1,
                    score_breakdown_json=scored.breakdown,
                    recorded_at=now,
                )
            )

        if commit:
            self.db.commit()
            self.db.refresh(existing)
        return existing

    def recalculate_all(
        self,
        user: User,
        *,
        only_stale: bool = False,
        batch_limit: int = 200,
    ) -> dict[str, int]:
        profile = self.profile_repo.get_or_create_default()
        opps = list(
            self.db.scalars(
                select(Opportunity)
                .options(selectinload(Opportunity.eligibility_rules))
                .order_by(Opportunity.last_seen_at.desc())
                .limit(batch_limit)
            ).all()
        )
        existing_map = {
            m.opportunity_id: m
            for m in self.db.scalars(
                select(JobMatch).where(JobMatch.profile_id == profile.id)
            ).all()
        }

        calculated = 0
        skipped_fresh = 0
        for opp in opps:
            cur = existing_map.get(opp.id)
            if only_stale and cur is not None:
                is_fresh = (
                    not cur.is_stale
                    and cur.profile_version == (profile.profile_version or 1)
                    and cur.opportunity_version == (opp.current_version_number or 1)
                    and cur.scoring_version == self.scorer.scoring_version
                )
                if is_fresh:
                    skipped_fresh += 1
                    continue
            self._compute_and_upsert(user, profile, opp, commit=False)
            calculated += 1

        self.db.commit()
        return {
            "calculated": calculated,
            "skipped_fresh": skipped_fresh,
            "total_opportunities_scanned": len(opps),
            "scoring_version": self.scorer.scoring_version,
        }

    def list_matches(
        self,
        user: User,
        *,
        pipeline: PipelineType | None = None,
        eligibility_status: EligibilityStatus | None = None,
        min_score: float | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[JobMatch], int]:
        profile = self.profile_repo.get_or_create_default()
        stmt = (
            select(JobMatch)
            .join(Opportunity, JobMatch.opportunity_id == Opportunity.id)
            .options(joinedload(JobMatch.opportunity))
            .where(JobMatch.profile_id == profile.id, JobMatch.user_id == user.id)
        )
        count_stmt = (
            select(func.count(JobMatch.id))
            .join(Opportunity, JobMatch.opportunity_id == Opportunity.id)
            .where(JobMatch.profile_id == profile.id, JobMatch.user_id == user.id)
        )
        if pipeline is not None:
            stmt = stmt.where(Opportunity.pipeline == pipeline)
            count_stmt = count_stmt.where(Opportunity.pipeline == pipeline)
        if eligibility_status is not None:
            stmt = stmt.where(JobMatch.eligibility_status == eligibility_status)
            count_stmt = count_stmt.where(JobMatch.eligibility_status == eligibility_status)
        if min_score is not None:
            stmt = stmt.where(JobMatch.match_score >= min_score)
            count_stmt = count_stmt.where(JobMatch.match_score >= min_score)

        total = int(self.db.scalar(count_stmt) or 0)
        rows = list(
            self.db.scalars(
                stmt.order_by(JobMatch.match_score.desc().nullslast(), JobMatch.evaluated_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return rows, total

    def get_match(self, user: User, opportunity_id: uuid.UUID) -> JobMatch:
        profile = self.profile_repo.get_or_create_default()
        row = self.db.scalars(
            select(JobMatch)
            .options(joinedload(JobMatch.opportunity))
            .where(
                JobMatch.opportunity_id == opportunity_id,
                JobMatch.profile_id == profile.id,
                JobMatch.user_id == user.id,
            )
        ).first()
        if row is None:
            # Lazily compute deterministic match if opportunity exists
            return self.calculate_for_opportunity(user, opportunity_id)
        return row

    def get_summary(self, user: User) -> dict[str, Any]:
        profile = self.profile_repo.get_or_create_default()
        rows = list(
            self.db.scalars(
                select(JobMatch)
                .options(joinedload(JobMatch.opportunity))
                .where(JobMatch.profile_id == profile.id, JobMatch.user_id == user.id)
            ).all()
        )
        buckets = {"80_100": 0, "60_79": 0, "40_59": 0, "0_39": 0, "unknown": 0}
        by_eligibility: dict[str, int] = {}
        stale_count = 0
        for r in rows:
            by_eligibility[r.eligibility_status.value] = by_eligibility.get(r.eligibility_status.value, 0) + 1
            if r.is_stale or r.profile_version != (profile.profile_version or 1) or r.scoring_version != SCORING_VERSION:
                stale_count += 1
            if r.match_score is None:
                buckets["unknown"] += 1
            elif r.match_score >= 80:
                buckets["80_100"] += 1
            elif r.match_score >= 60:
                buckets["60_79"] += 1
            elif r.match_score >= 40:
                buckets["40_59"] += 1
            else:
                buckets["0_39"] += 1
        return {
            "total_matches": len(rows),
            "high_relevance_count": buckets["80_100"],
            "stale_count": stale_count,
            "score_distribution": buckets,
            "eligibility_breakdown": by_eligibility,
            "scoring_version": SCORING_VERSION,
        }

