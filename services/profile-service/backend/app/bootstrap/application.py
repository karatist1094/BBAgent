from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from app.bootstrap.handlers import setup_handlers
from app.bootstrap.middlewares import setup_middlewares
from app.bootstrap.mounts import setup_mounts
from app.bootstrap.routers import setup_routers
from app.common.configs.application import application_config
from app.common.configs.keycloak import keycloak_config
from app.common.limiting.limiter import limiter
from app.container.build import async_container
from app.infrastructure.http.lifespan import lifespan


def setup_application(container: AsyncContainer | None = None) -> FastAPI:
    container = container or async_container

    swagger_ui_oauth: dict[str, object] = {
        "clientId": keycloak_config.KC_CLIENT_ID,
        "scopes": ["openid", "profile"],
    }
    if application_config.ENVIRONMENT != "prod":
        swagger_ui_oauth["clientSecret"] = keycloak_config.KC_CLIENT_SECRET

    app = FastAPI(
        lifespan=lifespan,
        swagger_ui_init_oauth=swagger_ui_oauth,
        license_info={
            "name": "MIT",
            "url": "https://opensource.org/licenses/MIT",
        },
        version=application_config.PROJECT_VERSION,
        title=f"{application_config.PROJECT_NAME_STR}",
        summary="Сервис профилей и аутентификации DAOS",
        description=(
            "DAOS Profile Service — микросервис управления пользователями, ролями "
            "и сессиями в экосистеме DAOS.\n\n"
            "Сервис предоставляет:\n"
            "- регистрацию пользователей в Keycloak;\n"
            "- вход, обновление сессии и выход для SPA и мобильных клиентов;\n"
            "- просмотр и изменение собственного профиля;\n"
            "- закрытие и восстановление аккаунта;\n"
            "- смену пароля по email;\n"
            "- административное управление realm-ролями и удаление пользователей;\n"
            "- read-only GraphQL-запросы к пользователям для администраторов;\n"
            "- фоновые задачи Celery: отправка писем и очистка неактивных аккаунтов.\n\n"
            "Пользователи, пароли и роли хранятся в Keycloak. Собственной "
            "реляционной БД у сервиса нет. Redis используется для rate limit и "
            "результатов Celery, RabbitMQ — как брокер фоновых задач.\n\n"
            "**Авторизация:** Swagger UI, ReDoc, health и страницы документации "
            "доступны без токена. Административные REST-ручки и Celery API требуют "
            "bearer-токен пользователя с realm-ролью `admin`. GraphQL IDE "
            "открывается без токена, но GraphQL-поля доступны только admin-пользователю.\n\n"
            "Стек: FastAPI, Keycloak, Redis, Celery, RabbitMQ.\n\n"
            "**Быстрые ссылки:**\n"
            "- [Swagger UI](/docs)\n"
            "- [ReDoc](/redoc)\n"
            "- [Административный API](/admin/docs)\n"
            "- [GraphQL](/admin/api/graphql)\n"
            "- [Celery](/admin/celery/docs)\n"
            "- [Celery Beat](/admin/celery-beat/docs)\n"
            "- [Выход из Keycloak](/api/v1/auth/logout)\n"
            "- [Health](/health)\n"
        ),
    )

    app.state.limiter = limiter

    setup_mounts(app, container)

    setup_dishka(container, app)

    setup_middlewares(app)

    setup_routers(app)

    setup_handlers(app)

    return app
