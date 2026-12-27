"""Repository and snapshot helpers for candidate profiles and skills."""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.candidate import CandidateProfile, CandidateSkill
from app.models.eligibility import CandidateProfileVersion
from app.schemas.profile import CandidateProfilePatch, CandidateProfileUpdate


def serialize_profile_snapshot(profile: CandidateProfile) -> dict[str, Any]:
    """Create a JSON-safe immutable snapshot of eligibility-relevant profile fields."""

    def _safe(val: Any) -> Any:
        if isinstance(val, date):
            return val.isoformat()
        if isinstance(val, Decimal):
            return str(val)
        return val

    return {
        "profile_version": profile.profile_version,
        "date_of_birth": _safe(profile.date_of_birth),
        "nationality": profile.nationality,
        "home_state": profile.home_state,
        "state_of_domicile": profile.state_of_domicile,
        "category": profile.category,
        "gender": profile.gender,
        "degree_level": profile.degree_level,
        "degree": profile.degree,
        "specialization": profile.specialization,
        "university": profile.university,
        "education_status": profile.education_status.value if profile.education_status else None,
        "graduation_date": _safe(profile.graduation_date),
        "expected_graduation_date": _safe(profile.expected_graduation_date),
        "cgpa": _safe(profile.cgpa),
        "cgpa_scale": _safe(profile.cgpa_scale),
        "percentage": _safe(profile.percentage),
        "active_backlogs": profile.active_backlogs,
        "total_experience_months": profile.total_experience_months,
        "certificates": list(profile.certificates or []),
        "skills": [s.name for s in (profile.skills or [])],
    }


class ProfileRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_key(self, profile_key: str = "default") -> CandidateProfile | None:
        stmt = (
            select(CandidateProfile)
            .where(CandidateProfile.profile_key == profile_key)
            .options(selectinload(CandidateProfile.skills))
        )
        return self.db.scalars(stmt).first()

    def get_or_create_default(
        self, profile_key: str = "default", *, commit: bool = True
    ) -> CandidateProfile:
        profile = self.get_by_key(profile_key)
        if profile is not None:
            return profile

        profile = CandidateProfile(profile_key=profile_key, profile_version=1)
        self.db.add(profile)
        self.db.flush()
        self.db.add(
            CandidateProfileVersion(
                profile_id=profile.id,
                version_number=1,
                snapshot_json=serialize_profile_snapshot(profile),
            )
        )
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return self.get_by_key(profile_key)  # type: ignore[return-value]

    def get_latest_version(self, profile_id) -> CandidateProfileVersion | None:
        return self.db.scalars(
            select(CandidateProfileVersion)
            .where(CandidateProfileVersion.profile_id == profile_id)
            .order_by(CandidateProfileVersion.version_number.desc())
        ).first()

    def update_profile(
        self,
        profile: CandidateProfile,
        payload: CandidateProfileUpdate | CandidateProfilePatch,
        *,
        partial: bool = False,
    ) -> CandidateProfile:
        update_data = payload.model_dump(exclude={"skills"}, exclude_unset=partial)
        if "preferred_gov_categories" in update_data and update_data["preferred_gov_categories"] is not None:
            update_data["preferred_gov_categories"] = [
                cat.value if hasattr(cat, "value") else str(cat)
                for cat in update_data["preferred_gov_categories"]
            ]

        for field, value in update_data.items():
            setattr(profile, field, value)

        if payload.skills is not None:
            existing_by_key = {skill.name.lower(): skill for skill in profile.skills}
            incoming_keys: set[str] = set()
            new_skills: list[CandidateSkill] = []

            for skill_input in payload.skills:
                key = skill_input.name.lower()
                if key in incoming_keys:
                    continue
                incoming_keys.add(key)

                existing = existing_by_key.get(key)
                if existing is not None:
                    existing.name = skill_input.name
                    existing.category = skill_input.category
                    existing.proficiency = skill_input.proficiency
                    existing.years_experience = skill_input.years_experience
                    new_skills.append(existing)
                else:
                    new_skills.append(
                        CandidateSkill(
                            profile_id=profile.id,
                            name=skill_input.name,
                            category=skill_input.category,
                            proficiency=skill_input.proficiency,
                            years_experience=skill_input.years_experience,
                        )
                    )
            profile.skills = new_skills

        profile.profile_version = (profile.profile_version or 1) + 1
        self.db.flush()
        self.db.add(
            CandidateProfileVersion(
                profile_id=profile.id,
                version_number=profile.profile_version,
                snapshot_json=serialize_profile_snapshot(profile),
            )
        )
        self.db.commit()
        return self.get_by_key(profile.profile_key)  # type: ignore[return-value]
