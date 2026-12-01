from typing import Annotated

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import OAuth2AuthorizationCodeBearer
from jwcrypto.common import JWException
from jwcrypto.jwt import JWTExpired
from keycloak import KeycloakInvalidTokenError, KeycloakOpenID
from pydantic import ValidationError

from app.common.configs.application import application_config
from app.common.configs.keycloak import keycloak_config
from app.common.decorators.exception import kcerrorfunc
from app.common.dtos.context import UserContext
from app.common.enums.roles import RolesEnum
from app.infrastructure.security.dtos import TokenInfoDTO
from app.infrastructure.security.exceptions import DecodeTokenError

oauth2_scheme = OAuth2AuthorizationCodeBearer(
    scheme_name=f"{application_config.PROJECT_NAME_STR}",
    scopes={
        "openid": "OpenID Connect",
        "profile": "User profile",
        "admin": "Admin access",
    },
    description="Вход через корпоративный Keycloak. Для получения доступа вы будете перенаправлены на страницу авторизации",
    authorizationUrl=f"{keycloak_config.KC_COMPUTER_URL}/realms/{keycloak_config.KC_REALM}/protocol/openid-connect/auth",
    tokenUrl=f"{keycloak_config.KC_COMPUTER_URL}/realms/{keycloak_config.KC_REALM}/protocol/openid-connect/token",
    refreshUrl=f"{keycloak_config.KC_COMPUTER_URL}/realms/{keycloak_config.KC_REALM}/protocol/openid-connect/token",
)


def get_token(access_token: str = Depends(oauth2_scheme)) -> str:
    return access_token


@kcerrorfunc
async def _current(
    request: Request,
    keycloak_openid: KeycloakOpenID,
    access_token: str,
    role: str | None = None,
) -> TokenInfoDTO:
    try:
        result = await keycloak_openid.a_decode_token(access_token)
        dto = TokenInfoDTO.model_validate(result)

    except JWTExpired as exc:
        raise DecodeTokenError(
            description="Access token expired",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except (KeycloakInvalidTokenError, JWException) as exc:
        raise DecodeTokenError(
            description="Invalid access token",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except (ValueError, ValidationError) as exc:
        raise DecodeTokenError(
            description="Malformed access token",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    request.state.user_context = UserContext(
        user_id=dto.sub,
        username=dto.preferred_username,
    )

    if role is None:
        return dto

    if role in dto.realm_access.roles:
        return dto

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)


@inject
async def get_current(
    request: Request,
    keycloak_openid: FromDishka[KeycloakOpenID],
    access_token: str = Depends(get_token),
) -> TokenInfoDTO:
    return await _current(request, keycloak_openid, access_token)


@inject
async def get_current_admin(
    request: Request,
    keycloak_openid: FromDishka[KeycloakOpenID],
    access_token: str = Security(oauth2_scheme, scopes=["admin"]),
) -> TokenInfoDTO:
    return await _current(request, keycloak_openid, access_token, RolesEnum.ADMIN)


CurrentUser = Annotated[TokenInfoDTO, Depends(get_current)]
