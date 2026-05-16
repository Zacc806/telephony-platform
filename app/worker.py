from celery import Celery
from app.config import settings

celery_app = Celery(
    "telephony",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.tasks.call_tasks",
        "app.tasks.notification_tasks",
        "app.tasks.sync_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Almaty",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,              # очищать результаты через 1 час
    worker_max_tasks_per_child=1000,  # перезапускать воркер каждые 1000 задач
    beat_schedule={
        "scan-new-leads": {
            "task": "app.tasks.call_tasks.scan_and_schedule_new_leads",
            "schedule": 60.0,
        },
    },
)
