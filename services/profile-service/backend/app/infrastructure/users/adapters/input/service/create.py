from dataclasses import dataclass

from fastapi import status
from keycloak import KeycloakAdmin, KeycloakGetError, KeycloakPostError

from app.common.decorators.exception import kcerrorfunc
from app.common.dtos.users.dtos import CreateUserInfoDTO
from app.common.enums.roles import RolesEnum
from app.common.exceptions.users.exceptions import (
    AssignRoleError,
    CreateUserError,
    UpdateUserError,
)
from app.modules.users.ports.create import AssignUserRolePort, CreateUserPort


@dataclass(slots=True)
class CreateUserAdapter(CreateUserPort):
    """Адаптер по созданию пользователя"""

    _keycloak_admin: KeycloakAdmin

    @kcerrorfunc
    async def execute(self, payload: dict) -> CreateUserInfoDTO:
        try:
            result = await self._keycloak_admin.a_create_user(payload)

        except KeycloakPostError as exc:
            raise CreateUserError(
                description="Invalid user data or duplicate key",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        return CreateUserInfoDTO(user_id=result)


@dataclass(slots=True)
class AssignRealmRoleAdapter(AssignUserRolePort):
    """Адаптер установки realm роли пользователю"""

    _keycloak_admin: KeycloakAdmin

    @kcerrorfunc
    async def execute(self, user_id: str, role: RolesEnum) -> str | None:
        try:
            role_obj = await self._keycloak_admin.a_get_realm_role(role)

        except KeycloakGetError as exc:
            raise AssignRoleError(
                description=f"Role {role.value} not found",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        try:
            await self._keycloak_admin.a_assign_realm_roles(user_id, [role_obj])

        except KeycloakPostError as exc:
            raise AssignRoleError(
                description="Failed to assign role",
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
