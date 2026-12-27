"""Explainable skill gap analysis comparing a resume against opportunity requirements.

IMPORTANT: Skill gap analysis is strictly informational and NEVER replaces the
authoritative deterministic `EligibilityEvaluationService` for formal eligibility.
"""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError, NotFoundError
from app.database.base import utc_now
from app.models.auth import User
from app.models.candidate import Resume
from app.models.enums import (
    EligibilityRuleType,
    SkillConfirmationStatus,
    SkillGapStatus,
    SkillRequirementLevel,
)
from app.models.government_intelligence import RecruitmentPost
from app.models.opportunity import EligibilityRule, Opportunity
from app.models.resume_intelligence import ResumeSkill, SkillGapAnalysis, SkillGapItem
from app.services.skill_normalization_service import (
    RELATED_SKILL_FAMILIES,
    extract_known_skills_from_text,
    normalize_skill_token,
)

ANALYZER_VERSION = "1.0.0"

_MANDATORY_RE = re.compile(
    r"\b(?:required|must\s+have|mandatory|essential|strong\s+proficiency\s+in|proficient\s+in|minimum)\b",
    re.I,
)
_PREFERRED_RE = re.compile(
    r"\b(?:preferred|nice\s+to\s+have|bonus|plus|desirable|good\s+to\s+have|optional|advantage)\b",
    re.I,
)
_REVIEW_ONLY_RE = re.compile(
    r"\b(?:communication|leadership|team\s+player|problem[\s\-]solving|fast\s+learner|stakeholder)\b",
    re.I,
)


@dataclass(slots=True)
class _ExtractedRequirement:
    requirement_text: str
    normalized_skill: str | None
    level: SkillRequirementLevel
    opportunity_evidence: str


def _detect_level(text: str, default: SkillRequirementLevel = SkillRequirementLevel.UNKNOWN) -> SkillRequirementLevel:
    if _PREFERRED_RE.search(text):
        return SkillRequirementLevel.PREFERRED
    if _MANDATORY_RE.search(text):
        return SkillRequirementLevel.MANDATORY
    return default


def _extract_requirements_from_opportunity(
    opp: Opportunity, post: RecruitmentPost | None = None
) -> list[_ExtractedRequirement]:
    reqs: list[_ExtractedRequirement] = []
    seen_keys: set[tuple[str | None, str]] = set()

    def _add(req_text: str, norm_skill: str | None, level: SkillRequirementLevel, evidence: str) -> None:
        key = (norm_skill, req_text.lower()[:120])
        if key in seen_keys:
            return
        seen_keys.add(key)
        reqs.append(
            _ExtractedRequirement(
                requirement_text=req_text.strip(),
                normalized_skill=norm_skill,
                level=level,
                opportunity_evidence=evidence.strip()[:500],
            )
        )

    # 1. Explicit metadata lists if provided by a connector or user
    meta = opp.metadata_json or {}
    for key, lvl in (
        ("required_skills", SkillRequirementLevel.MANDATORY),
        ("mandatory_skills", SkillRequirementLevel.MANDATORY),
        ("preferred_skills", SkillRequirementLevel.PREFERRED),
    ):
        raw_list = meta.get(key)
        if isinstance(raw_list, list):
            for entry in raw_list:
                if isinstance(entry, str) and entry.strip():
                    norm, _ = normalize_skill_token(entry)
                    _add(entry, norm or None, lvl, f"metadata.{key}: {entry}")

    # 2. Structured eligibility_rules attached to opportunity
    for rule in opp.eligibility_rules or []:
        if rule.rule_type == EligibilityRuleType.SKILL:
            lvl = (
                SkillRequirementLevel.MANDATORY
                if rule.is_mandatory
                else SkillRequirementLevel.PREFERRED
            )
            ev = rule.source_excerpt or rule.description
            val = rule.value_json
            if isinstance(val, list):
                for entry in val:
                    norm, _ = normalize_skill_token(str(entry))
                    _add(f"Skill: {entry}", norm or None, lvl, ev)
            elif isinstance(val, str) and val.strip():
                norm, _ = normalize_skill_token(val)
                _add(rule.description or val, norm or None, lvl, ev)
            else:
                hits = extract_known_skills_from_text(rule.description)
                if hits:
                    for _, canonical, _ in hits:
                        _add(rule.description, canonical, lvl, ev)
                else:
                    _add(rule.description, None, lvl, ev)

    # 3. Recruitment post qualification text if analyzing a specific government post
    text_sources: list[str] = []
    if post is not None:
        for txt in (post.required_degree, post.required_specialization, post.qualification_text):
            if txt:
                text_sources.append(txt)
    if opp.eligibility_summary:
        text_sources.append(opp.eligibility_summary)
    if opp.description_text:
        text_sources.append(opp.description_text)

    for block in text_sources:
        active_level = SkillRequirementLevel.UNKNOWN
        for raw_line in re.split(r"[\r\n;]+", block):
            line = re.sub(r"^[•\-\*▪◦]+\s*", "", raw_line).strip()
            if not line or len(line) < 4:
                continue
            # Track section cues in job descriptions
            if len(line) <= 60 and _PREFERRED_RE.search(line) and not extract_known_skills_from_text(line):
                active_level = SkillRequirementLevel.PREFERRED
                continue
            if len(line) <= 60 and _MANDATORY_RE.search(line) and not extract_known_skills_from_text(line):
                active_level = SkillRequirementLevel.MANDATORY
                continue

            level = _detect_level(line, default=active_level)
            hits = extract_known_skills_from_text(line)
            if hits:
                for _, canonical, _ in hits:
                    _add(line[:240], canonical, level, line)
            elif _REVIEW_ONLY_RE.search(line) and level != SkillRequirementLevel.UNKNOWN:
                _add(line[:240], None, level, line)

    return reqs


class ExplainableSkillGapService:
    """Produces explainable, evidence-backed skill gap reports separate from eligibility."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def analyze(
        self,
        *,
        user: User,
        resume_id: uuid.UUID,
        opportunity_id: uuid.UUID,
        recruitment_post_id: uuid.UUID | None = None,
    ) -> SkillGapAnalysis:
        resume = self.db.scalars(
            select(Resume)
            .where(Resume.id == resume_id, Resume.user_id == user.id)
            .options(selectinload(Resume.extracted_skills))
        ).first()
        if resume is None:
            raise NotFoundError(f"Resume {resume_id} was not found.")

        opp = self.db.scalars(
            select(Opportunity)
            .where(Opportunity.id == opportunity_id)
            .options(selectinload(Opportunity.eligibility_rules))
        ).first()
        if opp is None:
            raise NotFoundError(f"Opportunity {opportunity_id} was not found.")

        post: RecruitmentPost | None = None
        if recruitment_post_id is not None:
            post = self.db.get(RecruitmentPost, recruitment_post_id)
            if post is None or post.opportunity_id != opp.id:
                raise AppError(
                    "Linked recruitment post was not found for this opportunity.",
                    code="INVALID_RECRUITMENT_POST",
                    status_code=400,
                )

        # Exclude REJECTED skills; preserve CONFIRMED and PENDING skills for analysis
        active_skills: dict[str, ResumeSkill] = {
            s.normalized_name: s
            for s in resume.extracted_skills
            if s.confirmation_status != SkillConfirmationStatus.REJECTED
        }

        requirements = _extract_requirements_from_opportunity(opp, post)
        gap_items: list[SkillGapItem] = []

        if not requirements:
            gap_items.append(
                SkillGapItem(
                    requirement_text="No structured skill requirements detected in opportunity record.",
                    normalized_skill=None,
                    requirement_level=SkillRequirementLevel.UNKNOWN,
                    status=SkillGapStatus.UNKNOWN,
                    explanation=(
                        "This opportunity does not expose parseable technical skill requirements. "
                        "Review the official notification manually; no requirements were invented."
                    ),
                    opportunity_evidence=opp.source_url,
                )
            )
        else:
            for req in requirements:
                gap_items.append(self._classify_requirement(req, active_skills))

        counts = {
            "total": len(gap_items),
            "matched": 0,
            "partial_match": 0,
            "missing": 0,
            "unknown": 0,
            "needs_review": 0,
            "mandatory_matched": 0,
            "mandatory_missing": 0,
            "preferred_matched": 0,
            "preferred_missing": 0,
        }
        for it in gap_items:
            counts[it.status.value.lower()] += 1
            if it.requirement_level == SkillRequirementLevel.MANDATORY:
                if it.status == SkillGapStatus.MATCHED:
                    counts["mandatory_matched"] += 1
                elif it.status == SkillGapStatus.MISSING:
                    counts["mandatory_missing"] += 1
            elif it.requirement_level == SkillRequirementLevel.PREFERRED:
                if it.status == SkillGapStatus.MATCHED:
                    counts["preferred_matched"] += 1
                elif it.status == SkillGapStatus.MISSING:
                    counts["preferred_missing"] += 1

        overall_note = (
            "Informational skill gap comparison only. Missing resume evidence does not prove "
            "the candidate lacks a skill. For formal eligibility (age, degree, cutoff, domicile), "
            "use the deterministic EligibilityEvaluationService."
        )

        analysis = SkillGapAnalysis(
            user_id=user.id,
            resume_id=resume.id,
            opportunity_id=opp.id,
            recruitment_post_id=post.id if post else None,
            analyzer_version=ANALYZER_VERSION,
            summary_counts_json=counts,
            overall_note=overall_note,
            analyzed_at=utc_now(),
            items=gap_items,
        )
        self.db.add(analysis)
        self.db.commit()
        return self.get_analysis(user, analysis.id)

    def _classify_requirement(
        self, req: _ExtractedRequirement, active_skills: dict[str, ResumeSkill]
    ) -> SkillGapItem:
        # Unmapped / subjective requirement -> NEEDS_REVIEW (or UNKNOWN)
        if not req.normalized_skill:
            is_subjective = bool(_REVIEW_ONLY_RE.search(req.requirement_text))
            status = SkillGapStatus.NEEDS_REVIEW if is_subjective else SkillGapStatus.UNKNOWN
            return SkillGapItem(
                requirement_text=req.requirement_text,
                normalized_skill=None,
                requirement_level=req.level,
                status=status,
                explanation=(
                    "Requirement is subjective or non-technical and cannot be verified deterministically from resume keywords."
                    if is_subjective
                    else "Requirement could not be mapped to a normalized technical skill; review manually."
                ),
                opportunity_evidence=req.opportunity_evidence,
            )

        skill_name = req.normalized_skill
        exact = active_skills.get(skill_name)
        if exact is not None:
            if exact.is_explicit or exact.confirmation_status == SkillConfirmationStatus.CONFIRMED:
                origin = (
                    "confirmed by candidate"
                    if exact.confirmation_status == SkillConfirmationStatus.CONFIRMED
                    else "explicitly listed in the resume skills section"
                )
                return SkillGapItem(
                    requirement_text=req.requirement_text,
                    normalized_skill=skill_name,
                    requirement_level=req.level,
                    status=SkillGapStatus.MATCHED,
                    explanation=f"'{skill_name}' is {origin}.",
                    opportunity_evidence=req.opportunity_evidence,
                    resume_evidence=exact.evidence_text,
                    resume_page_number=exact.page_number,
                    source_skill_id=exact.id,
                )
            return SkillGapItem(
                requirement_text=req.requirement_text,
                normalized_skill=skill_name,
                requirement_level=req.level,
                status=SkillGapStatus.PARTIAL_MATCH,
                explanation=(
                    f"'{skill_name}' was inferred from project/experience text rather than explicitly listed "
                    "or confirmed. Confirm it on the Resumes page if accurate."
                ),
                opportunity_evidence=req.opportunity_evidence,
                resume_evidence=exact.evidence_text,
                resume_page_number=exact.page_number,
                source_skill_id=exact.id,
            )

        # Check closely related skill family for partial match
        related_candidates = RELATED_SKILL_FAMILIES.get(skill_name, set())
        for rel in sorted(related_candidates):
            rel_row = active_skills.get(rel)
            if rel_row is not None:
                return SkillGapItem(
                    requirement_text=req.requirement_text,
                    normalized_skill=skill_name,
                    requirement_level=req.level,
                    status=SkillGapStatus.PARTIAL_MATCH,
                    explanation=(
                        f"Exact skill '{skill_name}' was not found, but related skill '{rel}' "
                        "appears in the resume. Review whether this satisfies the requirement."
                    ),
                    opportunity_evidence=req.opportunity_evidence,
                    resume_evidence=rel_row.evidence_text,
                    resume_page_number=rel_row.page_number,
                    source_skill_id=rel_row.id,
                )

        return SkillGapItem(
            requirement_text=req.requirement_text,
            normalized_skill=skill_name,
            requirement_level=req.level,
            status=SkillGapStatus.MISSING,
            explanation=(
                f"No resume evidence found for '{skill_name}'. "
                "Absence from the resume does not prove the candidate lacks this skill."
            ),
            opportunity_evidence=req.opportunity_evidence,
        )

    def get_analysis(self, user: User, analysis_id: uuid.UUID) -> SkillGapAnalysis:
        row = self.db.scalars(
            select(SkillGapAnalysis)
            .where(SkillGapAnalysis.id == analysis_id, SkillGapAnalysis.user_id == user.id)
            .options(selectinload(SkillGapAnalysis.items))
        ).first()
        if row is None:
            raise NotFoundError(f"Skill gap analysis {analysis_id} was not found.")
        return row

    def list_analyses(
        self,
        user: User,
        *,
        opportunity_id: uuid.UUID | None = None,
        resume_id: uuid.UUID | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[SkillGapAnalysis], int]:
        conditions = [SkillGapAnalysis.user_id == user.id]
        if opportunity_id is not None:
            conditions.append(SkillGapAnalysis.opportunity_id == opportunity_id)
        if resume_id is not None:
            conditions.append(SkillGapAnalysis.resume_id == resume_id)

        total = int(
            self.db.scalar(select(func.count(SkillGapAnalysis.id)).where(*conditions)) or 0
        )
        items = list(
            self.db.scalars(
                select(SkillGapAnalysis)
                .where(*conditions)
                .options(selectinload(SkillGapAnalysis.items))
                .order_by(SkillGapAnalysis.analyzed_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

