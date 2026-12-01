from dataclasses import dataclass

from app.common.decorators.logger import logfunc
from app.common.dtos.users.dtos import AdminFullUserInfoDTO, FullUserInfoDTO
from app.modules.users.ports.show import (
    ShowActiveUsersCountPort,
    ShowActiveUsersPort,
    ShowCurrentPort,
    ShowUserPort,
    ShowUsersCountPort,
    ShowUsersPort,
)


@dataclass(slots=True)
class ShowMeCase:
    """Кейс по показу своего пользователя"""

    _show_current_port: ShowCurrentPort

    @logfunc
    async def execute(self, access_token: str) -> FullUserInfoDTO:
        return await self._show_current_port.execute(access_token)


@dataclass(slots=True)
class ShowUserCase:
    """Кейс по показу пользователя"""

    _show_user_port: ShowUserPort

    @logfunc
    async def execute(self, user_id: str) -> AdminFullUserInfoDTO:
        return await self._show_user_port.execute(user_id)


@dataclass(slots=True)
class ShowUsersCase:
    """Кейс показа всех пользователей"""

    _show_users_port: ShowUsersPort

    @logfunc
    async def execute(self, offset: int, limit: int) -> list[AdminFullUserInfoDTO]:
        query = {"first": offset, "max": limit}

        return await self._show_users_port.execute(query)


@dataclass(slots=True)
class ShowActiveUsersCase:
    """Кейс показа всех активных пользователей"""

    _show_active_users_port: ShowActiveUsersPort

    @logfunc
    async def execute(self, offset: int, limit: int) -> list[AdminFullUserInfoDTO]:
        query = {
            "first": offset,
            "max": limit,
            "enabled": "true",
            "emailVerified": "true",
        }
        return await self._show_active_users_port.execute(query)


@dataclass(slots=True)
class ShowInactiveUsersCase:
    """Кейс показа всех неактивных пользователей"""

    _show_users_port: ShowUsersPort

    @logfunc
    async def execute(self, offset: int, limit: int) -> list[AdminFullUserInfoDTO]:
        all_users = await self._show_users_port.execute({})

        inactive_list = []
        for user in all_users:
            if not user.enabled or not user.emailVerified:
                inactive_list.append(user)

        return inactive_list[offset : offset + limit]


@dataclass(slots=True)
class ShowUsersCountCase:
    """Кейс показа количества пользователей"""

    _show_users_count_port: ShowUsersCountPort

    @logfunc
    async def execute(self) -> int:
        return await self._show_users_count_port.execute()


@dataclass(slots=True)
class ShowActiveUsersCountCase:
    """Кейс показа количества активных пользователей"""

    _show_active_users_count_port: ShowActiveUsersCountPort

    @logfunc
    async def execute(self) -> int:
        query = {
            "enabled": "true",
            "emailVerified": "true",
        }
        return await self._show_active_users_count_port.execute(query)


@dataclass(slots=True)
class ShowInactiveUsersCountCase:
    """Кейс показа количества неактивных пользователей"""

    _show_users_count_port: ShowUsersCountPort
    _show_active_users_count_port: ShowActiveUsersCountPort

    @logfunc
    async def execute(self) -> int:
        all_users = await self._show_users_count_port.execute()

        query = {
            "enabled": "true",
            "emailVerified": "true",
        }
        active_users = await self._show_active_users_count_port.execute(query)

        return all_users - active_users
