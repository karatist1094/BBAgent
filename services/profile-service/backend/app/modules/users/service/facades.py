from dataclasses import dataclass

from app.common.dtos.users.dtos import AdminFullUserInfoDTO
from app.modules.users.service.cases.show import (
    ShowActiveUsersCase,
    ShowActiveUsersCountCase,
    ShowInactiveUsersCase,
    ShowInactiveUsersCountCase,
    ShowUserCase,
    ShowUsersCase,
    ShowUsersCountCase,
)


@dataclass(slots=True, kw_only=True)
class ShowUserFacade:
    """Фасад объединяющей кейсы по получению пользователей"""

    _show_users: ShowUsersCase
    _show_user: ShowUserCase
    _show_active_users: ShowActiveUsersCase
    _show_inactive_users: ShowInactiveUsersCase

    async def show_users(self, offset: int, limit: int) -> list[AdminFullUserInfoDTO]:
        return await self._show_users.execute(offset, limit)

    async def show_user(self, user_id: str) -> AdminFullUserInfoDTO:
        return await self._show_user.execute(user_id)

    async def show_active_users(
        self, offset: int, limit: int
    ) -> list[AdminFullUserInfoDTO]:
        return await self._show_active_users.execute(offset, limit)

    async def show_inactive_users(
        self, offset: int, limit: int
    ) -> list[AdminFullUserInfoDTO]:
        return await self._show_inactive_users.execute(offset, limit)


@dataclass(slots=True, kw_only=True)
class ShowUsersCountFacade:
    """Фасад объединяющей кейсы по получению количества пользователей"""

    _show_users_count: ShowUsersCountCase
    _show_active_users_count: ShowActiveUsersCountCase
    _show_inactive_users_count: ShowInactiveUsersCountCase

    async def show_users_count(self) -> int:
        return await self._show_users_count.execute()

    async def show_active_users_count(self) -> int:
        return await self._show_active_users_count.execute()

    async def show_inactive_users_count(self) -> int:
        return await self._show_inactive_users_count.execute()
