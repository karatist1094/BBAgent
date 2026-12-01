from dataclasses import dataclass

from fastapi import status
from keycloak import (
    KeycloakAuthenticationError,
    KeycloakPostError,
    KeycloakPutError,
)
from keycloak.keycloak_admin import KeycloakAdmin
from keycloak.keycloak_openid import KeycloakOpenID

from app.common.decorators.exception import kcerrorfunc
from app.common.exceptions.users.exceptions import (
    CloseUserError,
    RestoreUserError,
    UpdateUserError,
)
from app.modules.users.ports.update import (
    CloseCurrentPort,
    RestoreCurrentPort,
    UpdateCurrentPort,
)


@dataclass(slots=True)
class CloseMeAdapter(CloseCurrentPort):
    """Адаптер по закрытию своего аккаунта"""

    _keycloak_admin: KeycloakAdmin

    @kcerrorfunc
    async def execute(self, user_id: str, payload: dict) -> None:
        try:
            await self._keycloak_admin.a_update_user(
                user_id,
                payload,
            )

            await self._keycloak_admin.a_user_logout(user_id)

        except KeycloakPutError as exc:
            raise CloseUserError(
                description="Failed to close account",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except KeycloakPostError as exc:
            raise CloseUserError(
                description="Failed to logout user sessions",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc


@dataclass(slots=True, kw_only=True)
class RestoreMeAdapter(RestoreCurrentPort):
    """Адаптер по восстановлению аккаунта"""

    _keycloak_admin: KeycloakAdmin
    _keycloak_openid: KeycloakOpenID

    async def _disable(self, user_id: str, payload: dict) -> None:
        try:
            await self._keycloak_admin.a_update_user(user_id, payload)
        except Exception:
            pass

    @kcerrorfunc
    async def execute(
        self, username: str, password: str, user_id: str, payload: dict
    ) -> None:
        try:
            await self._keycloak_openid.a_token(username=username, password=password)
        except (KeycloakPostError, KeycloakAuthenticationError) as exc:
            await self._disable(user_id, payload)
            raise RestoreUserError(
                description="Invalid credentials", status_code=401
            ) from exc


@dataclass(slots=True)
class UpdateMeAdapter(UpdateCurrentPort):
    """Адаптер по обновлению данных своего аккаунта"""

    _keycloak_admin: KeycloakAdmin

    @kcerrorfunc
    async def execute(self, user_id: str, new_payload: dict) -> None:
        try:
            await self._keycloak_admin.a_update_user(
                user_id,
                new_payload,
            )

        except KeycloakPutError as exc:
            raise UpdateUserError(
                description="Failed to update user",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc
