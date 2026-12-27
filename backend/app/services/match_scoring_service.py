"""Deterministic, explainable weighted multi-factor Opportunity Match Scoring Engine.

IMPORTANT:
- The relevance score (0–100) is NOT an eligibility verdict.
- Hard eligibility remains strictly owned by `EligibilityEvaluationService`.
- Missing/unknown data is explicitly marked `UNKNOWN` and excluded from the
  normalized denominator (never silently converted to 0 or 100), with
  `coverage_pct` and `confidence` disclosing how much weight had real evidence.
- Never invents salary values and never infers government CTC from basic pay.
- Never includes raw resume text inside explanation JSON.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.models.candidate import CandidateProfile
from app.models.enums import (
    EligibilityRuleType,
    EligibilityStatus,
    GeographicScope,
    PayStatus,
    PipelineType,
    WorkMode,
)
from app.models.opportunity import Opportunity
from app.services.skill_normalization_service import (
    extract_known_skills_from_text,
    normalize_skill_token,
)

SCORING_VERSION = "1.0.0"

DEFAULT_SCORING_WEIGHTS: dict[str, int] = {
    "skill_relevance": 35,
    "education_compatibility": 20,
    "experience_compatibility": 15,
    "location_compatibility": 10,
    "role_relevance": 10,
    "compensation_compatibility": 10,
}

_EXP_YEARS_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:to\s*\d{1,2}\s*)?(?:years?|yrs?)\s+(?:of\s+)?experience", re.I)
_FRESHER_RE = re.compile(r"\b(?:fresher|freshers|entry[\s\-]level|new\s+grad(?:uate)?|0\s*(?:-\s*\d)?\s*years?)\b", re.I)


def validate_weights(weights: dict[str, int]) -> dict[str, int]:
    required_keys = set(DEFAULT_SCORING_WEIGHTS)
    if set(weights.keys()) != required_keys:
        raise ValueError(f"Scoring weights must contain exact keys: {sorted(required_keys)}")
    if any(v < 0 for v in weights.values()):
        raise ValueError("Scoring weights must be non-negative.")
    total = sum(weights.values())
    if total != 100:
        raise ValueError(f"Scoring weights must sum to 100 (got {total}).")
    return dict(weights)


def _norm(val: str | None) -> str:
    return re.sub(r"\s+", " ", (val or "").strip().lower()).replace(".", "")


def extract_opportunity_skills(opp: Opportunity) -> tuple[set[str], set[str]]:
    """Extract normalized (required_skills, preferred_skills) strictly from persisted opp data."""
    required: set[str] = set()
    preferred: set[str] = set()

    meta = opp.metadata_json or {}
    for key in ("required_skills", "mandatory_skills"):
        vals = meta.get(key)
        if isinstance(vals, list):
            for entry in vals:
                if isinstance(entry, str) and entry.strip():
                    norm, _ = normalize_skill_token(entry)
                    if norm:
                        required.add(norm)
    pref_vals = meta.get("preferred_skills")
    if isinstance(pref_vals, list):
        for entry in pref_vals:
            if isinstance(entry, str) and entry.strip():
                norm, _ = normalize_skill_token(entry)
                if norm and norm not in required:
                    preferred.add(norm)

    for rule in opp.eligibility_rules or []:
        if rule.rule_type == EligibilityRuleType.SKILL:
            target = required if rule.is_mandatory else preferred
            if isinstance(rule.value_json, list):
                for entry in rule.value_json:
                    norm, _ = normalize_skill_token(str(entry))
                    if norm:
                        target.add(norm)
            elif isinstance(rule.value_json, str):
                norm, _ = normalize_skill_token(rule.value_json)
                if norm:
                    target.add(norm)
            else:
                for _, canon, _ in extract_known_skills_from_text(rule.description):
                    target.add(canon)

    if opp.description_text:
        is_pref_section = False
        for raw_line in re.split(r"[\r\n;]+", opp.description_text):
            line = raw_line.strip()
            if not line:
                continue
            low = line.lower()
            if len(line) <= 50 and any(k in low for k in ("preferred", "nice to have", "bonus", "desirable")):
                is_pref_section = True
                continue
            if len(line) <= 50 and any(k in low for k in ("required", "must have", "mandatory", "essential")):
                is_pref_section = False
                continue
            hits = extract_known_skills_from_text(line)
            if hits:
                target = preferred if (is_pref_section or "preferred" in low or "bonus" in low) else required
                for _, canon, _ in hits:
                    if canon not in required:
                        target.add(canon)

    preferred -= required
    return required, preferred


@dataclass(slots=True)
class FactorScoreResult:
    factor: str
    weight: int
    status: str  # "SCORED" | "UNKNOWN"
    score: float | None  # 0–100 when SCORED, None when UNKNOWN
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "factor": self.factor,
            "weight": self.weight,
            "status": self.status,
            "score": round(self.score, 2) if self.score is not None else None,
            "explanation": self.explanation,
        }


@dataclass(slots=True)
class MatchScoreOutput:
    total_score: Decimal | None
    coverage_pct: Decimal
    confidence: str  # "HIGH" | "MEDIUM" | "LOW" | "INSUFFICIENT_DATA"
    scoring_version: str
    weights: dict[str, int]
    breakdown: dict[str, dict[str, Any]]
    unknown_factors: list[str]
    explanation: dict[str, Any]
    eligibility_status: EligibilityStatus = EligibilityStatus.UNKNOWN
    matched_skills: list[str] = field(default_factory=list)
    missing_required_skills: list[str] = field(default_factory=list)
    preferred_skill_matches: list[str] = field(default_factory=list)


class MatchScoringService:
    """Computes reproducible, explainable relevance scores for (candidate, opportunity)."""

    def __init__(
        self,
        *,
        weights: dict[str, int] | None = None,
        scoring_version: str = SCORING_VERSION,
    ) -> None:
        self.weights = validate_weights(weights or DEFAULT_SCORING_WEIGHTS)
        self.scoring_version = scoring_version

    def score(
        self,
        *,
        profile: CandidateProfile,
        confirmed_skills: set[str],
        opportunity: Opportunity,
        eligibility_status: EligibilityStatus = EligibilityStatus.UNKNOWN,
    ) -> MatchScoreOutput:
        req_skills, pref_skills = extract_opportunity_skills(opportunity)

        factors = [
            self._score_skills(confirmed_skills, req_skills, pref_skills),
            self._score_education(profile, opportunity),
            self._score_experience(profile, opportunity),
            self._score_location(profile, opportunity),
            self._score_role_relevance(profile, opportunity),
            self._score_compensation(profile, opportunity),
        ]

        breakdown: dict[str, dict[str, Any]] = {}
        unknown_factors: list[str] = []
        known_weight = 0
        weighted_sum = 0.0
        for f in factors:
            breakdown[f.factor] = f.to_dict()
            if f.status == "SCORED" and f.score is not None:
                known_weight += f.weight
                weighted_sum += f.score * f.weight
            else:
                unknown_factors.append(f.factor)

        coverage = Decimal(str(known_weight)).quantize(Decimal("0.01"))
        if known_weight == 0:
            total_score: Decimal | None = None
            confidence = "INSUFFICIENT_DATA"
        else:
            raw_total = weighted_sum / known_weight
            total_score = Decimal(str(raw_total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if known_weight >= 70:
                confidence = "HIGH"
            elif known_weight >= 40:
                confidence = "MEDIUM"
            else:
                confidence = "LOW"

        matched_req = sorted(confirmed_skills & req_skills)
        missing_req = sorted(req_skills - confirmed_skills)
        matched_pref = sorted(confirmed_skills & pref_skills)

        explanation = {
            "relevance_vs_eligibility_note": (
                "Relevance score reflects weighted compatibility across known factors only. "
                "Hard eligibility is evaluated separately by EligibilityEvaluationService."
            ),
            "confidence": confidence,
            "matched_skills": matched_req,
            "missing_required_skills": missing_req,
            "preferred_skill_matches": matched_pref,
            "education_explanation": breakdown["education_compatibility"]["explanation"],
            "experience_explanation": breakdown["experience_compatibility"]["explanation"],
            "location_explanation": breakdown["location_compatibility"]["explanation"],
            "role_explanation": breakdown["role_relevance"]["explanation"],
            "compensation_explanation": breakdown["compensation_compatibility"]["explanation"],
            "unknown_factors": unknown_factors,
            "eligibility_status": eligibility_status.value,
            "scoring_version": self.scoring_version,
        }

        return MatchScoreOutput(
            total_score=total_score,
            coverage_pct=coverage,
            confidence=confidence,
            scoring_version=self.scoring_version,
            weights=dict(self.weights),
            breakdown=breakdown,
            unknown_factors=unknown_factors,
            explanation=explanation,
            eligibility_status=eligibility_status,
            matched_skills=matched_req,
            missing_required_skills=missing_req,
            preferred_skill_matches=matched_pref,
        )

    def _score_skills(
        self, candidate_skills: set[str], required: set[str], preferred: set[str]
    ) -> FactorScoreResult:
        w = self.weights["skill_relevance"]
        if not required and not preferred:
            return FactorScoreResult(
                "skill_relevance", w, "UNKNOWN", None,
                "Opportunity does not specify structured or parseable technical skills.",
            )
        if not candidate_skills:
            return FactorScoreResult(
                "skill_relevance", w, "UNKNOWN", None,
                "Candidate has no confirmed skills in profile yet; cannot evaluate skill relevance.",
            )

        if required:
            req_ratio = len(candidate_skills & required) / len(required)
            if preferred:
                pref_ratio = len(candidate_skills & preferred) / len(preferred)
                score = (0.8 * req_ratio + 0.2 * pref_ratio) * 100.0
            else:
                score = req_ratio * 100.0
            return FactorScoreResult(
                "skill_relevance", w, "SCORED", score,
                f"Matched {len(candidate_skills & required)}/{len(required)} required skill(s)"
                + (f" and {len(candidate_skills & preferred)}/{len(preferred)} preferred skill(s)." if preferred else "."),
            )

        pref_ratio = len(candidate_skills & preferred) / len(preferred)
        return FactorScoreResult(
            "skill_relevance", w, "SCORED", pref_ratio * 100.0,
            f"Only preferred skills listed; matched {len(candidate_skills & preferred)}/{len(preferred)}.",
        )

    def _score_education(self, profile: CandidateProfile, opp: Opportunity) -> FactorScoreResult:
        w = self.weights["education_compatibility"]
        edu_text = " ".join(
            part for part in (opp.eligibility_summary, opp.description_text) if part
        )
        edu_rules = [
            r for r in (opp.eligibility_rules or [])
            if r.rule_type in (EligibilityRuleType.EDUCATION_DEGREE, EligibilityRuleType.SPECIALIZATION)
        ]
        if not profile.degree and not profile.degree_level:
            return FactorScoreResult(
                "education_compatibility", w, "UNKNOWN", None,
                "Candidate degree information is missing from profile.",
            )
        if not edu_rules and not edu_text.strip():
            return FactorScoreResult(
                "education_compatibility", w, "UNKNOWN", None,
                "Opportunity does not specify educational qualification criteria.",
            )

        cand_degree = _norm(profile.degree)
        cand_spec = _norm(profile.specialization)
        corpus = _norm(
            " ".join([edu_text] + [r.description for r in edu_rules])
        )

        # Look for explicit degree keywords; if none found, treat as UNKNOWN rather than guessing
        degree_hits = [
            kw for kw in ("btech", "b tech", "be", "b e", "bsc", "b sc", "bca", "mca", "mtech", "mba", "any degree", "graduate", "degree")
            if re.search(rf"(?<![a-z]){re.escape(kw)}(?![a-z])", corpus)
        ]
        if not degree_hits and not edu_rules:
            return FactorScoreResult(
                "education_compatibility", w, "UNKNOWN", None,
                "No explicit degree requirement detected in opportunity text.",
            )

        if "any degree" in corpus or ("graduate" in degree_hits and not edu_rules):
            return FactorScoreResult(
                "education_compatibility", w, "SCORED", 90.0,
                "Opportunity accepts any graduate/degree; verify exact cutoff rules via Eligibility Engine.",
            )

        matched_degree = bool(cand_degree and cand_degree in corpus)
        if not matched_degree and cand_degree in ("be", "btech", "b tech"):
            matched_degree = bool(re.search(r"\b(?:b\s*e|b\s*tech|engineering)\b", corpus))
        matched_spec = bool(cand_spec and cand_spec in corpus)

        if matched_degree and matched_spec:
            return FactorScoreResult(
                "education_compatibility", w, "SCORED", 100.0,
                f"Degree ({profile.degree}) and specialization ({profile.specialization}) appear in opportunity criteria.",
            )
        if matched_degree:
            return FactorScoreResult(
                "education_compatibility", w, "SCORED", 75.0,
                f"Degree ({profile.degree}) matches listed text; confirm specialization requirement carefully.",
            )
        return FactorScoreResult(
            "education_compatibility", w, "SCORED", 25.0,
            f"Candidate degree ({profile.degree}) was not explicitly matched in opportunity requirements.",
        )

    def _score_experience(self, profile: CandidateProfile, opp: Opportunity) -> FactorScoreResult:
        w = self.weights["experience_compatibility"]
        if profile.total_experience_months is None:
            return FactorScoreResult(
                "experience_compatibility", w, "UNKNOWN", None,
                "Candidate experience is UNKNOWN (never assumed to be zero).",
            )
        corpus = " ".join(part for part in (opp.eligibility_summary, opp.description_text, opp.title) if part)
        m = _EXP_YEARS_RE.search(corpus)
        is_fresher = bool(_FRESHER_RE.search(corpus))
        if not m and not is_fresher:
            return FactorScoreResult(
                "experience_compatibility", w, "UNKNOWN", None,
                "Opportunity does not explicitly state required years of experience.",
            )

        cand_years = profile.total_experience_months / 12.0
        if is_fresher and not m:
            score = 100.0 if cand_years <= 2.0 else 70.0
            return FactorScoreResult(
                "experience_compatibility", w, "SCORED", score,
                f"Fresher/entry-level role; candidate has {cand_years:.1f} years recorded experience.",
            )

        req_years = int(m.group(1))
        if cand_years >= req_years:
            return FactorScoreResult(
                "experience_compatibility", w, "SCORED", 100.0,
                f"Candidate experience ({cand_years:.1f}y) meets stated minimum ({req_years}y).",
            )
        ratio = max(0.0, cand_years / max(req_years, 1))
        return FactorScoreResult(
            "experience_compatibility", w, "SCORED", ratio * 80.0,
            f"Candidate experience ({cand_years:.1f}y) is below stated requirement ({req_years}y).",
        )

    def _score_location(self, profile: CandidateProfile, opp: Opportunity) -> FactorScoreResult:
        w = self.weights["location_compatibility"]
        prefs = {_norm(p) for p in (profile.preferred_locations or []) if _norm(p)}
        if not prefs:
            return FactorScoreResult(
                "location_compatibility", w, "UNKNOWN", None,
                "Candidate has no preferred locations configured.",
            )
        if opp.work_mode == WorkMode.REMOTE:
            return FactorScoreResult(
                "location_compatibility", w, "SCORED", 100.0,
                "Remote role is compatible with preferred locations.",
            )
        if opp.geographic_scope == GeographicScope.UNKNOWN and not opp.location_text and not opp.state:
            return FactorScoreResult(
                "location_compatibility", w, "UNKNOWN", None,
                "Opportunity location is not specified.",
            )
        loc_blob = _norm(f"{opp.location_text or ''} {opp.state or ''}")
        if opp.geographic_scope == GeographicScope.ALL_INDIA and "all india" in prefs:
            return FactorScoreResult(
                "location_compatibility", w, "SCORED", 100.0,
                "All India scope matches candidate preference.",
            )
        if (opp.geographic_scope == GeographicScope.TAMIL_NADU or "tamil nadu" in loc_blob) and "tamil nadu" in prefs:
            return FactorScoreResult(
                "location_compatibility", w, "SCORED", 100.0,
                "Tamil Nadu opportunity matches candidate preference.",
            )
        for p in prefs:
            if p not in ("all india",) and p in loc_blob:
                return FactorScoreResult(
                    "location_compatibility", w, "SCORED", 100.0,
                    f"Location '{opp.location_text or opp.state}' matches preferred location.",
                )
        if "all india" in prefs and (opp.country or "").lower() == "india":
            return FactorScoreResult(
                "location_compatibility", w, "SCORED", 85.0,
                "India-based location falls within All India preference.",
            )
        return FactorScoreResult(
            "location_compatibility", w, "SCORED", 30.0,
            f"Location '{opp.location_text or opp.state or opp.geographic_scope.value}' does not match preferred locations.",
        )

    def _score_role_relevance(self, profile: CandidateProfile, opp: Opportunity) -> FactorScoreResult:
        w = self.weights["role_relevance"]
        roles = [r.strip() for r in (profile.preferred_roles or []) if r.strip()]
        if not roles:
            return FactorScoreResult(
                "role_relevance", w, "UNKNOWN", None,
                "Candidate has no preferred job roles configured.",
            )
        title_low = opp.title.lower()
        for role in roles:
            r_low = role.lower()
            if r_low in title_low:
                return FactorScoreResult(
                    "role_relevance", w, "SCORED", 100.0,
                    f"Opportunity title matches preferred role '{role}'.",
                )
            tokens = [t for t in re.split(r"\W+", r_low) if len(t) >= 3]
            hits = [t for t in tokens if t in title_low]
            if hits:
                score = (len(hits) / max(len(tokens), 1)) * 85.0
                return FactorScoreResult(
                    "role_relevance", w, "SCORED", score,
                    f"Partial role match on keywords {hits} for '{role}'.",
                )
        return FactorScoreResult(
            "role_relevance", w, "SCORED", 20.0,
            "Opportunity title does not closely match configured preferred roles.",
        )

    def _score_compensation(self, profile: CandidateProfile, opp: Opportunity) -> FactorScoreResult:
        w = self.weights["compensation_compatibility"]
        # Never infer government CTC from basic pay.
        if opp.pipeline == PipelineType.GOVERNMENT and opp.compensation_max_annual is None:
            return FactorScoreResult(
                "compensation_compatibility", w, "UNKNOWN", None,
                "Government pay lists pay level/basic pay only; CTC is never inferred.",
            )
        if opp.pay_status != PayStatus.DISCLOSED or (opp.compensation_min_annual is None and opp.compensation_max_annual is None):
            return FactorScoreResult(
                "compensation_compatibility", w, "UNKNOWN", None,
                f"Compensation status is {opp.pay_status.value}; salary is never invented.",
            )
        if profile.min_compensation_annual is None:
            return FactorScoreResult(
                "compensation_compatibility", w, "UNKNOWN", None,
                "Candidate minimum compensation preference is not set.",
            )
        offer_max = opp.compensation_max_annual or opp.compensation_min_annual
        if offer_max is not None and offer_max >= profile.min_compensation_annual:
            return FactorScoreResult(
                "compensation_compatibility", w, "SCORED", 100.0,
                f"Disclosed compensation meets or exceeds preference ({profile.compensation_currency} {profile.min_compensation_annual}).",
            )
        ratio = float(offer_max / profile.min_compensation_annual) if profile.min_compensation_annual else 0.0
        return FactorScoreResult(
            "compensation_compatibility", w, "SCORED", max(0.0, min(100.0, ratio * 90.0)),
            "Disclosed compensation is below candidate minimum preference.",
        )

