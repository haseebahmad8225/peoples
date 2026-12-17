"""Celery application and Beat schedule backed by Redis."""

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "peopleos",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "nightly-retention-sweep": {
            "task": "app.workers.tasks.run_retention_sweep_task",
            "schedule": crontab(hour=2, minute=0),
        },
        "daily-compliance-expiry-scan": {
            "task": "app.workers.tasks.scan_compliance_expiry_alerts_task",
            "schedule": crontab(hour=7, minute=0),
        },
        "weekly-attrition-recompute": {
            "task": "app.workers.tasks.recompute_attrition_snapshots_task",
            "schedule": crontab(hour=6, minute=0, day_of_week="monday"),
        },
    },
)
