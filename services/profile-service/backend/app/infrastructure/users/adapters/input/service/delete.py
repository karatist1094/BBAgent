from dataclasses import dataclass

from fastapi import status
from keycloak import KeycloakAdmin, KeycloakDeleteError, KeycloakGetError

from app.common.decorators.exception import kcerrorfunc
from app.common.enums.roles import RolesEnum
from app.common.exceptions.users.exceptions import (
    DeleteUserError,
    RemoveRoleError,
    UpdateUserError,
)
from app.modules.users.ports.delete import DeleteUserPort, RemoveRolePort


@dataclass(slots=True)
class DeleteUserAdapter(DeleteUserPort):
    """Адаптер по удалению пользователей"""

    _keycloak_admin: KeycloakAdmin

    @kcerrorfunc
    async def execute(self, user_id: str) -> str | None:
        try:
            result = await self._keycloak_admin.a_get_user(user_id)
            email = result.get("email")

        except KeycloakGetError as exc:
            raise UpdateUserError(
                description="Failed to fetch user",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        try:
            await self._keycloak_admin.a_delete_user(user_id)

        except KeycloakDeleteError as exc:
            raise DeleteUserError(
                description="Failed to delete user",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        return email


@dataclass(slots=True)
class RemoveRealmRoleAdapter(RemoveRolePort):
    """Адаптер по удалению realm роли пользователя"""

    _keycloak_admin: KeycloakAdmin

    @kcerrorfunc
    async def execute(self, user_id: str, role: RolesEnum) -> str | None:
        try:
            role_obj = await self._keycloak_admin.a_get_realm_role(role)

        except KeycloakGetError as exc:
            raise RemoveRoleError(
                description=f"Role {role.value} not found",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        try:
            await self._keycloak_admin.a_delete_realm_roles_of_user(user_id, [role_obj])

        except KeycloakDeleteError as exc:
            raise RemoveRoleError(
                description="Failed to remove role",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc

        try:
            user = await self._keycloak_admin.a_get_user(user_id)
            email = user.get("email")

        except KeycloakGetError as exc:
            raise UpdateUserError(
                description="Failed to fetch user",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        return email
