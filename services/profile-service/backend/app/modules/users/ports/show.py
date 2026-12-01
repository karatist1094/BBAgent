from abc import ABC, abstractmethod

from app.common.dtos.users.dtos import AdminFullUserInfoDTO, FullUserInfoDTO


class ShowCurrentPort(ABC):
    """Интерфейс по показу текущего пользователя"""

    @abstractmethod
    async def execute(self, access_token: str) -> FullUserInfoDTO:
        pass


class ShowUserPort(ABC):
    """Интерфейс по показу пользователя"""

    @abstractmethod
    async def execute(self, user_id: str) -> AdminFullUserInfoDTO:
        pass


class ShowRowUserPort(ABC):
    """Интерфейс по показу сырого пользователя"""

    @abstractmethod
    async def execute(self, user_id: str) -> dict:
        pass


class ShowUsersPort(ABC):
    """Интерфейс по показу пользователей"""

    @abstractmethod
    async def execute(self, query: dict) -> list[AdminFullUserInfoDTO]:
        pass


class ShowRowUsersPort(ABC):
    """Интерфейс по показу сырых пользователей"""

    @abstractmethod
    async def execute(self, query: dict) -> list[dict]:
        pass


class ShowActiveUsersPort(ABC):
    """Интерфейс по показу активных пользователей"""

    @abstractmethod
    async def execute(self, query: dict) -> list[AdminFullUserInfoDTO]:
        pass


class ShowUsersCountPort(ABC):
    """Интерфейс по показу количества пользователей"""

    @abstractmethod
    async def execute(self) -> int:
        pass


class ShowActiveUsersCountPort(ABC):
    """Интерфейс по показу количества активных пользователей"""

    @abstractmethod
    async def execute(self, query: dict) -> int:
        pass
