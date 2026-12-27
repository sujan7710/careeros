"""Business logic for editable candidate profile management and versioning."""

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.enums import ActorType
from app.repositories.profile_repository import ProfileRepository
from app.schemas.profile import (
    CandidateProfilePatch,
    CandidateProfileResponse,
    CandidateProfileUpdate,
)


class ProfileService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ProfileRepository(db)

    def get_profile(self, profile_key: str = "default") -> CandidateProfileResponse:
        profile = self.repo.get_or_create_default(profile_key)
        return CandidateProfileResponse.model_validate(profile)

    def update_profile(
        self, payload: CandidateProfileUpdate, profile_key: str = "default"
    ) -> CandidateProfileResponse:
        profile = self.repo.get_or_create_default(profile_key)
        updated = self.repo.update_profile(profile, payload, partial=False)
        self._audit(updated, profile_key, "PROFILE_UPDATED")
        return CandidateProfileResponse.model_validate(updated)

    def patch_profile(
        self, payload: CandidateProfilePatch, profile_key: str = "default"
    ) -> CandidateProfileResponse:
        profile = self.repo.get_or_create_default(profile_key)
        updated = self.repo.update_profile(profile, payload, partial=True)
        self._audit(updated, profile_key, "PROFILE_PATCHED")
        return CandidateProfileResponse.model_validate(updated)

    def _audit(self, updated, profile_key: str, action: str) -> None:
        audit = AuditEvent(
            actor_type=ActorType.USER,
            actor_id=profile_key,
            action=action,
            entity_type="candidate_profile",
            entity_id=str(updated.id),
            details_json={
                "profile_version": updated.profile_version,
                "skill_count": len(updated.skills),
                "monitoring_daily_digest": updated.monitoring_daily_digest,
                "monitoring_urgent_alerts": updated.monitoring_urgent_alerts,
            },
        )
        self.db.add(audit)
        self.db.commit()
