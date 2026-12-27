"""Skill Demand Intelligence grounded strictly in real persisted Opportunity records."""

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import PipelineType
from app.models.opportunity import Opportunity
from app.repositories.profile_repository import ProfileRepository
from app.services.match_scoring_service import extract_opportunity_skills

_MIN_SAMPLE_FOR_DEMAND_CLAIMS = 3


class SkillDemandAnalyticsService:
    """Computes required vs preferred skill demand & candidate coverage without fabricating stats."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.profile_repo = ProfileRepository(db)

    def analyze_demand(
        self,
        *,
        pipeline: PipelineType | None = None,
        category: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        stmt = select(Opportunity).options(selectinload(Opportunity.eligibility_rules))
        if pipeline is not None:
            stmt = stmt.where(Opportunity.pipeline == pipeline)
        if category:
            stmt = stmt.where(Opportunity.category == category)

        # Deduplicate strictly by unique Opportunity ID
        opps = list(self.db.scalars(stmt).unique().all())
        sample_size = len(opps)
        insufficient = sample_size < _MIN_SAMPLE_FOR_DEMAND_CLAIMS

        profile = self.profile_repo.get_or_create_default()
        confirmed_skills = {s.name for s in (profile.skills or [])}

        total_counts: Counter[str] = Counter()
        req_counts: Counter[str] = Counter()
        pref_counts: Counter[str] = Counter()
        by_category: dict[str, Counter[str]] = defaultdict(Counter)
        by_pipeline: dict[str, Counter[str]] = defaultdict(Counter)
        by_location: dict[str, Counter[str]] = defaultdict(Counter)
        opps_with_skills = 0

        for opp in opps:
            req, pref = extract_opportunity_skills(opp)
            all_skills = req | pref
            if all_skills:
                opps_with_skills += 1
            loc_key = opp.state or opp.geographic_scope.value
            for sk in req:
                req_counts[sk] += 1
                total_counts[sk] += 1
                by_category[opp.category.value][sk] += 1
                by_pipeline[opp.pipeline.value][sk] += 1
                by_location[loc_key][sk] += 1
            for sk in pref:
                pref_counts[sk] += 1
                total_counts[sk] += 1
                by_category[opp.category.value][sk] += 1
                by_pipeline[opp.pipeline.value][sk] += 1
                by_location[loc_key][sk] += 1

        top_skills = []
        for sk, cnt in total_counts.most_common(limit):
            top_skills.append(
                {
                    "skill": sk,
                    "total_mentions": cnt,
                    "required_count": req_counts[sk],
                    "preferred_count": pref_counts[sk],
                    "share_of_parsed_opps_pct": round((cnt / opps_with_skills) * 100.0, 1) if opps_with_skills else 0.0,
                    "candidate_has_confirmed": sk in confirmed_skills,
                }
            )

        covered = sum(1 for sk in total_counts if sk in confirmed_skills)
        coverage_pct = round((covered / len(total_counts)) * 100.0, 1) if total_counts else None

        return {
            "sample_size": sample_size,
            "opportunities_with_parseable_skills": opps_with_skills,
            "insufficient_data": insufficient or opps_with_skills < _MIN_SAMPLE_FOR_DEMAND_CLAIMS,
            "note": (
                "Insufficient sample size to claim broad market demand; counts reflect only currently stored opportunities."
                if (insufficient or opps_with_skills < _MIN_SAMPLE_FOR_DEMAND_CLAIMS)
                else f"Based strictly on {opps_with_skills} unique opportunities with parseable skill data (out of {sample_size} total)."
            ),
            "top_skills": top_skills,
            "candidate_confirmed_skill_count": len(confirmed_skills),
            "candidate_demand_coverage_pct": coverage_pct,
            "by_pipeline": {k: dict(v.most_common(10)) for k, v in by_pipeline.items()},
            "by_category": {k: dict(v.most_common(8)) for k, v in by_category.items()},
            "by_location": {k: dict(v.most_common(8)) for k, v in by_location.items()},
        }

    def get_trends(self) -> dict[str, Any]:
        """Group real skill mentions by first_seen month (never fabricates missing historical months)."""
        opps = list(self.db.scalars(select(Opportunity).options(selectinload(Opportunity.eligibility_rules))).unique().all())
        buckets: dict[str, Counter[str]] = defaultdict(Counter)
        for opp in opps:
            month_key = opp.first_seen_at.strftime("%Y-%m")
            req, pref = extract_opportunity_skills(opp)
            for sk in req | pref:
                buckets[month_key][sk] += 1
        return {
            "months": [
                {"month": m, "top_skills": dict(c.most_common(10))}
                for m, c in sorted(buckets.items())
            ],
            "note": "Reflects actual stored opportunities grouped by first_seen_at month.",
        }

    def get_skill_recommendations(self, *, limit: int = 8) -> list[dict[str, Any]]:
        demand = self.analyze_demand(limit=50)
        missing = [
            {
                "skill": row["skill"],
                "required_count": row["required_count"],
                "preferred_count": row["preferred_count"],
                "total_mentions": row["total_mentions"],
                "sample_size": demand["opportunities_with_parseable_skills"],
                "reason": (
                    f"Requested in {row['total_mentions']} stored opportunity record(s) "
                    f"({row['required_count']} required, {row['preferred_count']} preferred) "
                    "and not in your confirmed profile skills."
                ),
            }
            for row in demand["top_skills"]
            if not row["candidate_has_confirmed"]
        ]
        return missing[:limit]

