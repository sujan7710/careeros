"""Editable candidate profile API routes (/profile and /candidate-profile)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.profile import (
    CandidateProfilePatch,
    CandidateProfileResponse,
    CandidateProfileUpdate,
)
from app.services.profile_service import ProfileService

router = APIRouter(tags=["Candidate Profile"])


@router.get(
    "/profile",
    response_model=CandidateProfileResponse,
    summary="Get the editable candidate profile (M1-compatible alias)",
)
def get_profile(db: Session = Depends(get_db)) -> CandidateProfileResponse:
    return ProfileService(db).get_profile()


@router.put(
    "/profile",
    response_model=CandidateProfileResponse,
    summary="Update the candidate profile and skills (M1-compatible alias)",
)
def update_profile(
    payload: CandidateProfileUpdate,
    db: Session = Depends(get_db),
) -> CandidateProfileResponse:
    return ProfileService(db).update_profile(payload)


@router.get(
    "/candidate-profile",
    response_model=CandidateProfileResponse,
    summary="Get the editable candidate profile with version number",
)
def get_candidate_profile(db: Session = Depends(get_db)) -> CandidateProfileResponse:
    return ProfileService(db).get_profile()


@router.patch(
    "/candidate-profile",
    response_model=CandidateProfileResponse,
    summary="Partially update the candidate profile and record an immutable version snapshot",
)
def patch_candidate_profile(
    payload: CandidateProfilePatch,
    db: Session = Depends(get_db),
) -> CandidateProfileResponse:
    return ProfileService(db).patch_profile(payload)
