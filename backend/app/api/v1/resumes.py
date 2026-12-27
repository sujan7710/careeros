"""Authenticated Resume Management, Parsing, Skill Review, and Comparison endpoints."""

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.database.session import get_db
from app.models.auth import User
from app.models.candidate import Resume
from app.models.enums import SkillConfirmationStatus
from app.schemas.resume_intelligence import (
    ResumeComparisonResponse,
    ResumeListResponse,
    ResumeParsedResponse,
    ResumeSkillConfirmRequest,
    ResumeSkillCounts,
    ResumeSkillResponse,
    ResumeSummaryResponse,
)
from app.services.resume_service import ResumeService
from app.services.skill_normalization_service import SkillNormalizationService

router = APIRouter(prefix="/resumes", tags=["Resumes"])


def _to_summary(resume: Resume, counts_map: dict[uuid.UUID, dict[str, int]]) -> ResumeSummaryResponse:
    counts = counts_map.get(resume.id, {})
    return ResumeSummaryResponse(
        id=resume.id,
        version_number=resume.version_number,
        title=resume.title,
        version_label=resume.version_label,
        file_name=resume.file_name,
        content_hash=resume.content_hash,
        byte_size=resume.byte_size,
        mime_type=resume.mime_type,
        extraction_status=resume.extraction_status,
        extraction_method=resume.extraction_method,
        parser_version=resume.parser_version,
        page_count=resume.page_count,
        extraction_error=resume.extraction_error,
        is_active=resume.is_active,
        skill_counts=ResumeSkillCounts(**counts),
        created_at=resume.created_at,
        updated_at=resume.updated_at,
    )


_UPLOAD_CHUNK_BYTES = 64 * 1024


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Stream upload in chunks and abort immediately if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            max_mb = max_bytes / (1024 * 1024)
            raise AppError(
                f"Resume file exceeds maximum allowed size of {max_mb:.1f} MB.",
                code="FILE_TOO_LARGE",
                status_code=413,
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/upload", response_model=ResumeSummaryResponse, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=200),
    version_label: str | None = Form(default=None, max_length=64),
    activate: bool = Form(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ResumeSummaryResponse:
    file_bytes = await _read_upload_bounded(file, settings.resume_max_upload_bytes)
    service = ResumeService(db, settings=settings)
    resume = service.upload_resume(
        user=current_user,
        file_bytes=file_bytes,
        file_name=file.filename,
        content_type=file.content_type,
        title=title,
        version_label=version_label,
        activate=activate,
    )
    counts = service.skill_counts_map([resume.id])
    return _to_summary(resume, counts)


@router.get("", response_model=ResumeListResponse)
def list_resumes(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeListResponse:
    service = ResumeService(db)
    rows, total = service.list_resumes(current_user, limit=limit, offset=offset)
    counts = service.skill_counts_map([r.id for r in rows])
    return ResumeListResponse(
        items=[_to_summary(r, counts) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/compare", response_model=ResumeComparisonResponse)
def compare_resumes(
    left_id: uuid.UUID = Query(...),
    right_id: uuid.UUID = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeComparisonResponse:
    data = ResumeService(db).compare_resumes(current_user, left_id, right_id)
    return ResumeComparisonResponse(**data)


@router.get("/{resume_id}", response_model=ResumeSummaryResponse)
def get_resume(
    resume_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeSummaryResponse:
    service = ResumeService(db)
    resume = service.get_resume(current_user, resume_id)
    counts = service.skill_counts_map([resume.id])
    return _to_summary(resume, counts)


@router.get("/{resume_id}/download")
def download_resume(
    resume_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    pdf_bytes, safe_name = ResumeService(db).get_resume_download(current_user, resume_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{resume_id}/activate", response_model=ResumeSummaryResponse)
def activate_resume(
    resume_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeSummaryResponse:
    service = ResumeService(db)
    resume = service.activate_resume(current_user, resume_id)
    counts = service.skill_counts_map([resume.id])
    return _to_summary(resume, counts)


@router.post("/{resume_id}/reparse", response_model=ResumeSummaryResponse)
def reparse_resume(
    resume_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeSummaryResponse:
    service = ResumeService(db)
    resume = service.reparse_resume(current_user, resume_id)
    counts = service.skill_counts_map([resume.id])
    return _to_summary(resume, counts)


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(
    resume_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    ResumeService(db).delete_resume(current_user, resume_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{resume_id}/parsed", response_model=ResumeParsedResponse)
def get_parsed_resume(
    resume_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeParsedResponse:
    resume = ResumeService(db).get_resume(current_user, resume_id)
    return ResumeParsedResponse(
        id=resume.id,
        version_number=resume.version_number,
        title=resume.title,
        extraction_status=resume.extraction_status,
        extraction_method=resume.extraction_method,
        parser_version=resume.parser_version,
        page_count=resume.page_count,
        extraction_error=resume.extraction_error,
        extracted_text=resume.extracted_text,
        parsed_data=resume.parsed_data_json or {},
        metadata=resume.metadata_json or {},
    )


@router.get("/{resume_id}/skills", response_model=list[ResumeSkillResponse])
def list_resume_skills(
    resume_id: uuid.UUID,
    confirmation_status: SkillConfirmationStatus | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ResumeSkillResponse]:
    rows = ResumeService(db).list_skills(
        current_user, resume_id, confirmation_status=confirmation_status
    )
    return [ResumeSkillResponse.model_validate(r) for r in rows]


@router.post("/{resume_id}/skills/{skill_id}/confirm", response_model=ResumeSkillResponse)
def confirm_resume_skill(
    resume_id: uuid.UUID,
    skill_id: uuid.UUID,
    payload: ResumeSkillConfirmRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeSkillResponse:
    req = payload or ResumeSkillConfirmRequest()
    row = SkillNormalizationService(db).confirm_skill(
        user=current_user,
        resume_id=resume_id,
        skill_id=skill_id,
        proficiency=req.proficiency,
    )
    return ResumeSkillResponse.model_validate(row)


@router.post("/{resume_id}/skills/{skill_id}/reject", response_model=ResumeSkillResponse)
def reject_resume_skill(
    resume_id: uuid.UUID,
    skill_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeSkillResponse:
    row = SkillNormalizationService(db).reject_skill(
        user=current_user,
        resume_id=resume_id,
        skill_id=skill_id,
    )
    return ResumeSkillResponse.model_validate(row)

