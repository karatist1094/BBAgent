from fastapi import Depends, FastAPI

from app.infrastructure.http.healthcheck import health_router
from app.infrastructure.security.current import get_current_admin
from app.infrastructure.users.adapters.output.api.graphql.schemas import (
    admin_graphql_router,
)
from app.infrastructure.users.adapters.output.api.v1.controllers.auth import auth_router
from app.infrastructure.users.adapters.output.api.v1.controllers.create import (
    admin_create_users_router,
    create_users_router,
)
from app.infrastructure.users.adapters.output.api.v1.controllers.delete import (
    admin_delete_users_router,
)
from app.infrastructure.users.adapters.output.api.v1.controllers.show import (
    show_users_router,
)
from app.infrastructure.users.adapters.output.api.v1.controllers.update import (
    update_users_router,
)

ROUTERS = (
    health_router,
    auth_router,
    create_users_router,
    update_users_router,
    show_users_router,
)

ADMIN_ROUTERS = (
    admin_create_users_router,
    admin_delete_users_router,
)


def setup_routers(app: FastAPI) -> None:
    for router in ROUTERS:
        app.include_router(router)


def setup_admin_routers(admin_app: FastAPI) -> None:
    for router in ADMIN_ROUTERS:
        admin_app.include_router(router, dependencies=[Depends(get_current_admin)])

    admin_app.include_router(admin_graphql_router)
