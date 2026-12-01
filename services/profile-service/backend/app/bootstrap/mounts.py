from celery_farm.integrations.fastapi import create_beat_app, create_task_app
from dishka import AsyncContainer
from fastapi import Depends, FastAPI
from pydantic import ValidationError
from slowapi.errors import RateLimitExceeded

from app.bootstrap.admin_application import setup_admin_application
from app.common.configs.application import application_config
from app.common.configs.keycloak import keycloak_config
from app.common.exceptions.base import BaseError
from app.common.exceptions.handler import exception_handler
from app.infrastructure.celery.utils import celery_worker
from app.infrastructure.security.current import get_current_admin

CELERY_EXCEPTION_HANDLERS = {
    BaseError: exception_handler,
    Exception: exception_handler,
    RateLimitExceeded: exception_handler,
    ValidationError: exception_handler,
}


def setup_mounts(app: FastAPI, container: AsyncContainer | None = None) -> None:
    app.mount(
        "/admin/celery",
        create_task_app(
            celery_worker,
            title=f"{application_config.PROJECT_NAME_STR} - Admin - Celery Tasks",
            description=(
                "Административный интерфейс фоновых задач Celery Profile Service.\n\n"
                "Позволяет:\n"
                "- просмотреть зарегистрированные задачи: отправку писем, "
                "верификацию email, смену пароля и очистку неактивных аккаунтов;\n"
                "- запускать задачи вручную через HTTP;\n"
                "- отслеживать статус и результат выполнения по task_id.\n\n"
                "Страница документации открывается без токена, но вызовы API "
                "требуют bearer-токен пользователя с ролью `admin`."
            ),
            dependencies=[Depends(get_current_admin)],
            exception_handlers=CELERY_EXCEPTION_HANDLERS,
            version=application_config.PROJECT_VERSION,
            swagger_ui_init_oauth={
                "clientId": keycloak_config.KC_CLIENT_ID,
                "clientSecret": keycloak_config.KC_CLIENT_SECRET,
                "scopes": ["openid", "profile"],
            },
        ),
    )

    app.mount(
        "/admin/celery-beat",
        create_beat_app(
            celery_worker,
            title=f"{application_config.PROJECT_NAME_STR} - Admin - Celery Beat Tasks",
            description=(
                "Административный интерфейс расписания Celery Beat Profile Service.\n\n"
                "Показывает периодические задачи:\n"
                "- 01:00 UTC — удаление пользователей, не подтвердивших email в течение 24 часов;\n"
                "- 02:00 UTC — удаление закрытых аккаунтов старше 15 дней.\n\n"
                "Позволяет запускать задачу из расписания вручную, не дожидаясь "
                "времени срабатывания.\n\n"
                "Страница документации открывается без токена, но вызовы API "
                "требуют bearer-токен пользователя с ролью `admin`."
            ),
            dependencies=[Depends(get_current_admin)],
            exception_handlers=CELERY_EXCEPTION_HANDLERS,
            version=application_config.PROJECT_VERSION,
            swagger_ui_init_oauth={
                "clientId": keycloak_config.KC_CLIENT_ID,
                "clientSecret": keycloak_config.KC_CLIENT_SECRET,
                "scopes": ["openid", "profile"],
            },
        ),
    )

    app.mount("/admin", setup_admin_application(container))
