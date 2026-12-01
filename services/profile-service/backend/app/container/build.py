from dishka import AsyncContainer, make_async_container

from app.container.configs import KeycloakProvider, RedisProvider
from app.container.users import (
    UserAdaptersProvider,
    UserCasesProvider,
    UserFacadesProvider,
)


def build_async_container() -> AsyncContainer:
    return make_async_container(
        KeycloakProvider(),
        RedisProvider(),
        UserAdaptersProvider(),
        UserCasesProvider(),
        UserFacadesProvider(),
    )


async_container = build_async_container()
