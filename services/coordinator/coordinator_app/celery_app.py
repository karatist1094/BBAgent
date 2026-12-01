from __future__ import annotations

from celery import Celery

from .config import get_settings


def create_celery_app() -> Celery:
    settings = get_settings()
    app = Celery("bbagent_coordinator", broker=settings.rabbitmq_url)
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_default_queue=settings.celery_queue,
        task_routes={
            "process_step": {"queue": settings.celery_queue},
            "coordinator_app.tasks.process_step": {"queue": settings.celery_queue},
        },
        broker_connection_retry_on_startup=True,
        imports=("coordinator_app.tasks",),
    )
    return app


celery_app = create_celery_app()
