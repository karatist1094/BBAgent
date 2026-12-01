from abc import ABC, abstractmethod

from app.common.enums.roles import RolesEnum


class DeleteUserPort(ABC):
    """Интерфейс по уделению пользователя"""

    @abstractmethod
    async def execute(self, user_id: str) -> str | None:
        pass


class RemoveRolePort(ABC):
    """Интерфейс по снятию роли с пользователя"""

    @abstractmethod
    async def execute(self, user_id: str, role: RolesEnum) -> str | None:
        pass
