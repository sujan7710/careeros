"""Authenticated Application Tracker CRUD and summary endpoints."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.auth import User
from app.models.enums import ApplicationStatus, ApplicationType
from app.schemas.application import (
    ApplicationCreate,
    ApplicationListResponse,
    ApplicationResponse,
    ApplicationSummaryResponse,
    ApplicationUpdate,
)
from app.services.application_service import ApplicationService

router = APIRouter(prefix="/applications", tags=["Applications"])


@router.get("/summary", response_model=ApplicationSummaryResponse)
def get_application_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationSummaryResponse:
    return ApplicationService(db).get_summary(current_user)


@router.get("", response_model=ApplicationListResponse)
def list_applications(
    application_type: ApplicationType | None = None,
    organization: str | None = None,
    status_filter: ApplicationStatus | None = Query(default=None, alias="status"),
    deadline_from: date | None = None,
    deadline_to: date | None = None,
    exam_from: date | None = None,
    exam_to: date | None = None,
    search: str | None = Query(default=None, max_length=200),
    sort_by: str = Query(default="created_at", pattern="^(created_at|updated_at|deadline|exam_date)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationListResponse:
    rows, total = ApplicationService(db).list_applications(
        current_user,
        application_type=application_type,
        organization=organization,
        status=status_filter,
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        exam_from=exam_from,
        exam_to=exam_to,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )
    return ApplicationListResponse(
        items=[ApplicationResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED)
def create_application(
    payload: ApplicationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    row = ApplicationService(db).create_application(current_user, payload)
    return ApplicationResponse.model_validate(row)


@router.get("/{application_id}", response_model=ApplicationResponse)
def get_application(
    application_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    row = ApplicationService(db).get_application(current_user, application_id)
    return ApplicationResponse.model_validate(row)


@router.patch("/{application_id}", response_model=ApplicationResponse)
def update_application(
    application_id: uuid.UUID,
    payload: ApplicationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApplicationResponse:
    row = ApplicationService(db).update_application(current_user, application_id, payload)
    return ApplicationResponse.model_validate(row)


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(
    application_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    ApplicationService(db).delete_application(current_user, application_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

