from collections.abc import AsyncGenerator, Generator
from unittest.mock import patch

import pytest
from asgi_lifespan import LifespanManager
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from httpx import ASGITransport, AsyncClient
from keycloak import KeycloakAdmin, KeycloakOpenID

from app.bootstrap.application import setup_application
from app.container.configs import RedisProvider
from app.container.users import (
    UserAdaptersProvider,
    UserCasesProvider,
    UserFacadesProvider,
)
from app.infrastructure.celery.utils import celery_worker
from tests.factories.users import build_fake_keycloak
from tests.fakes.keycloak import FakeKeycloak


class FakeKeycloakProvider(Provider):
    """Подменяет Keycloak-клиенты в Dishka-контейнере."""

    def __init__(self, fake: FakeKeycloak) -> None:
        super().__init__()
        self._fake = fake

    @provide(scope=Scope.APP)
    def keycloak_openid(self) -> KeycloakOpenID:
        return self._fake.openid

    @provide(scope=Scope.APP)
    def keycloak_admin(self) -> KeycloakAdmin:
        return self._fake.admin


@pytest.fixture
def fake_keycloak() -> FakeKeycloak:
    return build_fake_keycloak()


@pytest.fixture
def celery_send_task() -> Generator:
    with patch.object(celery_worker, "send_task") as send_task:
        yield send_task


@pytest.fixture
async def app(
    fake_keycloak: FakeKeycloak,
) -> AsyncGenerator:
    container: AsyncContainer = make_async_container(
        FakeKeycloakProvider(fake_keycloak),
        RedisProvider(),
        UserAdaptersProvider(),
        UserCasesProvider(),
        UserFacadesProvider(),
    )
    application = setup_application(container)
    application.state.limiter.enabled = False

    yield application

    await container.close()


@pytest.fixture
async def client(
    app,
    celery_send_task,
) -> AsyncGenerator[AsyncClient, None]:
    async with (
        LifespanManager(app=app),
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            timeout=10,
        ) as async_client,
    ):
        yield async_client


@pytest.fixture
def user_headers() -> dict[str, str]:
    return {"Authorization": "Bearer user-token"}


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"Authorization": "Bearer admin-token"}
