from abc import ABC, abstractmethod

from app.common.dtos.users.dtos import CreateUserInfoDTO
from app.common.enums.roles import RolesEnum


class CreateUserPort(ABC):
    """Интерфейс по созданию пользователя"""

    @abstractmethod
    async def execute(self, payload: dict) -> CreateUserInfoDTO:
        pass


class AssignUserRolePort(ABC):
    """Интерфейс по добавлению роли пользователю"""

    @abstractmethod
    async def execute(self, user_id: str, role: RolesEnum) -> str | None:
        pass
