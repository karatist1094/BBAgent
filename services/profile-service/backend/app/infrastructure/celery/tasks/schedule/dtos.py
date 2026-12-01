from app.common.dtos.base import BaseDTO


class InactiveUserAttributesInfoDTO(BaseDTO):
    """Вложенное DTO хранящее информацию из атрибутов неактивных пользователей"""

    account_closed_at: list[str] | None = None


class InactiveUserInfoDTO(BaseDTO):
    """DTO хранящее информацию неактивных пользователей"""

    id: str
    email: str | None = None
    attributes: InactiveUserAttributesInfoDTO | None = None
