"""Celery application configured with Redis broker and IST-aligned beat schedule."""

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "careeros",
    broker=settings.effective_celery_broker_url,
    backend=settings.effective_celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    broker_connection_retry_on_startup=True,
    # All schedules are defined in UTC (IST = UTC+05:30):
    #   02:00 UTC == 07:30 IST — monitor due active sources
    #   02:15 UTC == 07:45 IST — generate deadline alerts
    #   02:30 UTC == 08:00 IST — generate daily career digests
    #   02:45 UTC == 08:15 IST — recalculate stale matches
    #   03:00 UTC == 08:30 IST — refresh recommendations
    #   03:15 UTC == 08:45 IST — expire outdated recommendations
    beat_schedule={
        "monitor-due-sources-daily": {
            "task": "careeros.monitor_all_enabled_sources",
            "schedule": crontab(hour=2, minute=0),
            "args": (),
        },
        "generate-deadline-alerts-daily": {
            "task": "careeros.generate_deadline_alerts",
            "schedule": crontab(hour=2, minute=15),
            "args": (),
        },
        "generate-daily-digests-0800-ist": {
            "task": "careeros.generate_daily_digests",
            "schedule": crontab(hour=2, minute=30),
            "args": (),
        },
        "recalculate-stale-matches-daily": {
            "task": "careeros.recalculate_stale_matches",
            "schedule": crontab(hour=2, minute=45),
            "args": (),
        },
        "refresh-recommendations-daily": {
            "task": "careeros.refresh_recommendations",
            "schedule": crontab(hour=3, minute=0),
            "args": (),
        },
        "expire-outdated-recommendations-daily": {
            "task": "careeros.expire_outdated_recommendations",
            "schedule": crontab(hour=3, minute=15),
            "args": (),
        },
    },
)
