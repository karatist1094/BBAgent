from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from app.bootstrap.handlers import setup_admin_handlers
from app.bootstrap.middlewares import setup_admin_middlewares
from app.bootstrap.routers import setup_admin_routers
from app.common.configs.application import application_config
from app.common.configs.keycloak import keycloak_config
from app.common.limiting.limiter import limiter
from app.container.build import async_container


def setup_admin_application(container: AsyncContainer | None = None) -> FastAPI:
    container = container or async_container

    swagger_ui_oauth: dict[str, object] = {
        "clientId": keycloak_config.KC_CLIENT_ID,
        "scopes": ["openid", "profile"],
    }
    if application_config.ENVIRONMENT != "prod":
        swagger_ui_oauth["clientSecret"] = keycloak_config.KC_CLIENT_SECRET

    admin_app = FastAPI(
        version=application_config.PROJECT_VERSION,
        swagger_ui_init_oauth=swagger_ui_oauth,
        title=f"{application_config.PROJECT_NAME_STR} - Admin",
        summary="Административный API Profile Service",
        description=(
            "Административный контур DAOS Profile Service.\n\n"
            "REST-ручки:\n"
            "- назначение realm-ролей free/standard/ultima/admin;\n"
            "- снятие realm-ролей (роль admin через API не снимается);\n"
            "- удаление пользователя по id с уведомлением по email.\n\n"
            "GraphQL (`/admin/api/graphql`):\n"
            "- read-only запросы `getUsers` и `getUser`;\n"
            "- IDE открывается без токена, данные требуют admin bearer-токен.\n\n"
            "Celery:\n"
            "- `/admin/celery` — просмотр и ручной запуск фоновых задач;\n"
            "- `/admin/celery-beat` — просмотр расписания и запуск периодических задач.\n\n"
            "Административные REST-ручки и Celery API требуют пользователя с "
            "realm-ролью `admin`. Пользователи и роли хранятся в Keycloak; "
            "собственной реляционной БД у сервиса нет.\n\n"
            "[Выход из Keycloak](/api/v1/auth/logout)\n\n"
            "Стек: FastAPI, Keycloak, Redis, Celery, RabbitMQ."
        ),
    )

    admin_app.state.limiter = limiter

    setup_dishka(container, admin_app)

    setup_admin_middlewares(admin_app)

    setup_admin_routers(admin_app)

    setup_admin_handlers(admin_app)

    return admin_app
