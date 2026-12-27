"""Authenticated intelligent alerts API routes."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.auth import User
from app.models.enums import AlertSeverity, AlertStatus, AlertType
from app.schemas.alert import (
    AlertGenerateRequest,
    AlertGenerateResponse,
    AlertListResponse,
    AlertResponse,
    AlertSummaryResponse,
    AlertUpdate,
)
from app.services.alert_service import AlertService

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get("/summary", response_model=AlertSummaryResponse)
def get_alert_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertSummaryResponse:
    return AlertService(db).get_summary(current_user)


@router.post("/generate", response_model=AlertGenerateResponse)
def generate_alerts(
    payload: AlertGenerateRequest = AlertGenerateRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertGenerateResponse:
    return AlertService(db).generate_all_alerts_for_user(
        current_user, reference_date=payload.reference_date
    )


@router.get("", response_model=AlertListResponse)
def list_alerts(
    alert_type: AlertType | None = None,
    status_filter: AlertStatus | None = Query(default=None, alias="status"),
    severity: AlertSeverity | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertListResponse:
    rows, total = AlertService(db).list_alerts(
        current_user,
        alert_type=alert_type,
        status=status_filter,
        severity=severity,
        limit=limit,
        offset=offset,
    )
    return AlertListResponse(
        items=[AlertResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{alert_id}", response_model=AlertResponse)
def get_alert(
    alert_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertResponse:
    return AlertResponse.model_validate(AlertService(db).get_alert(current_user, alert_id))


@router.patch("/{alert_id}", response_model=AlertResponse)
def update_alert(
    alert_id: uuid.UUID,
    payload: AlertUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertResponse:
    row = AlertService(db).update_alert(current_user, alert_id, payload)
    return AlertResponse.model_validate(row)


@router.post("/{alert_id}/read", response_model=AlertResponse)
def mark_alert_read(
    alert_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertResponse:
    return AlertResponse.model_validate(AlertService(db).mark_read(current_user, alert_id))


@router.post("/{alert_id}/dismiss", response_model=AlertResponse)
def dismiss_alert(
    alert_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertResponse:
    return AlertResponse.model_validate(AlertService(db).dismiss(current_user, alert_id))

