"""Deterministic, explainable Candidate Eligibility Evaluation Engine (zero LLM).

Rules-engine guarantees:
- Calculates age strictly on the official cutoff date (never `date.today()`).
- Applies category-based age relaxation only when both candidate category and
  official relaxation mapping are explicitly provided.
- Never treats `expected_graduation_date` as completed graduation.
- Never assumes degree equivalence beyond explicit options listed in the rule.
- Never treats missing, UNVERIFIED, or CONFLICTING mandatory criteria as ELIGIBLE.
- Persists immutable historical evaluation snapshots with full rule-level reasons.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import NotFoundError
from app.database.base import utc_now
from app.models.candidate import CandidateProfile
from app.models.eligibility import (
    EligibilityEvaluation,
    EligibilityEvaluationCheck,
)
from app.models.enums import (
    EligibilityRuleType,
    EligibilityStatus,
    FieldVerificationStatus,
)
from app.models.government_intelligence import RecruitmentFieldEvidence, RecruitmentPost
from app.models.opportunity import EligibilityRule, Opportunity
from app.repositories.profile_repository import ProfileRepository, serialize_profile_snapshot

RULES_ENGINE_VERSION = "1.0.0"


def compute_age_on_date(dob: date, cutoff: date) -> int:
    """Compute exact completed age in years on the given cutoff date."""
    years = cutoff.year - dob.year
    if (cutoff.month, cutoff.day) < (dob.month, dob.day):
        years -= 1
    return years


def _norm(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower()).replace(".", "")


def _split_explicit_options(raw: str) -> set[str]:
    """Split explicit alternatives like 'B.E./B.Tech' or 'CSE, IT' without inferring equivalence."""
    return {_norm(part) for part in re.split(r"[/,|;]|(?:\bor\b)", raw, flags=re.I) if _norm(part)}


def _parse_relaxation_years(raw: Any) -> int | None:
    if isinstance(raw, int) and raw >= 0:
        return raw
    if isinstance(raw, str):
        m = re.search(r"(\d{1,2})", raw)
        if m:
            return int(m.group(1))
    return None


@dataclass(slots=True)
class CheckResultDraft:
    field_name: str
    status: EligibilityStatus
    reason: str
    is_mandatory: bool = True
    candidate_value: Any = None
    required_value: Any = None
    evidence_ids: list[str] = field(default_factory=list)
    verification_status: FieldVerificationStatus = FieldVerificationStatus.UNKNOWN


def aggregate_overall_status(checks: list[CheckResultDraft]) -> EligibilityStatus:
    """Strict conservative status aggregation across mandatory checks."""
    mandatory = [c for c in checks if c.is_mandatory]
    if not mandatory:
        return EligibilityStatus.UNKNOWN
    if any(c.status == EligibilityStatus.INELIGIBLE for c in mandatory):
        return EligibilityStatus.INELIGIBLE
    if any(c.status == EligibilityStatus.NEEDS_REVIEW for c in mandatory):
        return EligibilityStatus.NEEDS_REVIEW
    if any(c.status == EligibilityStatus.UNKNOWN for c in mandatory):
        return EligibilityStatus.UNKNOWN
    return EligibilityStatus.ELIGIBLE


class EligibilityEvaluationService:
    """Evaluates candidate eligibility deterministically and stores auditable snapshots."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.profile_repo = ProfileRepository(db)

    def _evidence_for(
        self,
        evidence_rows: list[RecruitmentFieldEvidence],
        field_names: tuple[str, ...],
    ) -> tuple[list[str], FieldVerificationStatus]:
        matching = [e for e in evidence_rows if e.field_name in field_names]
        if not matching:
            return [], FieldVerificationStatus.UNKNOWN
        ids = [str(e.id) for e in matching]
        statuses = {e.verification_status for e in matching}
        if FieldVerificationStatus.CONFLICTING in statuses:
            return ids, FieldVerificationStatus.CONFLICTING
        if FieldVerificationStatus.VERIFIED in statuses:
            return ids, FieldVerificationStatus.VERIFIED
        if FieldVerificationStatus.OCR_REQUIRED in statuses:
            return ids, FieldVerificationStatus.OCR_REQUIRED
        if FieldVerificationStatus.UNVERIFIED in statuses:
            return ids, FieldVerificationStatus.UNVERIFIED
        return ids, FieldVerificationStatus.UNKNOWN

    def _check_age(
        self,
        profile: CandidateProfile,
        *,
        min_age: int | None,
        max_age: int | None,
        cutoff_date: date | None,
        relaxations: dict[str, Any],
        evidence_rows: list[RecruitmentFieldEvidence],
    ) -> CheckResultDraft:
        ev_ids, v_status = self._evidence_for(
            evidence_rows, ("age_limit", "min_age", "max_age", "age_cutoff_date")
        )
        req_payload = {
            "min_age": min_age,
            "max_age": max_age,
            "age_cutoff_date": cutoff_date.isoformat() if cutoff_date else None,
            "age_relaxations": relaxations or {},
        }

        if v_status == FieldVerificationStatus.CONFLICTING:
            return CheckResultDraft(
                field_name="age",
                status=EligibilityStatus.NEEDS_REVIEW,
                reason="Conflicting official evidence exists for age limit or cutoff date.",
                candidate_value=profile.date_of_birth.isoformat() if profile.date_of_birth else None,
                required_value=req_payload,
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        if min_age is None and max_age is None:
            return CheckResultDraft(
                field_name="age",
                status=EligibilityStatus.UNKNOWN,
                reason="No official minimum or maximum age requirement is recorded.",
                candidate_value=profile.date_of_birth.isoformat() if profile.date_of_birth else None,
                required_value=req_payload,
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        if cutoff_date is None:
            return CheckResultDraft(
                field_name="age",
                status=EligibilityStatus.UNKNOWN,
                reason="Official age cutoff date is missing; age cannot be calculated using today's date.",
                candidate_value=profile.date_of_birth.isoformat() if profile.date_of_birth else None,
                required_value=req_payload,
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        if profile.date_of_birth is None:
            return CheckResultDraft(
                field_name="age",
                status=EligibilityStatus.UNKNOWN,
                reason="Candidate date of birth is missing from the profile.",
                candidate_value=None,
                required_value=req_payload,
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        if v_status == FieldVerificationStatus.UNVERIFIED:
            return CheckResultDraft(
                field_name="age",
                status=EligibilityStatus.NEEDS_REVIEW,
                reason="Age rule evidence is UNVERIFIED; verify against official PDF before trusting eligibility.",
                candidate_value=compute_age_on_date(profile.date_of_birth, cutoff_date),
                required_value=req_payload,
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        age_on_cutoff = compute_age_on_date(profile.date_of_birth, cutoff_date)

        if min_age is not None and age_on_cutoff < min_age:
            return CheckResultDraft(
                field_name="age",
                status=EligibilityStatus.INELIGIBLE,
                reason=f"Candidate age ({age_on_cutoff}) on cutoff {cutoff_date.isoformat()} is below minimum age ({min_age}).",
                candidate_value=age_on_cutoff,
                required_value=req_payload,
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        if max_age is not None:
            effective_max = max_age
            relax_note = ""
            if age_on_cutoff > max_age:
                if relaxations:
                    if not profile.category:
                        return CheckResultDraft(
                            field_name="age",
                            status=EligibilityStatus.UNKNOWN,
                            reason=(
                                f"Candidate age ({age_on_cutoff}) exceeds base max age ({max_age}), "
                                "and category is missing so applicable age relaxation cannot be evaluated."
                            ),
                            candidate_value=age_on_cutoff,
                            required_value=req_payload,
                            evidence_ids=ev_ids,
                            verification_status=v_status,
                        )
                    matched_relax = None
                    for k, v in relaxations.items():
                        if _norm(k) == _norm(profile.category):
                            matched_relax = _parse_relaxation_years(v)
                            break
                    if matched_relax is not None:
                        effective_max = max_age + matched_relax
                        relax_note = f" (includes +{matched_relax} yrs {profile.category} relaxation)"

                if age_on_cutoff > effective_max:
                    return CheckResultDraft(
                        field_name="age",
                        status=EligibilityStatus.INELIGIBLE,
                        reason=(
                            f"Candidate age ({age_on_cutoff}) on cutoff {cutoff_date.isoformat()} "
                            f"exceeds maximum age ({effective_max}){relax_note}."
                        ),
                        candidate_value=age_on_cutoff,
                        required_value={**req_payload, "effective_max_age": effective_max},
                        evidence_ids=ev_ids,
                        verification_status=v_status,
                    )

            return CheckResultDraft(
                field_name="age",
                status=EligibilityStatus.ELIGIBLE,
                reason=(
                    f"Candidate age ({age_on_cutoff}) on cutoff {cutoff_date.isoformat()} "
                    f"satisfies the documented age limit (max {effective_max}){relax_note}."
                ),
                candidate_value=age_on_cutoff,
                required_value={**req_payload, "effective_max_age": effective_max},
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        return CheckResultDraft(
            field_name="age",
            status=EligibilityStatus.ELIGIBLE,
            reason=f"Candidate age ({age_on_cutoff}) on cutoff {cutoff_date.isoformat()} meets minimum age ({min_age}).",
            candidate_value=age_on_cutoff,
            required_value=req_payload,
            evidence_ids=ev_ids,
            verification_status=v_status,
        )

    def _check_qualification(
        self,
        profile: CandidateProfile,
        *,
        required_degree: str | None,
        required_specialization: str | None,
        completion_cutoff: date | None,
        evidence_rows: list[RecruitmentFieldEvidence],
    ) -> list[CheckResultDraft]:
        checks: list[CheckResultDraft] = []
        ev_ids, v_status = self._evidence_for(
            evidence_rows, ("qualification_requirements", "required_degree", "required_specialization")
        )

        # Degree check
        if v_status == FieldVerificationStatus.CONFLICTING:
            checks.append(
                CheckResultDraft(
                    field_name="qualification",
                    status=EligibilityStatus.NEEDS_REVIEW,
                    reason="Conflicting official evidence exists for educational qualification.",
                    candidate_value=profile.degree,
                    required_value=required_degree,
                    evidence_ids=ev_ids,
                    verification_status=v_status,
                )
            )
        elif not required_degree:
            checks.append(
                CheckResultDraft(
                    field_name="qualification",
                    status=EligibilityStatus.UNKNOWN,
                    reason="Required degree is not specified or extracted.",
                    candidate_value=profile.degree,
                    required_value=None,
                    evidence_ids=ev_ids,
                    verification_status=v_status,
                )
            )
        elif not profile.degree:
            checks.append(
                CheckResultDraft(
                    field_name="qualification",
                    status=EligibilityStatus.UNKNOWN,
                    reason="Candidate degree is missing from profile.",
                    candidate_value=None,
                    required_value=required_degree,
                    evidence_ids=ev_ids,
                    verification_status=v_status,
                )
            )
        elif v_status == FieldVerificationStatus.UNVERIFIED:
            checks.append(
                CheckResultDraft(
                    field_name="qualification",
                    status=EligibilityStatus.NEEDS_REVIEW,
                    reason="Required degree evidence is UNVERIFIED; verify before concluding eligibility.",
                    candidate_value=profile.degree,
                    required_value=required_degree,
                    evidence_ids=ev_ids,
                    verification_status=v_status,
                )
            )
        else:
            allowed_options = _split_explicit_options(required_degree)
            cand_norm = _norm(profile.degree)
            if "any degree" in allowed_options or "any graduate" in allowed_options:
                degree_ok = True
            else:
                degree_ok = cand_norm in allowed_options
            checks.append(
                CheckResultDraft(
                    field_name="qualification",
                    status=EligibilityStatus.ELIGIBLE if degree_ok else EligibilityStatus.INELIGIBLE,
                    reason=(
                        f"Candidate degree '{profile.degree}' matches required '{required_degree}'."
                        if degree_ok
                        else f"Candidate degree '{profile.degree}' does not exactly match required '{required_degree}' (no unapproved equivalence assumed)."
                    ),
                    candidate_value=profile.degree,
                    required_value=required_degree,
                    evidence_ids=ev_ids,
                    verification_status=v_status,
                )
            )

        # Specialization check (only when required)
        if required_specialization:
            if not profile.specialization:
                checks.append(
                    CheckResultDraft(
                        field_name="specialization",
                        status=EligibilityStatus.UNKNOWN,
                        reason="Candidate specialization is missing from profile.",
                        candidate_value=None,
                        required_value=required_specialization,
                        evidence_ids=ev_ids,
                        verification_status=v_status,
                    )
                )
            elif v_status == FieldVerificationStatus.UNVERIFIED:
                checks.append(
                    CheckResultDraft(
                        field_name="specialization",
                        status=EligibilityStatus.NEEDS_REVIEW,
                        reason="Required specialization evidence is UNVERIFIED.",
                        candidate_value=profile.specialization,
                        required_value=required_specialization,
                        evidence_ids=ev_ids,
                        verification_status=v_status,
                    )
                )
            else:
                spec_opts = _split_explicit_options(required_specialization)
                spec_ok = _norm(profile.specialization) in spec_opts
                checks.append(
                    CheckResultDraft(
                        field_name="specialization",
                        status=EligibilityStatus.ELIGIBLE if spec_ok else EligibilityStatus.INELIGIBLE,
                        reason=(
                            f"Candidate specialization '{profile.specialization}' matches required '{required_specialization}'."
                            if spec_ok
                            else f"Candidate specialization '{profile.specialization}' does not match required '{required_specialization}'."
                        ),
                        candidate_value=profile.specialization,
                        required_value=required_specialization,
                        evidence_ids=ev_ids,
                        verification_status=v_status,
                    )
                )

        # Degree completion cutoff check (never treat expected graduation as completed!)
        if completion_cutoff and required_degree:
            if profile.graduation_date is not None:
                completed_in_time = profile.graduation_date <= completion_cutoff
                checks.append(
                    CheckResultDraft(
                        field_name="degree_completion",
                        status=EligibilityStatus.ELIGIBLE if completed_in_time else EligibilityStatus.INELIGIBLE,
                        reason=(
                            f"Actual graduation date {profile.graduation_date.isoformat()} is on or before cutoff {completion_cutoff.isoformat()}."
                            if completed_in_time
                            else f"Actual graduation date {profile.graduation_date.isoformat()} is after cutoff {completion_cutoff.isoformat()}."
                        ),
                        candidate_value=profile.graduation_date.isoformat(),
                        required_value=completion_cutoff.isoformat(),
                        evidence_ids=ev_ids,
                        verification_status=v_status,
                    )
                )
            elif profile.expected_graduation_date is not None:
                if profile.expected_graduation_date > completion_cutoff:
                    checks.append(
                        CheckResultDraft(
                            field_name="degree_completion",
                            status=EligibilityStatus.INELIGIBLE,
                            reason=(
                                f"Expected graduation date {profile.expected_graduation_date.isoformat()} is after "
                                f"official cutoff {completion_cutoff.isoformat()}. Expected degrees are not treated as completed."
                            ),
                            candidate_value={"expected_graduation_date": profile.expected_graduation_date.isoformat()},
                            required_value=completion_cutoff.isoformat(),
                            evidence_ids=ev_ids,
                            verification_status=v_status,
                        )
                    )
                else:
                    checks.append(
                        CheckResultDraft(
                            field_name="degree_completion",
                            status=EligibilityStatus.UNKNOWN,
                            reason=(
                                "Degree is only expected (not yet completed). Actual completion date and final result "
                                "availability before the official cutoff must be confirmed."
                            ),
                            candidate_value={"expected_graduation_date": profile.expected_graduation_date.isoformat()},
                            required_value=completion_cutoff.isoformat(),
                            evidence_ids=ev_ids,
                            verification_status=v_status,
                        )
                    )
            else:
                checks.append(
                    CheckResultDraft(
                        field_name="degree_completion",
                        status=EligibilityStatus.UNKNOWN,
                        reason="Actual graduation date is missing from candidate profile.",
                        candidate_value=None,
                        required_value=completion_cutoff.isoformat(),
                        evidence_ids=ev_ids,
                        verification_status=v_status,
                    )
                )

        return checks

    def _evaluate_extra_rule(
        self,
        profile: CandidateProfile,
        rule: EligibilityRule,
        evidence_rows: list[RecruitmentFieldEvidence],
    ) -> CheckResultDraft:
        rtype = rule.rule_type
        val = rule.value_json
        ev_ids, v_status = self._evidence_for(evidence_rows, (rule.field_name or rtype.value.lower(),))
        if v_status == FieldVerificationStatus.CONFLICTING:
            return CheckResultDraft(
                field_name=rule.field_name or rtype.value.lower(),
                status=EligibilityStatus.NEEDS_REVIEW,
                is_mandatory=rule.is_mandatory,
                reason=f"Conflicting official evidence for rule '{rule.description}'.",
                required_value=val,
                evidence_ids=ev_ids,
                verification_status=v_status,
            )

        if rtype == EligibilityRuleType.NATIONALITY:
            req_str = str(val) if val is not None else ""
            if not req_str:
                return CheckResultDraft("nationality", EligibilityStatus.UNKNOWN, "Nationality rule value missing.", rule.is_mandatory)
            if not profile.nationality:
                return CheckResultDraft("nationality", EligibilityStatus.UNKNOWN, "Candidate nationality is missing.", rule.is_mandatory, required_value=req_str, evidence_ids=ev_ids, verification_status=v_status)
            ok = _norm(profile.nationality) in _split_explicit_options(req_str)
            return CheckResultDraft(
                "nationality",
                EligibilityStatus.ELIGIBLE if ok else EligibilityStatus.INELIGIBLE,
                f"Candidate nationality '{profile.nationality}' {'matches' if ok else 'does not match'} required '{req_str}'.",
                rule.is_mandatory,
                profile.nationality,
                req_str,
                ev_ids,
                v_status,
            )

        if rtype == EligibilityRuleType.DOMICILE:
            req_str = str(val) if val is not None else ""
            cand_dom = profile.state_of_domicile or profile.home_state
            if not req_str:
                return CheckResultDraft("domicile", EligibilityStatus.UNKNOWN, "Domicile requirement not specified.", rule.is_mandatory)
            if not cand_dom:
                return CheckResultDraft("domicile", EligibilityStatus.UNKNOWN, "Candidate state of domicile is missing.", rule.is_mandatory, required_value=req_str, evidence_ids=ev_ids, verification_status=v_status)
            ok = _norm(cand_dom) in _split_explicit_options(req_str)
            return CheckResultDraft(
                "domicile",
                EligibilityStatus.ELIGIBLE if ok else EligibilityStatus.INELIGIBLE,
                f"Candidate domicile '{cand_dom}' {'matches' if ok else 'does not match'} required '{req_str}'.",
                rule.is_mandatory,
                cand_dom,
                req_str,
                ev_ids,
                v_status,
            )

        if rtype == EligibilityRuleType.CGPA_MIN:
            if not isinstance(val, dict):
                return CheckResultDraft("marks", EligibilityStatus.UNKNOWN, "Minimum marks rule value invalid.", rule.is_mandatory, required_value=val)
            min_cgpa = val.get("min_cgpa")
            min_pct = val.get("min_percentage")
            if min_cgpa is not None:
                if profile.cgpa is None:
                    return CheckResultDraft("cgpa", EligibilityStatus.UNKNOWN, "Candidate CGPA is missing.", rule.is_mandatory, required_value=min_cgpa, evidence_ids=ev_ids, verification_status=v_status)
                ok = Decimal(str(profile.cgpa)) >= Decimal(str(min_cgpa))
                return CheckResultDraft(
                    "cgpa",
                    EligibilityStatus.ELIGIBLE if ok else EligibilityStatus.INELIGIBLE,
                    f"Candidate CGPA {profile.cgpa} {'meets' if ok else 'is below'} minimum {min_cgpa}.",
                    rule.is_mandatory,
                    str(profile.cgpa),
                    min_cgpa,
                    ev_ids,
                    v_status,
                )
            if min_pct is not None:
                if profile.percentage is None:
                    return CheckResultDraft("percentage", EligibilityStatus.UNKNOWN, "Candidate percentage is missing.", rule.is_mandatory, required_value=min_pct, evidence_ids=ev_ids, verification_status=v_status)
                ok = Decimal(str(profile.percentage)) >= Decimal(str(min_pct))
                return CheckResultDraft(
                    "percentage",
                    EligibilityStatus.ELIGIBLE if ok else EligibilityStatus.INELIGIBLE,
                    f"Candidate percentage {profile.percentage}% {'meets' if ok else 'is below'} minimum {min_pct}%.",
                    rule.is_mandatory,
                    str(profile.percentage),
                    min_pct,
                    ev_ids,
                    v_status,
                )

        if rtype == EligibilityRuleType.EXPERIENCE:
            req_months = int(val.get("min_months", 0)) if isinstance(val, dict) else (int(val) if isinstance(val, (int, float)) else None)
            if req_months is None:
                return CheckResultDraft("experience", EligibilityStatus.UNKNOWN, "Required experience months not specified.", rule.is_mandatory)
            if profile.total_experience_months is None:
                return CheckResultDraft("experience", EligibilityStatus.UNKNOWN, "Candidate work experience is missing.", rule.is_mandatory, required_value=req_months, evidence_ids=ev_ids, verification_status=v_status)
            ok = profile.total_experience_months >= req_months
            return CheckResultDraft(
                "experience",
                EligibilityStatus.ELIGIBLE if ok else EligibilityStatus.INELIGIBLE,
                f"Candidate experience ({profile.total_experience_months} months) {'meets' if ok else 'is below'} required ({req_months} months).",
                rule.is_mandatory,
                profile.total_experience_months,
                req_months,
                ev_ids,
                v_status,
            )

        if rtype == EligibilityRuleType.SKILL and isinstance(val, dict) and val.get("certificate"):
            req_cert = str(val["certificate"])
            cand_certs = {_norm(c) for c in (profile.certificates or [])}
            if not cand_certs:
                return CheckResultDraft("certificate", EligibilityStatus.UNKNOWN, f"Required certificate '{req_cert}' cannot be checked; no certificates recorded.", rule.is_mandatory, required_value=req_cert, evidence_ids=ev_ids, verification_status=v_status)
            ok = _norm(req_cert) in cand_certs
            return CheckResultDraft(
                "certificate",
                EligibilityStatus.ELIGIBLE if ok else EligibilityStatus.INELIGIBLE,
                f"Required certificate '{req_cert}' {'found' if ok else 'missing'} in candidate profile.",
                rule.is_mandatory,
                list(profile.certificates or []),
                req_cert,
                ev_ids,
                v_status,
            )

        return CheckResultDraft(
            field_name=rule.field_name or rtype.value.lower(),
            status=EligibilityStatus.UNKNOWN,
            is_mandatory=rule.is_mandatory,
            reason=f"Rule '{rule.description}' requires explicit structured evaluation data.",
            required_value=val,
            evidence_ids=ev_ids,
            verification_status=v_status,
        )

    def evaluate(
        self,
        *,
        opportunity_id: uuid.UUID,
        recruitment_post_id: uuid.UUID | None = None,
        profile_key: str = "default",
    ) -> EligibilityEvaluation:
        """Execute deterministic eligibility evaluation and persist immutable snapshot."""
        profile = self.profile_repo.get_or_create_default(profile_key)
        latest_version = self.profile_repo.get_latest_version(profile.id)

        opp = self.db.scalars(
            select(Opportunity)
            .where(Opportunity.id == opportunity_id)
            .options(selectinload(Opportunity.eligibility_rules))
        ).unique().first()
        if opp is None:
            raise NotFoundError(f"Opportunity {opportunity_id} was not found.")

        post: RecruitmentPost | None = None
        if recruitment_post_id is not None:
            post = self.db.scalars(
                select(RecruitmentPost).where(
                    RecruitmentPost.id == recruitment_post_id,
                    RecruitmentPost.opportunity_id == opp.id,
                )
            ).first()
            if post is None:
                raise NotFoundError(
                    f"Recruitment post {recruitment_post_id} was not found for opportunity {opportunity_id}."
                )

        ev_stmt = select(RecruitmentFieldEvidence).where(
            RecruitmentFieldEvidence.opportunity_id == opp.id
        )
        if post is not None:
            ev_stmt = ev_stmt.where(
                (RecruitmentFieldEvidence.recruitment_post_id == post.id)
                | (RecruitmentFieldEvidence.recruitment_post_id.is_(None))
            )
        evidence_rows = list(self.db.scalars(ev_stmt).all())

        checks: list[CheckResultDraft] = []

        # 1. Age check
        min_age = post.min_age if post else None
        max_age = post.max_age if post else None
        cutoff = (
            post.age_cutoff_date
            if post and post.age_cutoff_date
            else (
                date.fromisoformat(opp.metadata_json["age_cutoff_date"])
                if isinstance((opp.metadata_json or {}).get("age_cutoff_date"), str)
                else None
            )
        )
        relaxations = (post.age_relaxations_json if post else {}) or {}
        checks.append(
            self._check_age(
                profile,
                min_age=min_age,
                max_age=max_age,
                cutoff_date=cutoff,
                relaxations=relaxations,
                evidence_rows=evidence_rows,
            )
        )

        # 2. Educational qualification, specialization & completion cutoff
        req_degree = post.required_degree if post else None
        req_spec = post.required_specialization if post else None
        completion_cutoff = (
            opp.application_deadline_at.date()
            if opp.application_deadline_at
            else cutoff
        )
        checks.extend(
            self._check_qualification(
                profile,
                required_degree=req_degree,
                required_specialization=req_spec,
                completion_cutoff=completion_cutoff,
                evidence_rows=evidence_rows,
            )
        )

        # 3. Post-level explicit nationality / domicile / experience checks if present
        if post is not None and post.nationality_requirement:
            dummy = EligibilityRule(
                opportunity_id=opp.id,
                rule_type=EligibilityRuleType.NATIONALITY,
                field_name="nationality_requirement",
                value_json=post.nationality_requirement,
                description="Nationality requirement",
                is_mandatory=True,
            )
            checks.append(self._evaluate_extra_rule(profile, dummy, evidence_rows))

        if post is not None and post.domicile_requirement:
            dummy = EligibilityRule(
                opportunity_id=opp.id,
                rule_type=EligibilityRuleType.DOMICILE,
                field_name="domicile_requirement",
                value_json=post.domicile_requirement,
                description="Domicile requirement",
                is_mandatory=True,
            )
            checks.append(self._evaluate_extra_rule(profile, dummy, evidence_rows))

        # 4. Structured opportunity-level EligibilityRule records (CGPA, %, exp, certs, etc.)
        for rule in opp.eligibility_rules:
            checks.append(self._evaluate_extra_rule(profile, rule, evidence_rows))

        overall = aggregate_overall_status(checks)
        unknown_fields = sorted({c.field_name for c in checks if c.status == EligibilityStatus.UNKNOWN})
        conflicting_fields = sorted(
            {
                c.field_name
                for c in checks
                if c.verification_status == FieldVerificationStatus.CONFLICTING
            }
        )

        evaluation = EligibilityEvaluation(
            profile_id=profile.id,
            profile_version_id=latest_version.id if latest_version else None,
            profile_version_number=profile.profile_version or 1,
            opportunity_id=opp.id,
            recruitment_post_id=post.id if post else None,
            overall_status=overall,
            rules_engine_version=RULES_ENGINE_VERSION,
            profile_snapshot_json=serialize_profile_snapshot(profile),
            unknown_fields_json=unknown_fields,
            conflicting_fields_json=conflicting_fields,
            evaluated_at=utc_now(),
        )
        self.db.add(evaluation)
        self.db.flush()

        for c in checks:
            self.db.add(
                EligibilityEvaluationCheck(
                    evaluation_id=evaluation.id,
                    field_name=c.field_name,
                    status=c.status,
                    is_mandatory=c.is_mandatory,
                    reason=c.reason,
                    candidate_value_json=c.candidate_value,
                    required_value_json=c.required_value,
                    evidence_ids_json=c.evidence_ids,
                    verification_status=c.verification_status,
                )
            )

        self.db.commit()
        return self.get_evaluation(evaluation.id)

    def get_evaluation(self, evaluation_id: uuid.UUID) -> EligibilityEvaluation:
        row = self.db.scalars(
            select(EligibilityEvaluation)
            .where(EligibilityEvaluation.id == evaluation_id)
            .options(selectinload(EligibilityEvaluation.checks))
        ).unique().first()
        if row is None:
            raise NotFoundError(f"Eligibility evaluation {evaluation_id} was not found.")
        return row

    def list_evaluations(
        self,
        *,
        opportunity_id: uuid.UUID | None = None,
        recruitment_post_id: uuid.UUID | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[EligibilityEvaluation], int]:
        conditions = []
        if opportunity_id is not None:
            conditions.append(EligibilityEvaluation.opportunity_id == opportunity_id)
        if recruitment_post_id is not None:
            conditions.append(EligibilityEvaluation.recruitment_post_id == recruitment_post_id)

        count_stmt = select(func.count(EligibilityEvaluation.id))
        stmt = select(EligibilityEvaluation).options(selectinload(EligibilityEvaluation.checks))
        if conditions:
            count_stmt = count_stmt.where(*conditions)
            stmt = stmt.where(*conditions)

        total = int(self.db.scalar(count_stmt) or 0)
        items = list(
            self.db.scalars(
                stmt.order_by(EligibilityEvaluation.evaluated_at.desc())
                .limit(limit)
                .offset(offset)
            )
            .unique()
            .all()
        )
        return items, total

