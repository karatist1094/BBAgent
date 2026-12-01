from dataclasses import dataclass

from fastapi import status

from app.common.decorators.logger import logfunc
from app.common.enums.roles import RolesEnum
from app.common.exceptions.users.exceptions import (
    RemoveRoleError,
)
from app.modules.users.ports.delete import DeleteUserPort, RemoveRolePort


@dataclass(slots=True)
class DeleteUserCase:
    """Кейс по удалению пользователей"""

    _delete_user_port: DeleteUserPort

    @logfunc
    async def execute(self, user_id: str) -> str | None:
        return await self._delete_user_port.execute(user_id)


@dataclass(slots=True)
class RemoveRealmRoleCase:
    """Кейс по удалению realm роли пользователя"""

    _remove_role_port: RemoveRolePort

    @logfunc
    async def execute(self, user_id: str, role: RolesEnum) -> str | None:
        if role == RolesEnum.ADMIN:
            raise RemoveRoleError(
                status_code=status.HTTP_403_FORBIDDEN,
                description="Admin role can only be removed manually",
            )

        return await self._remove_role_port.execute(user_id, role)
