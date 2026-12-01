from typing import Any, Awaitable

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2AuthorizationCodeBearer
from jwcrypto.common import JWException
from keycloak import KeycloakOpenID
from strawberry import Info
from strawberry.permission import BasePermission

from app.common.configs.application import application_config
from app.common.configs.keycloak import keycloak_config
from app.common.enums.roles import RolesEnum
from app.common.exceptions.base import BaseError
from app.infrastructure.security.current import _current
from app.infrastructure.security.dtos import TokenInfoDTO

oauth2_scheme_optional = OAuth2AuthorizationCodeBearer(
    scheme_name=f"{application_config.PROJECT_NAME_STR} optional",
    scopes={"openid": "OpenID Connect", "profile": "User profile"},
    description="Вход через корпоративный Keycloak. Для получения доступа вы будете перенаправлены на страницу авторизации",
    authorizationUrl=f"{keycloak_config.KC_COMPUTER_URL}/realms/{keycloak_config.KC_REALM}/protocol/openid-connect/auth",
    tokenUrl=f"{keycloak_config.KC_COMPUTER_URL}/realms/{keycloak_config.KC_REALM}/protocol/openid-connect/token",
    refreshUrl=f"{keycloak_config.KC_COMPUTER_URL}/realms/{keycloak_config.KC_REALM}/protocol/openid-connect/token",
    auto_error=False,
)


def get_token_optional(
    access_token: str | None = Depends(oauth2_scheme_optional),
) -> str | None:
    return access_token


@inject
async def get_current_admin_optional(
    request: Request,
    keycloak_openid: FromDishka[KeycloakOpenID],
    access_token: str | None = Depends(get_token_optional),
) -> TokenInfoDTO | None:
    if not access_token:
        return None

    try:
        return await _current(
            request,
            keycloak_openid,
            access_token,
            RolesEnum.ADMIN,
        )
    except (HTTPException, BaseError, JWException):
        return None


class AdminPermission(BasePermission):
    message = "Admin authorization required"

    async def has_permission(
        self, _source: Any, info: Info, **kwargs: Any
    ) -> bool | Awaitable[bool]:
        user: TokenInfoDTO = info.context.get("user", None)

        if user:
            return True
        return False
