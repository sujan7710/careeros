"""Authenticated daily career digest API routes (Asia/Kolkata)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.auth import User
from app.schemas.digest import DigestGenerateRequest, DigestListResponse, DigestResponse
from app.services.digest_service import DigestService

router = APIRouter(prefix="/digest", tags=["Daily Digest"])


@router.get("/today", response_model=DigestResponse)
def get_today_digest(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DigestResponse:
    digest = DigestService(db).get_or_generate_digest(current_user)
    return DigestResponse.model_validate(digest)


@router.get("/history", response_model=DigestListResponse)
def get_digest_history(
    limit: int = Query(default=30, ge=1, le=90),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DigestListResponse:
    items, total = DigestService(db).list_history(current_user, limit=limit, offset=offset)
    return DigestListResponse(
        items=[DigestResponse.model_validate(d) for d in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/generate", response_model=DigestResponse)
def generate_digest(
    payload: DigestGenerateRequest = DigestGenerateRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DigestResponse:
    digest = DigestService(db).get_or_generate_digest(
        current_user,
        digest_date=payload.digest_date,
        force_refresh=payload.force_refresh,
    )
    return DigestResponse.model_validate(digest)

