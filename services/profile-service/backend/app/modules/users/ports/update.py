from abc import ABC, abstractmethod


class CloseCurrentPort(ABC):
    """Интерфейс по закрытию текущего пользователя"""

    @abstractmethod
    async def execute(self, user_id: str, payload: dict) -> None:
        pass


class RestoreCurrentPort(ABC):
    """Интерфейс по восстановлению пользователя"""

    @abstractmethod
    async def execute(
        self, username: str, password: str, user_id: str, payload: dict
    ) -> None:
        pass


class UpdateCurrentPort(ABC):
    """Интерфейс по обновлению данных текущего пользователя"""

    @abstractmethod
    async def execute(self, user_id: str, new_payload: dict) -> None:
        pass
