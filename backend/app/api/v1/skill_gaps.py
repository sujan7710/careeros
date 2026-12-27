"""Authenticated Explainable Skill Gap Analysis endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.auth import User
from app.schemas.resume_intelligence import (
    SkillGapAnalysisListResponse,
    SkillGapAnalysisResponse,
    SkillGapAnalyzeRequest,
)
from app.services.skill_gap_service import ExplainableSkillGapService

router = APIRouter(prefix="/skill-gaps", tags=["Skill Gaps"])


@router.post("/analyze", response_model=SkillGapAnalysisResponse, status_code=status.HTTP_201_CREATED)
def analyze_skill_gap(
    payload: SkillGapAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SkillGapAnalysisResponse:
    analysis = ExplainableSkillGapService(db).analyze(
        user=current_user,
        resume_id=payload.resume_id,
        opportunity_id=payload.opportunity_id,
        recruitment_post_id=payload.recruitment_post_id,
    )
    return SkillGapAnalysisResponse.model_validate(analysis)


@router.get("", response_model=SkillGapAnalysisListResponse)
def list_skill_gap_analyses(
    opportunity_id: uuid.UUID | None = None,
    resume_id: uuid.UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SkillGapAnalysisListResponse:
    rows, total = ExplainableSkillGapService(db).list_analyses(
        current_user,
        opportunity_id=opportunity_id,
        resume_id=resume_id,
        limit=limit,
        offset=offset,
    )
    return SkillGapAnalysisListResponse(
        items=[SkillGapAnalysisResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/opportunities/{opportunity_id}", response_model=SkillGapAnalysisListResponse)
def list_opportunity_skill_gaps(
    opportunity_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SkillGapAnalysisListResponse:
    rows, total = ExplainableSkillGapService(db).list_analyses(
        current_user,
        opportunity_id=opportunity_id,
        limit=limit,
        offset=offset,
    )
    return SkillGapAnalysisListResponse(
        items=[SkillGapAnalysisResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{analysis_id}", response_model=SkillGapAnalysisResponse)
def get_skill_gap_analysis(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SkillGapAnalysisResponse:
    analysis = ExplainableSkillGapService(db).get_analysis(current_user, analysis_id)
    return SkillGapAnalysisResponse.model_validate(analysis)

