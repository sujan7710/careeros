"""Celery background tasks for source monitoring, alerts, reminders, and daily digests."""

import asyncio
import logging
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

import redis
from redis.exceptions import RedisError
from sqlalchemy import select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.auth import User
from app.models.enums import PipelineType
from app.services.alert_service import AlertService
from app.services.digest_service import DigestService
from app.services.ingestion_service import IngestionService
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@contextmanager
def _redis_overlap_lock(lock_key: str, ttl_seconds: int = 900) -> Iterator[bool]:
    """Acquire a non-blocking Redis lock so overlapping polls do not collide."""
    settings = get_settings()
    acquired = False
    client = None
    try:
        client = redis.from_url(settings.redis_url, socket_connect_timeout=1.0, socket_timeout=1.0)
        acquired = bool(client.set(lock_key, "1", nx=True, ex=ttl_seconds))
    except RedisError:
        # If Redis is temporarily unavailable, proceed without lock rather than silently dropping jobs.
        acquired = True
    try:
        yield acquired
    finally:
        if client is not None and acquired:
            try:
                client.delete(lock_key)
            except RedisError:
                pass


@celery_app.task(
    name="careeros.monitor_source",
    bind=True,
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
)
def monitor_source_task(self: Any, source_id: str) -> dict[str, Any]:
    """Monitor a single configured source by UUID."""
    logger.info("Celery task starting check for source_id=%s", source_id)
    with SessionLocal() as db:
        service = IngestionService(db)
        source = service.source_repo.get_by_id(uuid.UUID(source_id))
        if source is None:
            logger.warning("Source %s not found; skipping task.", source_id)
            return {"status": "not_found", "source_id": source_id}

        check = asyncio.run(service.check_source(source))
        return {
            "check_id": str(check.id),
            "source_id": source_id,
            "status": check.status.value,
            "discovered": check.items_discovered,
            "new": check.items_new,
            "modified": check.items_modified,
        }


@celery_app.task(
    name="careeros.monitor_all_enabled_sources",
    bind=True,
    autoretry_for=(ConnectionError,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 1},
)
def monitor_all_enabled_sources_task(
    self: Any,
    only_due: bool = True,
    trigger_type: str = "SCHEDULED",
) -> dict[str, Any]:
    """Monitor all due active, connector-reviewed sources sequentially with overlap lock."""
    normalized_trigger = trigger_type.strip().upper()
    if normalized_trigger not in ("SCHEDULED", "MANUAL"):
        raise ValueError(
            f"Unsupported trigger_type={trigger_type!r}; expected 'SCHEDULED' or 'MANUAL'."
        )
    with _redis_overlap_lock("careeros:lock:monitor_all_enabled_sources") as acquired:
        if not acquired:
            logger.info("Skipped monitor_all_enabled_sources: another run already holds the lock.")
            return {"status": "skipped_overlap"}
        logger.info(
            "Celery batch monitoring run starting (only_due=%s, trigger_type=%s)",
            only_due,
            normalized_trigger,
        )
        with SessionLocal() as db:
            service = IngestionService(db)
            run = asyncio.run(
                service.run_monitoring_batch(
                    trigger_type=normalized_trigger,
                    only_due=only_due,
                )
            )
            return {
                "run_id": str(run.id),
                "trigger_type": run.trigger_type,
                "status": run.status.value,
                "sources_targeted": run.sources_targeted,
                "sources_succeeded": run.sources_succeeded,
                "sources_failed": run.sources_failed,
                "sources_skipped": run.sources_skipped,
                "items_discovered": run.items_discovered,
                "items_new": run.items_new,
                "items_modified": run.items_modified,
            }


def _run_alerts_for_all_active_users(task_label: str) -> dict[str, Any]:
    total_created = 0
    total_skipped = 0
    with SessionLocal() as db:
        users = list(db.scalars(select(User).where(User.is_active.is_(True))).all())
        svc = AlertService(db)
        for user in users:
            res = svc.generate_all_alerts_for_user(user)
            total_created += res.created_count
            total_skipped += res.skipped_duplicates
    logger.info(
        "Completed %s: users=%d created=%d skipped=%d",
        task_label,
        len(users),
        total_created,
        total_skipped,
    )
    return {
        "task": task_label,
        "users_processed": len(users),
        "created_count": total_created,
        "skipped_duplicates": total_skipped,
    }


@celery_app.task(name="careeros.generate_deadline_alerts", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def generate_deadline_alerts_task(self: Any) -> dict[str, Any]:
    return _run_alerts_for_all_active_users("generate_deadline_alerts")


@celery_app.task(name="careeros.generate_exam_and_interview_reminders", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def generate_exam_and_interview_reminders_task(self: Any) -> dict[str, Any]:
    return _run_alerts_for_all_active_users("generate_exam_and_interview_reminders")


@celery_app.task(name="careeros.process_corrigendum_alerts", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def process_corrigendum_alerts_task(self: Any) -> dict[str, Any]:
    return _run_alerts_for_all_active_users("process_corrigendum_alerts")


@celery_app.task(name="careeros.process_eligibility_change_alerts", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def process_eligibility_change_alerts_task(self: Any) -> dict[str, Any]:
    return _run_alerts_for_all_active_users("process_eligibility_change_alerts")


@celery_app.task(name="careeros.generate_daily_digests", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def generate_daily_digests_task(self: Any) -> dict[str, Any]:
    generated = 0
    with SessionLocal() as db:
        users = list(db.scalars(select(User).where(User.is_active.is_(True))).all())
        svc = DigestService(db)
        for user in users:
            svc.get_or_generate_digest(user)
            generated += 1
    logger.info("Completed generate_daily_digests: users=%d", generated)
    return {"task": "generate_daily_digests", "digests_processed": generated}


def _monitor_pipeline(pipeline: PipelineType, lock_name: str) -> dict[str, Any]:
    with _redis_overlap_lock(f"careeros:lock:{lock_name}") as acquired:
        if not acquired:
            logger.info("Skipped %s: another run already holds the lock.", lock_name)
            return {"status": "skipped_overlap", "pipeline": pipeline.value}
        with SessionLocal() as db:
            service = IngestionService(db)
            targets = [
                s for s in service.source_repo.list_enabled_for_monitoring() if s.pipeline == pipeline
            ]
            if not targets:
                return {"status": "no_active_sources", "pipeline": pipeline.value, "sources_targeted": 0}
            run = asyncio.run(
                service.run_monitoring_batch(
                    source_ids=[s.id for s in targets],
                    trigger_type=f"SCHEDULED_{pipeline.value}",
                    only_due=True,
                )
            )
            return {
                "run_id": str(run.id),
                "pipeline": pipeline.value,
                "status": run.status.value,
                "sources_targeted": run.sources_targeted,
                "sources_succeeded": run.sources_succeeded,
                "sources_failed": run.sources_failed,
                "items_discovered": run.items_discovered,
            }


@celery_app.task(name="careeros.monitor_private_sources", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 1})
def monitor_private_sources_task(self: Any) -> dict[str, Any]:
    return _monitor_pipeline(PipelineType.PRIVATE, "monitor_private_sources")


@celery_app.task(name="careeros.monitor_government_sources", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 1})
def monitor_government_sources_task(self: Any) -> dict[str, Any]:
    return _monitor_pipeline(PipelineType.GOVERNMENT, "monitor_government_sources")


# --- Milestone 7 Background Analytics Tasks ---
@celery_app.task(name="careeros.recalculate_stale_matches", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def recalculate_stale_matches_task(self: Any, batch_limit: int = 200) -> dict[str, Any]:
    from app.services.matching_service import MatchingService

    with _redis_overlap_lock("careeros:lock:recalculate_stale_matches") as acquired:
        if not acquired:
            return {"status": "skipped_overlap"}
        total_calc = 0
        total_skip = 0
        with SessionLocal() as db:
            users = list(db.scalars(select(User).where(User.is_active.is_(True))).all())
            svc = MatchingService(db)
            for user in users:
                res = svc.recalculate_all(user, only_stale=True, batch_limit=batch_limit)
                total_calc += res["calculated"]
                total_skip += res["skipped_fresh"]
        return {"users_processed": len(users), "calculated": total_calc, "skipped_fresh": total_skip}


@celery_app.task(name="careeros.refresh_recommendations", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def refresh_recommendations_task(self: Any) -> dict[str, Any]:
    from app.services.recommendation_service import RecommendationService

    with _redis_overlap_lock("careeros:lock:refresh_recommendations") as acquired:
        if not acquired:
            return {"status": "skipped_overlap"}
        total_created = 0
        with SessionLocal() as db:
            users = list(db.scalars(select(User).where(User.is_active.is_(True))).all())
            svc = RecommendationService(db)
            for user in users:
                total_created += svc.generate_for_user(user)["created"]
        return {"users_processed": len(users), "recommendations_created": total_created}


@celery_app.task(name="careeros.expire_outdated_recommendations", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def expire_outdated_recommendations_task(self: Any) -> dict[str, Any]:
    from app.services.recommendation_service import RecommendationService

    with SessionLocal() as db:
        expired = RecommendationService(db).expire_outdated()
    return {"expired_count": expired}
