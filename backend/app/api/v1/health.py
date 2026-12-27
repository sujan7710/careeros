"""Health, liveness, readiness, dependency probes, and Prometheus metrics endpoints."""

from pathlib import Path
from typing import Any

import redis
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.metrics import metrics_registry
from app.database.base import utc_now
from app.database.session import check_database_health, get_db
from app.schemas.health import DatabaseHealth, HealthResponse
from app.services.auth_service import AuthService

router = APIRouter(tags=["Health"])


def _check_redis(settings: Settings) -> tuple[bool, str | None]:
    try:
        client = redis.from_url(settings.redis_url, socket_connect_timeout=1.0, socket_timeout=1.0)
        return (bool(client.ping()), None)
    except Exception as exc:
        return False, exc.__class__.__name__


def _check_storage_dir(path_str: str) -> bool:
    try:
        p = Path(path_str)
        p.mkdir(parents=True, exist_ok=True)
        return p.exists() and p.is_dir()
    except OSError:
        return False


@router.get("/health", response_model=HealthResponse, summary="Application & database health check")
def get_health(
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    db_ok, error_type = check_database_health(db)
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp_utc=utc_now(),
        database=DatabaseHealth(
            status="connected" if db_ok else "unavailable",
            dialect=dialect,
            error_type=error_type,
        ),
    )


@router.get("/health/live", summary="Process liveness probe")
def health_live(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    return {"status": "alive", "app": settings.app_name, "version": settings.app_version}


@router.get("/health/ready", summary="Application readiness probe (DB + Redis)")
def health_ready(
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    db_ok, _ = check_database_health(db)
    redis_ok, _ = _check_redis(settings)
    ready = db_ok and (redis_ok or settings.app_env == "test")
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ready" if ready else "not_ready",
        "database": "up" if db_ok else "down",
        "redis": "up" if redis_ok else "down",
    }


@router.get("/health/dependencies", summary="Safe dependency status summary (no secrets)")
def health_dependencies(
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    db_ok, db_err = check_database_health(db)
    redis_ok, redis_err = _check_redis(settings)
    resume_storage_ok = _check_storage_dir(settings.resume_storage_dir)
    raw_storage_ok = _check_storage_dir(settings.raw_document_storage_dir)
    all_ok = db_ok and redis_ok and resume_storage_ok and raw_storage_ok
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ok" if all_ok else "degraded",
        "timestamp_utc": utc_now().isoformat(),
        "dependencies": {
            "postgresql": {"status": "up" if db_ok else "down", "error_type": db_err},
            "redis": {"status": "up" if redis_ok else "down", "error_type": redis_err},
            "resume_storage": {"status": "up" if resume_storage_ok else "down"},
            "raw_document_storage": {"status": "up" if raw_storage_ok else "down"},
        },
        "llm_provider": settings.llm_provider,
        "embedding_provider": settings.embedding_provider,
    }


@router.get("/metrics", response_class=PlainTextResponse, summary="Prometheus-compatible metrics")
def prometheus_metrics(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PlainTextResponse:
    if not settings.metrics_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Metrics disabled.")
    if settings.app_env == "production" and settings.metrics_require_auth_in_production:
        raw_token = request.cookies.get(settings.auth_session_cookie_name)
        if AuthService(db, settings=settings).get_active_session(raw_token) is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    db_ok, _ = check_database_health(db)
    redis_ok, _ = _check_redis(settings)
    body = metrics_registry.render_prometheus(db_ok=db_ok, redis_ok=redis_ok)
    return PlainTextResponse(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")

