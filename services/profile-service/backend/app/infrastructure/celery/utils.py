from celery import Celery
from celery.schedules import crontab

from app.common.configs.application import application_config
from app.common.configs.broker import broker_config
from app.common.configs.redis import redis_config


def build_celery() -> Celery:
    celery = Celery(
        f"{application_config.PROJECT_NAME}:{application_config.PROJECT_VERSION}-Celery",
        backend=redis_config.queue_db_url,
        broker=f"amqp://{broker_config.RABBITMQ_USER}:{broker_config.RABBITMQ_PASSWORD}@{broker_config.RABBITMQ_HOST}:{broker_config.RABBITMQ_PORT}//",
        include=[
            "app.infrastructure.celery.tasks.send_email",
            "app.infrastructure.celery.tasks.schedule.del_inactive",
        ],
    )

    celery.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        beat_schedule={
            "celery-delete-unverified-users-schedule": {
                "task": "celery-delete-unverified-users-task",
                "schedule": crontab(hour=1, minute=0),
            },
            "celery-delete-disabled-users-schedule": {
                "task": "celery-delete-disabled-users-task",
                "schedule": crontab(hour=2, minute=0),
            },
        },
    )

    return celery


celery_worker = build_celery()
