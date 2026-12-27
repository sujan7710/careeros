"""Batch monitoring run and status API routes."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.enums import (
    DocumentExtractionStatus,
    OpportunityStatus,
    SourceCheckStatus,
    SourceReviewStatus,
)
from app.models.opportunity import Opportunity
from app.models.source import MonitorRun, RawDocument, Source, SourceCheck
from app.repositories.source_repository import SourceRepository
from app.schemas.monitor import (
    MonitorRunListResponse,
    MonitorRunRequest,
    MonitorRunResponse,
    MonitorStatusResponse,
    SourceErrorSummary,
)
from app.services.ingestion_service import IngestionService

router = APIRouter(prefix="/monitor", tags=["Monitoring"])


@router.post(
    "/run",
    response_model=MonitorRunResponse,
    summary="Trigger a monitoring batch across targeted or all active+reviewed sources",
)
async def run_monitor(
    payload: MonitorRunRequest = MonitorRunRequest(),
    db: Session = Depends(get_db),
) -> MonitorRunResponse:
    service = IngestionService(db)
    run = await service.run_monitoring_batch(
        source_ids=payload.source_ids,
        trigger_type="MANUAL",
    )
    return MonitorRunResponse.model_validate(run)


@router.get(
    "/runs",
    response_model=MonitorRunListResponse,
    summary="List aggregate monitoring run history",
)
def list_monitor_runs(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> MonitorRunListResponse:
    repo = SourceRepository(db)
    items, total = repo.list_monitor_runs(limit=limit, offset=offset)
    return MonitorRunListResponse(
        items=[MonitorRunResponse.model_validate(r) for r in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/status",
    response_model=MonitorStatusResponse,
    summary="Get overall monitoring health and document extraction status",
)
def get_monitor_status(db: Session = Depends(get_db)) -> MonitorStatusResponse:
    total_sources = int(db.scalar(select(func.count(Source.id))) or 0)
    active_sources = int(
        db.scalar(
            select(func.count(Source.id)).where(
                Source.is_active.is_(True),
                Source.review_status == SourceReviewStatus.ACTIVE,
            )
        )
        or 0
    )
    needs_review_sources = int(
        db.scalar(
            select(func.count(Source.id)).where(
                Source.review_status == SourceReviewStatus.NEEDS_CONNECTOR_REVIEW
            )
        )
        or 0
    )
    total_documents = int(db.scalar(select(func.count(RawDocument.id))) or 0)
    ocr_required_documents = int(
        db.scalar(
            select(func.count(RawDocument.id)).where(
                RawDocument.extraction_status == DocumentExtractionStatus.OCR_REQUIRED
            )
        )
        or 0
    )
    sources_succeeded = int(
        db.scalar(
            select(func.count(Source.id)).where(
                Source.last_status.in_([SourceCheckStatus.SUCCESS, SourceCheckStatus.PARTIAL])
            )
        )
        or 0
    )
    failed_sources_rows = list(
        db.scalars(
            select(Source)
            .where(Source.last_status.in_([SourceCheckStatus.FAILED, SourceCheckStatus.RATE_LIMITED]))
            .order_by(Source.last_checked_at.desc())
        ).all()
    )
    sources_failed = len(failed_sources_rows)
    repo = SourceRepository(db)
    latest_checks = repo.get_latest_checks_by_source([s.id for s in failed_sources_rows])
    source_errors = [
        SourceErrorSummary(
            source_id=s.id,
            source_name=s.name,
            status=s.last_status.value if s.last_status else "FAILED",
            http_status=latest_checks[s.id].http_status if s.id in latest_checks else None,
            error_message=latest_checks[s.id].error_message if s.id in latest_checks else None,
            checked_at=s.last_checked_at,
        )
        for s in failed_sources_rows
    ]

    agg = db.execute(
        select(
            func.coalesce(func.sum(SourceCheck.items_discovered), 0),
            func.coalesce(func.sum(SourceCheck.items_new), 0),
            func.coalesce(func.sum(SourceCheck.items_updated), 0),
        )
    ).one()
    items_discovered = int(agg[0] or 0)
    items_new = int(agg[1] or 0)
    items_updated = int(agg[2] or 0)
    duplicate_opportunities = max(0, items_discovered - items_new - items_updated)
    expired_opportunities = int(
        db.scalar(
            select(func.count(Opportunity.id)).where(Opportunity.status == OpportunityStatus.EXPIRED)
        )
        or 0
    )

    last_success = db.scalar(select(func.max(Source.last_successful_check_at)))
    latest_run = db.scalars(
        select(MonitorRun).order_by(MonitorRun.started_at.desc()).limit(1)
    ).first()

    return MonitorStatusResponse(
        total_sources=total_sources,
        active_sources=active_sources,
        needs_review_sources=needs_review_sources,
        total_documents=total_documents,
        ocr_required_documents=ocr_required_documents,
        sources_succeeded=sources_succeeded,
        sources_failed=sources_failed,
        items_discovered=items_discovered,
        items_new=items_new,
        items_updated=items_updated,
        duplicate_opportunities=duplicate_opportunities,
        expired_opportunities=expired_opportunities,
        source_errors=source_errors,
        latest_run=MonitorRunResponse.model_validate(latest_run) if latest_run else None,
        last_successful_check_at=last_success,
    )

